"""Bounded placement search and 45-degree routing for explicit ordinary signal nets."""
import heapq
import math
import re
from copy import deepcopy
from itertools import count
from pcb_geometry import (EPS, audit, contains, copper, intersects, line, numbers,
                          pads, rect, require, space_error, validate, via)

SENSITIVE = re.compile(
    r"(?i)GND|VCC|VDD|VSS|VDDA|VREF|VIN|VBUS|VOUT|VSYS|VBAT|BATT?|CELL|POWER|PWR|"
    r"(?<![A-Z])\d+([.P]\d+)?V\d*|V\d+P\d+|[+-]\d|SW\d*(?![A-Z0-9])|PHASE|BOOST|BUCK|"
    r"SENSE|SHUNT|GATE|FB(?![A-Z0-9])|OSC|XTAL|CLK|X[IO](?![A-Z0-9])|USB|D[+-]$|"
    r"ADC|DAC|ANALOG|ANT|RF(?![A-Z0-9])|DDR|MIPI|PCIE|HDMI|ETH|CAN[HL]|RS485|DIFF|_[PN]$|"
    r"(?<![A-Z0-9])(?:DP|DM|SCL|SCK|BOOT\d*|NRST|RESET|AGND|LX|EN|HV|BST|SWDIO)(?![A-Z0-9])|^\$|^@"
)


def eligible(net, classes):
    return bool(net and classes.get(net)=="signal" and not SENSITIVE.search(net))


def translate(part,x,y):
    dx,dy = x-part["x"], y-part["y"]
    part["x"],part["y"] = x,y
    part["body"] = [n+d for n,d in zip(part["body"],(dx,dy,dx,dy))]
    for pad in part["pads"]:
        pad[3] += dx
        pad[4] += dy


def place(board, moves, variation):
    rules = board["rules"]
    fixed = set(board["parts"]) - set(moves)
    wired = {t[0] for t in board["tracks"]+board["vias"]}
    order = sorted(moves, key=lambda k: (moves[k].get("priority",0), k))
    for ref in order:
        p,spec = board["parts"][ref],moves[ref]
        require(not p["locked"], f"{ref} 已锁定")
        require(not wired.intersection(t.net for t in pads(ref,p)),f"{ref} 网络已有铜线，请先单独复核")
        zone = rect(spec["zone"])
        x,y = spec["target"]
        step = spec.get("step",rules["grid"])
        numbers(x,y,step)
        require(step>0, "布局网格必须为正")
        left,bottom,right,top = zone
        nx,ny = int((right-left)//step)+1, int((top-bottom)//step)+1
        require(nx*ny<=50000,"请缩小器件分区或增大布局步长")
        others = [board["parts"][q] for q in sorted(fixed)]
        obstacles = [o for q in others if p["layer"]==q["layer"] for o in [q["body"]]]
        contacts = [o for k in sorted(fixed) for o in pads(k,board["parts"][k])]
        targets = [(a.center,b.center) for a in pads(ref,p) if a.net
                   for b in contacts if b.net==a.net and not SENSITIVE.search(a.net)]
        if "near" in spec:
            owner,n = spec["near"].rsplit(".",1)
            require(owner in fixed, f"{ref} 的 near 需为已固定或已排好的焊盘")
            anchor = next((o for o in pads(owner,board["parts"][owner]) if o.label==spec["near"]),None)
            require(anchor is not None, "near 焊盘不存在")
            x,y = anchor.center
        costs = []
        for i in range(nx):
            for j in range(ny):
                u,v = left+i*step,bottom+j*step
                dx,dy = u-p["x"],v-p["y"]
                box = [a+b for a,b in zip(p["body"],(dx,dy,dx,dy))]
                if not contains(zone,box) or not contains(board["box"],box,rules["edge"]):
                    continue
                if any(intersects(box,z,rules["gap"]-EPS) for z in obstacles+board["keepouts"]):
                    continue
                distance = math.hypot(u-x,v-y)
                length = sum(abs(ax+dx-bx)+abs(ay+dy-by) for (ax,ay),(bx,by) in targets)
                costs.append((distance + (0.3,0.65,0.1)[variation]*length,u,v))
        require(costs,f"{ref} 无合法候选位置")
        # Check copper separately from package clearance, including via fields.
        occupied = [o for o in copper(board) if o.kind!="pad"] + contacts
        for _,u,v in sorted(costs):
            translate(p,u,v)
            if not any(space_error(a,b,rules["clearance"]) for a in pads(ref,p) for b in occupied):
                break
        else:
            raise ValueError(f"{ref} 无满足铜间距的位置")
        fixed.add(ref)


DIRECTIONS = [(1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1)]


def connector(a,b):
    """Both diagonal-first and axial-first attachments to an off-grid pad."""
    x,y = a
    u,v = b
    d = min(abs(u-x),abs(v-y))
    dx,dy = math.copysign(d,u-x), math.copysign(d,v-y)
    for corner in ((x+dx,y+dy),(u-dx,v-dy)):
        yield [z for z in ((a,corner),(corner,b)) if math.dist(*z)>EPS]


def search(board, start, end):
    r,net = board["rules"],start.net
    g,w,cl = r["grid"],r["width"],r["clearance"]
    obstacles = [(o,o.bounds) for o in copper(board)]
    via_spec = r.get("via")
    sx,sy = start.center
    dest = end.center

    def allowed(obj):
        box = obj.bounds
        if not contains(board["box"],box,r["edge"]) or any(intersects(box,z) for z in board["keepouts"]):
            return False
        return not any(obj.layer & other.layer and intersects(box,b,cl) and space_error(obj,other,cl)
                       for other,b in obstacles)

    def step(layer,a,b):
        return [net,layer,w,*a,*b]

    def heuristic(p,layer):
        return math.dist(p,dest) + (0 if layer==end.layer else 8*g)

    if start.layer!=end.layer and not via_spec:
        return None
    state = (0,0,start.layer,-1)
    costs = {state:0}
    parent = {}
    ids = count()
    queue = [(0,next(ids),state,0)]
    expanded = 0
    while queue and expanded<25000:
        _,_,node,cost = heapq.heappop(queue)
        if cost!=costs[node]:
            continue
        expanded += 1
        i,j,layer,direction = node
        p = sx+i*g,sy+j*g
        if layer==end.layer and math.dist(p,dest)<=2*g:
            for stub in connector(p,dest):
                if all(allowed(line(step(layer,a,b))) for a,b in stub):
                    rev = []
                    while node in parent:
                        node,edge = parent[node]
                        rev.append(edge)
                    return rev[::-1]+[step(layer,a,b) for a,b in stub]

        def offer(n,how_much,edge,target):
            value = cost+how_much
            if value<costs.get(n,math.inf):
                costs[n] = value
                parent[n] = node,edge
                heapq.heappush(queue,(value+heuristic(target,n[2]),next(ids),n,value))

        for k,(dx,dy) in enumerate(DIRECTIONS):
            if direction!=-1 and (k-direction)%8 not in (0,1,7):
                continue
            q = sx+(i+dx)*g,sy+(j+dy)*g
            row = step(layer,p,q)
            if allowed(line(row)):
                offer((i+dx,j+dy,layer,k),math.dist(p,q)+(0 if direction in (-1,k) else g*.45),row,q)
        if via_spec and direction!=-1:
            row = [net,*p,*via_spec]
            if allowed(via(row)):
                offer((i,j,3-layer,-1),8*g,row,p)
    return None


def append_path(board, rows):
    pieces = []
    for row in rows:
        if len(row)==5:
            board["vias"].append(row)
            continue
        if pieces and pieces[-1][:3]==row[:3] and pieces[-1][5:]==row[3:5]:
            prev = pieces[-1]
            a,b = prev[5]-prev[3],prev[6]-prev[4]
            c,d = row[5]-row[3],row[6]-row[4]
            if abs(a*d-b*c)<EPS and a*c+b*d>0:
                prev[5:]=row[5:]
                continue
        pieces.append(row)
    board["tracks"].extend(pieces)


def route(board, net):
    ends = [o for o in copper(board) if o.kind=="pad" and o.net==net]
    connected = [ends.pop(0)]
    while ends:
        pairs = sorted((math.dist(a.center,b.center),a.label,b.label,a,b)
                       for a in connected for b in ends)
        for _,_,_,a,b in pairs:
            path = search(board,a,b)
            if path is not None:
                append_path(board,path)
                connected.append(b)
                ends.remove(b)
                break
        else:
            return False
    return True


def plan(source):
    objs = validate(source)
    policy = source["plan"]
    moves = policy.get("move",{})
    require(set(moves)<=set(source["parts"]),"移动清单含未知器件")
    nets = sorted({o.net for o in objs if o.net and o.kind=="pad"})
    hand_tracks = policy.get("manualTracks",[])
    hand_vias = policy.get("manualVias",[])
    for row in hand_tracks+hand_vias:
        require(row[0] in nets,"指定铜线没有对应网络")
    for row in hand_tracks:
        line(row)
    for row in hand_vias:
        via(row)
        require(list(row[3:])==source["rules"].get("via"),"指定过孔与本版规则不符")
    names = policy.get("route",[])
    require(isinstance(names,list) and len(names)==len(set(names)) and set(names)<=set(nets),
            "布线清单必须使用存在且不重复的网名")
    manual = {}
    for n in names:
        if not eligible(n,policy.get("classes",{})):
            manual[n]="敏感或未明确标普通信号"
        elif any(o.net==n and o.kind!="pad" for o in objs) or any(t[0]==n for t in hand_tracks+hand_vias):
            manual[n]="保留已有铜，需单独处理"
        elif sum(o.net==n for o in objs)<2:
            manual[n]="单焊盘网络"
    chosen = [n for n in names if n not in manual]
    best = None
    trials = []
    for variant in range(3 if moves or len(chosen)>1 else 1):
        board = deepcopy(source)
        try:
            place(board,moves,variant)
        except ValueError as e:
            trials.append({"blocked":str(e)})
            continue
        board["tracks"].extend(hand_tracks)
        board["vias"].extend(hand_vias)
        report = audit(board)
        if report["errors"]:
            trials.append({"errors":report["errors"][:8]})
            continue
        failed = []
        order = [chosen,chosen[::-1],sorted(chosen)][variant]
        for net in order:
            if net not in report["opens"]:
                continue
            trial = deepcopy(board)
            if route(trial,net):
                checked = audit(trial)
                if not checked["errors"] and net not in checked["opens"]:
                    board,report = trial,checked
                    continue
            failed.append(net)
        cost = (len(failed),report["vias"],report["lengthMil"])
        trials.append(dict(order=order,failed=failed,score=cost))
        if not best or cost<best[0]:
            best = cost,board,report,failed
    require(best, f"没有合法布局 {trials}")
    _,board,report,failed = best
    return board,dict(report,manual=manual,failed=failed,trials=trials)

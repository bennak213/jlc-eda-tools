"""Conservative two-layer copper checks in mil. No EDA or third-party dependencies."""
import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

EPS = 1e-7


def require(ok, message):
    if not ok:
        raise ValueError(message)


def numbers(*xs):
    require(all(type(n) in (int, float) and math.isfinite(n) for n in xs), "坐标或尺寸不是有限数值")


def rect(box):
    left, bottom, right, top = box
    numbers(*box)
    require(left < right and bottom < top, "矩形范围错误")
    return box


def contains(outer, inner, inset=0):
    return (inner[0] >= outer[0]+inset-EPS and inner[1] >= outer[1]+inset-EPS
            and inner[2] <= outer[2]-inset+EPS and inner[3] <= outer[3]-inset+EPS)


def intersects(a, b, gap=0):
    return not (a[0] > b[2]+gap or a[2] < b[0]-gap or a[1] > b[3]+gap or a[3] < b[1]-gap)


def point_distance(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    x, y = p[0]-a[0], p[1]-a[1]
    if not dx and not dy:
        return math.hypot(x, y)
    t = min(1, max(0, (x*dx+y*dy)/(dx*dx+dy*dy)))
    return math.hypot(x-t*dx, y-t*dy)


def cross(a, b, p):
    return (b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0])


def seg_gap(a, b, c, d):
    if cross(a, b, c)*cross(a, b, d) < 0 and cross(c, d, a)*cross(c, d, b) < 0:
        return 0
    return min(point_distance(a,c,d), point_distance(b,c,d),
               point_distance(c,a,b), point_distance(d,a,b))


@dataclass(frozen=True)
class Copper:
    label: str
    net: str
    layer: int     # 3 denotes both sides of a plated via
    a: tuple
    b: tuple
    radius: float
    kind: str      # pad, line, via
    rectangle: bool = False

    @property
    def bounds(self):
        x, y = self.a
        u, v = self.b
        r = self.radius
        return min(x,u)-r, min(y,v)-r, max(x,u)+r, max(y,v)+r

    @property
    def center(self):
        return (self.a[0]+self.b[0])/2, (self.a[1]+self.b[1])/2


def gap(a, b):
    if b.rectangle and not a.rectangle:
        return gap(b, a)
    if not a.rectangle:
        return seg_gap(a.a, a.b, b.a, b.b)-a.radius-b.radius
    x, y, u, v = a.bounds
    if b.rectangle:
        l, m, r, n = b.bounds
        return math.hypot(max(l-u, x-r, 0), max(m-v, y-n, 0))
    if any(x <= i <= u and y <= j <= v for i, j in (b.a,b.b)):
        return -b.radius
    corners = [(x,y), (x,v), (u,v), (u,y), (x,y)]
    return min(seg_gap(c,d,b.a,b.b) for c,d in zip(corners,corners[1:]))-b.radius


def pads(ref, part):
    for p in part["pads"]:
        n, net, layer, x, y, w, h, shape = p
        numbers(x,y,w,h,layer)
        require(isinstance(n,str) and n and isinstance(net,str) and type(layer) is int and layer in (1,2)
                and w > 0 and h > 0 and shape in ("rect","circle"), f"{ref} 焊盘不支持")
        label = f"{ref}.{n}"
        if shape == "circle":
            require(w == h, f"{label} 非圆")
            yield Copper(label,net,layer,(x,y),(x,y),w/2,"pad")
        else:
            yield Copper(label,net,layer,(x-w/2,y-h/2),(x+w/2,y+h/2),0,"pad",True)


def line(row, label="候选线"):
    net, layer, w, x, y, u, v = row
    numbers(layer,w,x,y,u,v)
    require(isinstance(net,str) and net and type(layer) is int and layer in (1,2) and w > 0 and (x,y)!=(u,v),
            f"{label} 的网名、图层、宽度或长度无效")
    return Copper(label,net,layer,(x,y),(u,v),w/2,"line")


def via(row, label="候选孔"):
    net, x, y, d, hole = row
    numbers(x,y,d,hole)
    require(isinstance(net,str) and net and 0 < hole < d, f"{label} 过孔尺寸或网络无效")
    return Copper(label,net,3,(x,y),(x,y),d/2,"via")


def copper(board):
    for ref, part in board["parts"].items():
        yield from pads(ref, part)
    for i, row in enumerate(board["tracks"]):
        yield line(row, f"T{i+1}")
    for i, row in enumerate(board["vias"]):
        yield via(row, f"VIA{i+1}")


def validate(board):
    require(board["unit"]=="mil" and board["layers"]==[1,2]
            and all(type(l) is int for l in board["layers"]), "仅支持明确的 mil 双层数据")
    extra = [k for k in ("arcs","pours","polygons","holes","slots","regions","cutouts",
                         "polylines","fills","blindVias","buriedVias","copperAreas","zones")
             if board.get(k)]
    require(not extra, f"存在未建模的图元，需专项复核 {extra}")
    require(not board.get("unsupported"), f"缺少几何覆盖，需专项复核 {board.get('unsupported')}")
    require(isinstance(board["tracks"],list) and isinstance(board["vias"],list)
            and isinstance(board["keepouts"],list), "缺少线段、过孔或禁布区数据")
    rect(board["box"])
    for box in board["keepouts"]:
        rect(box)
    rules = board["rules"]
    for k in ("width","clearance","grid","gap","edge"):
        numbers(rules[k])
        require(rules[k] > 0, f"规则 {k} 必须大于零")
    if "via" in rules:
        d,h = rules["via"]
        via(["check",0,0,d,h])
    require(board["parts"],"空 PCB")
    for ref,p in board["parts"].items():
        require(isinstance(ref,str) and ref and "." not in ref and isinstance(p["footprint"],str)
                and p["footprint"].strip(), "位号或封装无效")
        numbers(p["x"],p["y"],p["layer"])
        require(type(p["locked"]) is bool and type(p["layer"]) is int and p["layer"] in (1,2),
                f"{ref} 锁定或层信息错误")
        if "rotation" in p:
            numbers(p["rotation"])
            require(p["rotation"]%90==0,f"{ref} 非直角旋转")
        require(not any(p.get(k) for k in ("holes","slots","specialPads","fills")),
                f"{ref} 封装几何需专项复核")
        rect(p["body"])
        ps = list(pads(ref,p))
        require(ps and len({o.label for o in ps})==len(ps),f"{ref} 焊盘缺失或重号")
        require(all(o.layer==p["layer"] and contains(p["body"],o.bounds) for o in ps),
                f"{ref} 外框未含全部同面焊盘")
    return list(copper(board))


def space_error(a,b,clearance):
    if not a.layer & b.layer or not intersects(a.bounds,b.bounds,clearance):
        return None
    same = bool(a.net and a.net==b.net)
    kinds = {a.kind,b.kind}
    if same and "line" in kinds:
        return None
    dist = gap(a,b)
    if not same and dist<=EPS:
        return "SHORT"
    if kinds=={"via","pad"} and dist<=EPS:
        return "VIA_IN_PAD"
    if kinds=={"via"} and dist < clearance-EPS:
        return "VIA_GAP"
    if not same and dist < clearance-EPS:
        return "CLEARANCE"
    return None


def audit(board):
    objects = validate(board)
    rules, problems = board["rules"], []
    parts = board["parts"]
    for ref,p in parts.items():
        if not contains(board["box"],p["body"],rules["edge"]):
            problems.append(["BODY_EDGE",ref])
        if any(intersects(p["body"],z) for z in board["keepouts"]):
            problems.append(["BODY_KEEPOUT",ref])
    for x,y in combinations(parts,2):
        a,b = parts[x],parts[y]
        if a["layer"]==b["layer"] and intersects(a["body"],b["body"],rules["gap"]-EPS):
            problems.append(["OVERLAP",x,y])
    parent = list(range(len(objects)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    length = 0
    for i,a in enumerate(objects):
        if not contains(board["box"],a.bounds,rules["edge"]):
            problems.append(["COPPER_EDGE",a.label])
        if any(intersects(a.bounds,z) for z in board["keepouts"]):
            problems.append(["COPPER_KEEPOUT",a.label])
        if a.kind=="line":
            length += math.dist(a.a,a.b)
            if a.radius*2 < rules["width"]-EPS:
                problems.append(["WIDTH",a.label])
            x,y = map(abs,(a.a[0]-a.b[0],a.a[1]-a.b[1]))
            if min(x,y)>EPS and abs(x-y)>EPS:
                problems.append(["ANGLE",a.label])
        for j in range(i):
            b = objects[j]
            if not a.layer & b.layer or not intersects(a.bounds,b.bounds,rules["clearance"]):
                continue
            issue = space_error(a,b,rules["clearance"])
            if issue:
                problems.append([issue,a.label,b.label])
            if a.net and a.net==b.net and gap(a,b)<=EPS:
                parent[root(i)] = root(j)

    groups = defaultdict(lambda:defaultdict(list))
    for i,a in enumerate(objects):
        if a.net:
            groups[a.net][root(i)].append(a)
    opens = {}
    for net, islands in groups.items():
        ends = []
        for members in islands.values():
            pins = sorted(o.label for o in members if o.kind=="pad")
            if pins:
                ends.append(pins)
            else:
                problems.append(["ISOLATED",net,members[0].label])
        if len(ends)>1:
            opens[net] = sorted(ends)
    return dict(errors=problems, opens=opens, lengthMil=round(length,3),
                pads=sum(o.kind=="pad" for o in objects), vias=len(board["vias"]),
                tracks=len(board["tracks"]), parts=len(parts))

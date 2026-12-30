"""Deterministic, single-sheet placement from unrotated symbol geometry and logical nets."""
from collections import defaultdict
from dataclasses import dataclass
from math import ceil, floor
import re

from batch_plan import layout_warnings, point, prepare, require
from layout_preview import render
from ortho import Router, STEP

SIDES = {"left":(-1,0), "right":(1,0), "top":(0,1), "bottom":(0,-1)}


def rotate(x, y, angle):
    for _ in range(angle//90):
        x, y = -y, x
    return x, y


def snap(x):
    return round(x/STEP)*STEP


def move(box, x, y):
    a,b,c,d = box
    return a+x,b+y,c+x,d+y


def bounds(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def intersects(a, b, gap=0):
    return not (a[2]+gap < b[0] or b[2]+gap < a[0] or a[3]+gap < b[1] or b[3]+gap < a[1])


def width(text):
    return ceil(sum(9 if ord(c)>127 else 5 for c in text)/STEP)*STEP


@dataclass(frozen=True)
class Pin:
    ref: str
    num: str
    xy: tuple
    direction: tuple
    net: str | None
    name: str

    def offset(self, n):
        return tuple(x + n*d for x,d in zip(self.xy,self.direction))


class Part:
    def __init__(self, ref, geometry, nets, angle, spec, dnp):
        self.ref, self.angle = ref, angle
        self.model, self.footprint = geometry["name"], geometry["footprint"]
        self.x = self.y = 0
        a,b,c,d = geometry["body"]
        point([a,b])
        point([c,d])
        require(a<c and b<d, "无效器件外框 "+ref)
        corners = [rotate(a,b,angle),rotate(c,d,angle)]
        self.body = bounds([(*v,*v) for v in corners])
        self.pins = []
        for num, raw in geometry["pins"].items():
            x,y,side,*name = raw
            point([x,y])
            require(side in SIDES and x%STEP==y%STEP==0, f"{ref}.{num} 需四向引脚且坐标在 5 单位网格上")
            self.pins.append(Pin(ref,num,rotate(x,y,angle),rotate(*SIDES[side],angle),nets[num],
                                 str(name[0]) if name else num))
        # Anchor both visible attributes outside the body, away from pin breakouts.
        self.extent = bounds([self.body]+[(*p.xy,*p.xy) for p in self.pins])
        left,bottom,right,top = self.body
        vertical = any(p.direction[1] for p in self.pins)
        self.title = ref + (" DNP" if dnp else "")
        self.caption = spec.split()[0] if spec.strip() and ref.startswith(("C","R","L")) else self.model
        span = max(width(self.caption),width(self.title),25)
        if vertical and not any(p.direction[0] for p in self.pins):
            tx,ty = ceil(right)+10, 3
        elif vertical:
            tx,ty = ceil(self.extent[2])+10, ceil(self.extent[3])+15
        elif len(self.pins)==2:
            tx,ty = -ceil(span/2),ceil(top)+20
        else:
            tx,ty = floor(left),ceil(top)+20
        self.text = (tx,ty-12,tx+span,ty+10)
        self.box = bounds([self.text,self.extent])
        self.dnp = dnp

    def shift(self,x,y):
        self.x += x
        self.y += y
        for attr in ("box","body","extent","text"):
            setattr(self,attr,move(getattr(self,attr),x,y))
        self.pins = [Pin(p.ref,p.num,(p.xy[0]+x,p.xy[1]+y),p.direction,p.net,p.name) for p in self.pins]

    def emit(self, layout):
        layout["parts"][self.ref] = [self.model,self.footprint,self.x,self.y,self.angle,
                                      {p.num:list(p.xy) for p in self.pins}]
        x,y,_,_ = self.text
        if self.ref.startswith("C") and re.fullmatch(r"\d+(?:\.\d+)?[pnuµμm]?F",self.caption,re.I):
            layout.setdefault("displayNames",{})[self.ref] = self.caption
        layout["attributes"][self.ref] = [
            dict(key=key,x=x,y=y+dy,keyVisible=False,valueVisible=True,rotation=0)
            for key,dy in [("Designator",12),("Name",0)]]
        if self.dnp:
            layout["texts"].append(dict(text="DNP",x=x+width(self.ref)+5,y=y+12))


def classify(nets, overrides):
    rails = {}
    for n in nets:
        name = n.upper()
        if n.startswith("@") or re.search(
                r"(?:^|_)(?:GPIO\d*|IO\d+|EN|FB|SENSE|ADC\d*|SW|PG|MON|DET|CTRL|PWM|RESET|"
                r"TXD?|RXD?|SDA|SCL|SCK|MOSI|MISO|CLK|INT|DATA|CS|DP|DM)(?:_|$)", name):
            continue
        suffix = name.rsplit("_", 1)[-1]
        if suffix in ("GND","AGND","DGND","PGND"):
            rails[n] = "Ground"
        elif re.fullmatch(r"\+?(?:\d+(?:\.\d+)?V|\d+V\d+|V(?:CC|DD|IN|OUT|BAT))", suffix):
            rails[n] = "Power"
    for n,kind in overrides.items():
        require(n in nets and not n.startswith("@") and kind in ("Ground","Power","Signal"),
                f"未定义网络或未知类别 {n}")
        if kind=="Signal":
            rails.pop(n,None)
        else:
            rails[n]=kind
    return rails


def place(plan, symbols, hints, rails, spacing):
    parts = plan["components"]
    allnets = {r:set(p["pins"].values())-{None} for r,p in parts.items()}
    signals = {r:n-set(rails) for r,n in allnets.items()}
    root = hints.get("anchor") or max(parts,key=lambda r:(r.startswith("U"),len(parts[r]["pins"]),len(signals[r])))
    require(root in parts, "主器件位号不存在")
    placed = {}

    def make(ref, angle):
        angle = hints.get("rotations",{}).get(ref,angle)
        require(angle in (0,90,180,270), "旋转角应为 90 度的倍数")
        return Part(ref,symbols[ref],parts[ref]["pins"],angle,hints.get("specs",{}).get(ref,""),
                    parts[ref].get("dnp",False))

    def put(p, x, y, step):
        for i in range(len(parts)*5+5):
            dx,dy = snap(x+i*step[0]),snap(y+i*step[1])
            if not any(intersects(move(p.box,dx,dy),q.box,spacing) for q in placed.values()):
                p.shift(dx,dy)
                placed[p.ref]=p
                return
        raise ValueError("找不到空闲位置 "+p.ref)

    def orient(ref, desired):
        def score(p):
            return sum(weight for pin in p.pins for net,direction,weight in desired
                       if pin.net==net and pin.direction==direction)
        return max((make(ref,a) for a in (0,90,180,270)),key=score)

    hub = make(root,0)
    put(hub,0,0,(0,0))
    remaining = sorted(set(parts)-{root})
    split = set()
    # Keep a shared signal pair with its protection/termination and connector.
    # Only named nets may be split between this bank and the main symbol.
    clusters = defaultdict(list)
    for r in remaining:
        if len(signals[r])==2 and not any(n.startswith("@") for n in signals[r]):
            clusters[tuple(sorted(signals[r]))].append(r)
    secondary = {r for pair,refs in clusters.items() if len(refs)>1 for r in refs}
    # Prefer rare signal links; ubiquitous ground has little placement information.
    def links(ref):
        return [(4 if pin.net in signals[ref] else 2 if rails.get(pin.net)=="Power" else 1, pin)
                for part in placed.values() for pin in part.pins if pin.net in allnets[ref]]
    while any(r not in secondary for r in remaining):
        choices = [r for r in remaining if r not in secondary]
        ref = max(choices,key=lambda r:sum(w for w,p in links(r)))
        remaining.remove(ref)
        attached = links(ref)
        link = max(attached,key=lambda pair:pair[0])[1] if attached else None
        dx,dy = link.direction if link else (1,0)
        x,y = link.xy if link else (hub.extent[2],0)
        desired = [(n,(0,-1 if rails[n]=="Ground" else 1),6) for n in allnets[ref] if n in rails]
        if link:
            desired.append((link.net,(-dx,-dy),3))
        item = orient(ref,desired)
        # Leave room for power flags above/below a vertical shunt and a label on the trunk.
        distance = max(100,spacing+60, (width(link.net)+65 if link and link.net in signals[ref] else 0))
        x += dx*distance
        y += dy*distance
        if dx and any(p.direction[1] for p in item.pins):
            if dx<0 and item.text[0]>item.body[2]:
                item.text = move(item.text, -item.text[2]+floor(item.body[0])-10, 0)
                item.box = bounds([item.text,item.extent])
            rise = 1 if y>=0 else -1
            shunt=ref.startswith("C") and dx>0 and any(rails.get(n)=="Ground" for n in allnets[ref])
            if shunt or (signals[ref] and any(rails.get(n)=="Ground" for n in allnets[ref])):
                rise = -1
            siblings = placed[link.ref].pins if link else []
            same_side = [q for q in siblings if q.direction==(dx,dy) and q.net in signals.get(q.ref,set())]
            if not signals[ref] and not same_side and link and not shunt:
                y -= next(pin.xy[1] for pin in item.pins if pin.net==link.net)
            else:
                y += rise * (70 if not signals[ref] else 55)
        put(item,x,y,(dx*40,dy*40))

    for pair,refs in clusters.items():
        if len(refs)<2:
            continue
        host = [p for p in hub.pins if p.net in pair]
        side = -1 if sum(p.direction[0] for p in host)<0 else 1
        edge = (max(p.box[2] for p in placed.values()) if side>0 else
                min(p.box[0] for p in placed.values()))
        x = snap(edge+side*(60+spacing))
        split.update((n,r) for n in pair for r in refs)
        # Align the two branches of a differential pair by actual pin order.
        vertical, horizontal, connectors = [],[],[]
        for r in refs:
            if len(parts[r]["pins"])==2:
                horizontal.append(r)
            elif len({pin[2] for pin in symbols[r]["pins"].values()})==1:
                connectors.append(r)
            else:
                vertical.append(r)
        order = list(pair)
        for i,r in enumerate(vertical):
            item = orient(r,[(n,(0,1),3) for n in pair]+
                          [(n,(0,-1),4) for n in allnets[r] if rails.get(n)=="Ground"])
            order = [pin.net for pin in sorted(item.pins,key=lambda p:p.xy[0]) if pin.net in pair]
            put(item,x,-95-i*(100+spacing),(0,-40))
        for i,r in enumerate(horizontal):
            item = orient(r,[(order[0],(-1,0),1),(order[-1],(1,0),1)])
            put(item,x,i*(45+spacing),(0,40))
        for i,r in enumerate(connectors):
            item = orient(r,[(n,(-side,0),1) for n in pair])
            put(item,x+side*(95+spacing),85+i*(55+spacing),(0,40))

    area = hints.get("area",[50,100,1100,785])
    a,b,c,d = area
    point([a,b])
    point([c,d])
    left,bottom,right,top = bounds([p.box for p in placed.values()])
    delta = (snap((a+c-left-right)/2),snap((b+d-top-bottom)/2))
    for p in placed.values():
        p.shift(*delta)
        require(p.box[0]>a and p.box[1]>b and p.box[2]<c and p.box[3]<d,
                f"布局超出可用区域 {p.ref}")
    return list(placed.values()),split,area


def generate(plan, symbols, hints):
    parts = plan["components"]
    for key in ("rotations","models","footprints","specs","symbolCopies"):
        require(set(hints.get(key,{})) <= set(parts), "偏好中有未知位号 "+key)
    require(set(symbols)==set(parts), "器件与库几何位号不符")
    for r,p in parts.items():
        g = symbols[r]
        require(g["code"]==p["code"] and set(g["pins"])==set(p["pins"]), "料号或脚号不符 "+r)
        for field, target in (("models","name"),("footprints","footprint")):
            wanted = hints.get(field,{}).get(r) or p.get(field[:-1])
            require(not wanted or wanted==g[target], "型号或封装冲突 "+r)
    nets = {n for p in parts.values() for n in p["pins"].values() if n}
    rails = classify(nets, {**plan.get("rails", {}), **hints.get("rails", {})})
    failures = []
    for spacing in (35,55,25):
        try:
            placed,split,area = place(plan,symbols,hints,rails,spacing)
            layout = dict(parts={},specs=hints.get("specs",{}),attributes={},texts=[],routes=[],terminals=[])
            if hints.get("symbolCopies"):
                layout["symbolCopies"] = hints["symbolCopies"]
            for p in placed:
                p.emit(layout)
            router = Router(placed,rails,area)
            router.route(layout,split)
            job = prepare(plan,layout)
            warnings = layout_warnings(job["layout"])
            return layout,render(placed,layout,job["layout"]["terminals"]),dict(parts=len(placed),groups=len(layout["routes"]),
                  segments=sum(len(r["paths"]) for r in layout["routes"]),terminals=len(layout["terminals"]),
                  spacing=spacing,rails=rails,checked=True,layoutWarningCount=len(warnings),layoutWarnings=warnings[:3])
        except ValueError as exc:
            failures.append(str(exc))
    raise ValueError("自动布局未通过，未执行绘制。" + " / ".join(dict.fromkeys(failures)))

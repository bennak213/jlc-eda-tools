"""Coordinates and conservative clearance estimates for the compiled schematic."""
from dataclasses import dataclass
from math import ceil, floor
import re


@dataclass(frozen=True)
class Label:
    text: str
    source: str
    x: float
    y: float
    align: str = "start"
    angle: int = 0
    fixed: bool = True
    group: int | None = None

    def box(self):
        # Coordinates are the horizontal text anchor and vertical centre, Y up.
        width = sum(7 if ord(c)>127 else 4.25 for c in self.text)
        left = -width * {"start":0, "middle":.5, "end":1}[self.align]
        a,b,c,d = left,-3,left+width,3
        for _ in range(int(self.angle // 90)):
            a,b,c,d = -d,a,-b,c
        return self.x+a,self.y+b,self.x+c,self.y+d


def terminal_label(t):
    net, x, y = t["net"], t["x"], t["y"]
    if t.get("nameAt"):
        u,v,mode = t["nameAt"]
        return Label(net,net,u,v+(-4,0,4)[(mode-1)%3],("start","middle","end")[(mode-1)//3])
    # Old modules retained the editor's default positioning. Never turn a guess
    # about that default into an overlap warning or a new placement coordinate.
    angle = t.get("rotation",0)
    if t["type"] in ("IN","OUT","BI"):
        angle = (angle + (90 if t["type"] == "IN" else 270)) % 360
        gap = 23
    else:
        gap = 14 if t["type"] == "Power" else 24
        if t["type"] != "Power":
            angle = (angle+180)%360
    dx,dy,align = {0:(0,1,"middle"),180:(0,-1,"middle"),
                   90:(-1,0,"end"),270:(1,0,"start")}[angle]
    return Label(net,net,x+dx*gap,y+dy*gap,align,fixed=False)


def caption(c, spec):
    expr = c.get("nameExpression") or ""
    if expr and not expr.startswith("="):
        return expr,True
    if expr in ("","={Value}") and re.fullmatch(r"[RCLX]\d+",c["ref"]) and spec:
        match = re.search(r"(?:阻值|容值|电容值|电感值|频率)[:：]\s*([^;；\s]+)",spec)
        if match:
            return match[1],False
        if re.match(r"^[0-9.]",spec):
            return re.split(r"[;；\s]",spec,1)[0],False
    return c.get("mpn") or c["name"],False


def labels(job):
    layout = job["layout"]
    for c in layout.get("components",[]):
        ref = c["ref"]
        name,literal = caption(c,job.get("specs",{}).get(ref))
        for sub in c.get("subParts",[{}]):
            attrs = [a for a in c.get("attributes",[]) if a.get("subPartName")==sub.get("subPartName")]
            if not any(a["key"]=="Designator" for a in attrs):
                yield Label(ref,ref,c["x"]+sub.get("dx",0)+8,c["y"]+sub.get("dy",0)+12,fixed=False)
            for a in attrs:
                key = a["key"]
                if not a.get("valueVisible") or key not in ("Designator","Name","Value"):
                    continue
                value = ref if key=="Designator" else name
                yield Label(value,ref+"."+key,a["x"],a["y"],angle=a.get("rotation",0),
                            fixed=key=="Designator" or bool(literal))
    for i,(net,at) in enumerate(zip(layout["wireNets"],layout["labelAt"])):
        if not net:
            continue
        if at:
            yield Label(net,f"{net}（导线组 {i}）",at[0],at[1]+4.5,group=i)
        elif not any(t.get("net")==net and any((t["x"],t["y"]) in ((x,y),(u,v))
                         for x,y,u,v in layout["wires"][i]) for t in layout["terminals"]):
            x,y,u,v = max(layout["wires"][i],key=lambda s:abs(s[2]-s[0]))
            yield Label(net,net,(x+u)/2,(y+v)/2+4.5,"middle",fixed=False)
    for t in layout["terminals"]:
        if "net" in t:
            yield terminal_label(t)
    for t in layout.get("texts",[]):
        yield Label(t["text"],t["text"],t["x"],t["y"],angle=t.get("rotation",0))


def span(text):
    return sum(9 if ord(ch)>127 else 5 for ch in text)


def free_position(choices, width, obstacles):
    """Slide a new, unpinned label on a horizontal segment, never across a tap."""
    for free,right,y,left in sorted(choices,reverse=True):
        start,end = left+5,right-width-5
        # Find a clear interval, starting at the preferred end. Each jump
        # clears at least one obstacle, even for very long wires.
        x = end if free else start
        while start<=x<=end:
            block = next(((a,c) for a,b,c,d in obstacles
                          if b<y+9 and d>y and a<x+width+1 and c>x-1),None)
            if block is None:
                return [x,y]
            a,c = block
            x = 5*floor((a-width-1)/5) if free else 5*ceil((c+1)/5)
    return None


def overlaps(items, wires):
    """Report only intersections inside a known text placement, ignoring edge touches."""
    lines = [(i,min(x,u),min(y,v),max(x,u),max(y,v))
             for i,group in enumerate(wires) for x,y,u,v in group if (x,y)!=(u,v)]
    previous = []
    for item in items:
        if not item.fixed:
            continue
        if item.group is not None:
            # A single horizontal run can be split at several T junctions.
            i,x,y = item.group,item.x,item.y-4.5
            right = x
            for start,end in sorted((min(a,c),max(a,c)) for a,b,c,d in wires[i] if b==y==d):
                if start<=right<end:
                    right = end
            width = span(item.text)
            if right-x<width:
                yield [item], f"导线组 {i} 标签 {item.text} 预计需 {width}，右侧水平线长 {right-x}"
        a,b,c,d = item.box()
        for i,x,y,u,v in lines:
            if x<c-1 and u>a+1 and y<d and v>b:
                yield [item], f"{item.source} 在 ({item.x:g}, {item.y:g}) 附近可能压住导线组 {i}"
                break
        for other,x,y,u,v in previous:
            if x<c-1 and u>a+1 and y<d-1 and v>b+1:
                yield [other,item], f"{item.source} 与 {other.source} 文字可能重叠"
        previous.append((item,a,b,c,d))

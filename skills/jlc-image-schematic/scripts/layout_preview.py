"""Draw a standalone planning SVG. Body outlines are not EDA library artwork."""
from collections import Counter
from html import escape
import re
from types import SimpleNamespace

from layout_annotations import labels, overlaps, terminal_label


def _parts(job):
    """Use the compiled pin positions. Infer only missing symbol outlines."""
    sides = {"left":(-1,0),"right":(1,0),"top":(0,1),"bottom":(0,-1)}
    for c in job["layout"]["components"]:
        ref = c["ref"]
        nets = job["plan"]["components"][ref]["pins"]
        binding = c.get("symbolCopy",{}).get("pins",{})
        for sub in c.get("subParts",[{}]):
            raw = [p for p in c["pins"] if p.get("subPartName")==sub.get("subPartName")]
            if not raw:
                continue
            xs,ys = Counter(p["x"] for p in raw), Counter(p["y"] for p in raw)
            left,right,bottom,top = min(xs),max(xs),min(ys),max(ys)
            cx,cy = c["x"]+sub.get("dx",0),c["y"]+sub.get("dy",0)
            pins = []
            for p in raw:
                n,x,y = str(p["number"]),p["x"],p["y"]
                if n in binding:
                    dx,dy = sides[binding[n][2]]
                    for _ in range(int(c.get("rotation",0)//90)):
                        dx,dy = -dy,dx
                elif ((x in (left,right) and left!=right and
                       (y not in (bottom,top) or xs[x]>=ys[y] or top==bottom))
                      or (left==right and x!=cx and len(raw)>2)):
                    dx,dy = (1 if x>cx else -1),0
                else:
                    dx,dy = 0,(1 if y>cy else -1)
                pins.append(SimpleNamespace(xy=(x,y),num=n,direction=(dx,dy),net=nets[n],
                             name=p.get("name") or (binding[n][3] if n in binding else n)))
            directions = {p.direction for p in pins}
            a = left+10 if (-1,0) in directions else min(left-10,cx-8)
            b = bottom+10 if (0,-1) in directions else min(bottom-10,cy-8)
            u = right-10 if (1,0) in directions else max(right+10,cx+8)
            v = top-10 if (0,1) in directions else max(top+10,cy+8)
            if len(raw)==2 and (left==right or bottom==top):
                gap = 2 if ref.startswith("C") else 10
                if left==right:
                    a,u,b,v = left-6,left+6,(top+bottom)/2-gap,(top+bottom)/2+gap
                else:
                    a,u,b,v = (right+left)/2-gap,(right+left)/2+gap,top-5,top+5
            if a>=u:
                a,u = cx-5,cx+5
            if b>=v:
                b,v = cy-5,cy+5
            spec = job.get("specs",{}).get(ref) or ""
            yield SimpleNamespace(ref=ref,body=(a,b,u,v),pins=pins,
                                  led=bool(re.search("LED|发光二极管",spec,re.I)))


def review(job, version):
    """Preview the same final, translated job that is bound to the review card."""
    final = job["layout"]
    drawing = dict(routes=[dict(paths=[(s[:2],s[2:]) for s in group if s[:2]!=s[2:]])
                           for group in final["wires"]],terminals=[])
    items = list(labels(job))
    conflicts = list(overlaps(items,final["wires"]))
    marked = {item for affected,_ in conflicts for item in affected}
    drawing["frames"] = final.get("frames",[])
    svg = render(list(_parts(job)),drawing,final["terminals"],items,marked,version)
    return svg,[message for _,message in conflicts]


def render(parts, layout, terminals=None, annotations=None, marked=(), version=""):
    # Invert only geometry, so text stays upright.
    elements=[]
    points=[]
    wire,ink,blue,body="#087761","#26385a","#1644a0","#9b3628"

    def segment(x,y,u,v,color):
        points.extend(((x,y),(u,v)))
        elements.append(f'<path d="M{x} {-y} L{u} {-v}" stroke="{color}" fill="none"/>')

    def label(x,y,text,size=7,color=blue,align="start",angle=0):
        length=sum(1 if ord(ch)>127 else .63 for ch in text)*size
        left=x-{"start":0,"middle":.5,"end":1}[align]*length
        points.extend(((left,y),(left+length,y+size)))
        transform = f' transform="rotate({-angle} {x} {-y})"' if angle else ""
        elements.append(f'<text x="{x}" y="{-y}" font-size="{size}" text-anchor="{align}"{transform} '
                        f'fill="{color}">{escape(text)}</text>')

    for x,y,width,height in layout.get("frames",[]):
        points.extend(((x,y),(x+width,y-height)))
        elements.append(f'<rect x="{x}" y="{-y}" width="{width}" height="{height}" stroke="#344453" fill="none"/>')
    pins=Counter(pin.xy for p in parts for pin in p.pins)
    for p in parts:
        a,b,c,d=p.body
        points.extend(((a,b),(c,d)))
        capacitor=bool(re.fullmatch(r"C\d+",p.ref)) and len(p.pins)==2
        coil=bool(re.fullmatch(r"L\d+",p.ref)) and len(p.pins)==2 and p.pins[0].xy[1]==p.pins[1].xy[1]
        # Never infer polarity from pin numbers or the letter D alone.
        diode = (len(p.pins)==2 and {q.name for q in p.pins}=={"A","K"}
                 and (p.pins[0].xy[0]==p.pins[1].xy[0] or p.pins[0].xy[1]==p.pins[1].xy[1]))
        if diode:
            x,y = next(q.xy for q in p.pins if q.name=="A")
            u,v = next(q.xy for q in p.pins if q.name=="K")
            dx,dy = (u>x)-(u<x),(v>y)-(v<y)
            def diode_point(along,across):
                return (x+u)/2+along*dx-across*dy,(y+v)/2+along*dy+across*dx
            segment(x,y,*diode_point(-5,0),body)
            segment(u,v,*diode_point(5,0),body)
            segment(*diode_point(-5,-6),*diode_point(-5,6),body)
            segment(*diode_point(5,-6),*diode_point(5,6),body)
            for side in (-6,6):
                segment(*diode_point(-5,side),*diode_point(5,0),body)
            if getattr(p,"led",False):
                for offset in (-5,0):
                    tip = diode_point(offset+6,-13)
                    segment(*diode_point(offset,-7),*tip,body)
                    segment(*diode_point(offset+3,-13),*tip,body)
                    segment(*diode_point(offset+6,-10),*tip,body)
        elif coil:
            mid=(d+b)/2
            step=(c-a)/4
            elements.append(f'<path d="M{a} {-mid}'+f' q{step/2} -8 {step} 0'*4+f'" stroke="{body}" fill="none"/>')
        elif not capacitor:
            elements.append(f'<rect x="{a}" y="{-d}" width="{c-a}" height="{d-b}" fill="#fff" stroke="{body}"/>')
        if getattr(p,"dot",None):
            u,v,r=p.dot
            elements.append(f'<circle cx="{p.x+u}" cy="{-p.y-v}" r="{r}" stroke="{body}" fill="none"/>')
        if annotations is None:
            x,y,_,_=p.text
            label(x,y+12,p.title,8,ink)
            label(x,y,p.caption)
        for pin in p.pins:
            x,y=pin.xy
            dx,dy=pin.direction
            u=c if dx>0 else a if dx<0 else x
            v=d if dy>0 else b if dy<0 else y
            if capacitor:
                if dy:
                    v=(d+b)/2+dy*2
                    segment(a,v,c,v,body)
                else:
                    u=(a+c)/2+dx*2
                    segment(u,b,u,d,body)
            if not diode:
                segment(x,y,u,v,body)
            if pin.net is None:
                segment(x-2,y-2,x+2,y+2,blue)
                segment(x-2,y+2,x+2,y-2,blue)
            if len(p.pins)>2:
                anchor="start" if dx<0 else "end" if dx>0 else "middle"
                text=pin.name if len(pin.name)*4<(c-a)/2 else pin.num
                label(u-dx*3,v-2-dy*6,text,6,ink,anchor)
                if dx and text!=pin.num and len(pin.num)>2:
                    # Combined connector numbers (A1B12, A4B9) extend away from the pin name.
                    label(u+dx*2,y+1,pin.num,5,body,"end" if dx<0 else "start")
                elif dx and text!=pin.num:
                    label(x-dx*2,y+1,pin.num,5,body,anchor)
                elif dy and text!=pin.num:
                    label(x-2,(y+v)/2-2,pin.num,5,body,"end")
    if terminals is None:
        terminals = [dict(type=k,net=n,x=x,y=y,rotation=a[0] if a else 0)
                     for k,n,(x,y),*a in layout["terminals"]]
    for t in terminals:
        pins[t["x"],t["y"]] += 1
    for r in layout["routes"]:
        degree=Counter()
        for a,b in r["paths"]:
            segment(*a,*b,wire)
            degree.update((tuple(a),tuple(b)))
        for (x,y),n in degree.items():
            if n+pins[x,y]>2:
                elements.append(f'<circle cx="{x}" cy="{-y}" r="2" fill="{body}"/>')
        if r.get("label"):
            x,y=r["at"]
            label(x,y+1,r["label"])
    for t in terminals:
        kind,net,x,y=t["type"],t["net"],t["x"],t["y"]
        angle=t.get("rotation",0)
        def local(u,v):
            for _ in range(int(angle//90)):
                u,v=-v,u
            return x+u,y+v
        if kind=="Power":
            segment(x,y,*local(0,8),body)
            segment(*local(-6,8),*local(6,8),body)
        elif kind in ("IN","OUT","BI"):
            sign = -1 if kind=="IN" else 1
            path = [(0,0),(5*sign,4),(16*sign,4),(20*sign,0),(16*sign,-4),(5*sign,-4),(0,0)]
            for start,end in zip(path,path[1:]):
                segment(*local(*start),*local(*end),body)
        else:
            segment(x,y,*local(0,-8),body)
            for i in range(3):
                length=8-i*3
                segment(*local(-length,-8-3*i),*local(length,-8-3*i),body)
    if annotations is None:
        annotations = [terminal_label(t) for t in terminals]
    for item in annotations:
        a,b,c,d=item.box()
        points.extend(((a,b),(c,d)))
        if item in marked:
            elements.append(f'<rect x="{a-1}" y="{-d-1}" width="{c-a+2}" height="{d-b+2}" '
                            'stroke="#c76006" fill="#ffbd55" fill-opacity=".22" stroke-dasharray="2 1"/>')
        label(item.x,item.y-2.5,item.text,7,blue,item.align,item.angle)
    xs,ys=zip(*points)
    x,y=min(xs)-22,-max(ys)-22
    w,h=max(xs)-min(xs)+44,max(ys)-min(ys)+44
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}" '
            f'width="{w*2}" height="{h*2}" font-family="Arial, sans-serif" stroke-width="0.9">'
            f'<title>Layout preview • symbol envelopes {escape(version)}</title><rect x="{x}" y="{y}" width="{w}" height="{h}" fill="white"/>'
            + "\n".join(elements) + "</svg>")

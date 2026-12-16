"""Draw a standalone planning SVG. Body outlines are not EDA library artwork."""
from collections import Counter
from html import escape


def render(parts, layout):
    # Invert only geometry, so text stays upright.
    elements=[]
    points=[]
    wire,ink,blue,body="#087761","#26385a","#1644a0","#9b3628"

    def segment(x,y,u,v,color):
        points.extend(((x,y),(u,v)))
        elements.append(f'<path d="M{x} {-y} L{u} {-v}" stroke="{color}" fill="none"/>')

    def label(x,y,text,size=7,color=blue,align="start"):
        length=sum(1 if ord(ch)>127 else .63 for ch in text)*size
        left=x-{"start":0,"middle":.5,"end":1}[align]*length
        points.extend(((left,y),(left+length,y+size)))
        elements.append(f'<text x="{x}" y="{-y}" font-size="{size}" text-anchor="{align}" '
                        f'fill="{color}">{escape(text)}</text>')

    pins=Counter(pin.xy for p in parts for pin in p.pins)
    for p in parts:
        a,b,c,d=p.body
        points.extend(((a,b),(c,d)))
        capacitor=p.ref.startswith("C") and len(p.pins)==2
        if not capacitor:
            elements.append(f'<rect x="{a}" y="{-d}" width="{c-a}" height="{d-b}" fill="#fff" stroke="{body}"/>')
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
            segment(x,y,u,v,body)
            if pin.net is None:
                segment(x-2,y-2,x+2,y+2,blue)
                segment(x-2,y+2,x+2,y-2,blue)
            if len(p.pins)>2:
                anchor="start" if dx<0 else "end" if dx>0 else "middle"
                text=pin.name if len(pin.name)*4<(c-a)/2 else pin.num
                label(u-dx*3,v-2-dy*6,text,6,ink,anchor)
                if dx and text!=pin.num:
                    label(x-dx*2,y+1,pin.num,5,body,anchor)
    for _,_,at in layout["terminals"]:
        pins[tuple(at)] += 1
    for r in layout["routes"]:
        degree=Counter()
        for a,b in r["paths"]:
            segment(*a,*b,wire)
            degree.update((tuple(a),tuple(b)))
        for (x,y),n in degree.items():
            if n+pins[x,y]>2:
                elements.append(f'<circle cx="{x}" cy="{-y}" r="2" fill="{wire}"/>')
        if r.get("label"):
            x,y=r["at"]
            label(x,y+1,r["label"])
    for kind,net,(x,y) in layout["terminals"]:
        if kind=="Power":
            segment(x,y,x,y+9,body)
            segment(x-6,y+9,x+6,y+9,body)
            label(x,y+12,net,7,blue,"middle")
        else:
            segment(x,y,x,y-8,body)
            for i in range(3):
                length=8-i*3
                segment(x-length,y-8-3*i,x+length,y-8-3*i,body)
            label(x,y-23,net,7,blue,"middle")
    xs,ys=zip(*points)
    x,y=min(xs)-22,-max(ys)-22
    w,h=max(xs)-min(xs)+44,max(ys)-min(ys)+44
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}" '
            f'width="{w*2}" height="{h*2}" font-family="Arial, sans-serif" stroke-width="0.9">'
            f'<title>Layout preview • symbol envelopes</title><rect x="{x}" y="{y}" width="{w}" height="{h}" fill="white"/>'
            + "\n".join(elements) + "</svg>")

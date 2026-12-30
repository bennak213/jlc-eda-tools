"""Reference placements in schematic units. All pin coordinates come from the editor."""
from auto_layout import rotate
from library import require


def compact(code,plan,symbols):
    parts=plan["components"]
    view=dict(parts={},attributes={},displayNames={},routes=[],leads={},terminals=[],
              specs={r:c["spec"] for r,c in parts.items()})

    def put(ref,x,y,angle=0,label=None):
        g=symbols[ref]
        pts={}
        for pin,(u,v,*_) in g["pins"].items():
            u,v=rotate(u,v,angle)
            pts[pin]=[x+u,y+v]
        view["parts"][ref]=[g["name"],g["footprint"],x,y,angle,pts]
        tx,ty=label or (x+13,y+6)
        view["attributes"][ref]=[dict(key=k,x=tx,y=ty-i*12,rotation=0,keyVisible=False,valueVisible=True)
                                 for i,k in enumerate(("Designator","Name"))]
        view["displayNames"][ref]=parts[ref]["spec"]

    def wire(*paths):
        view["routes"].append(dict(paths=list(paths)))

    def flag(net,x,y):
        view["terminals"].append(["Ground" if net=="GND" else "Power",net,[x,y]])

    def stub(pin,net,x,y):
        wire([pin,[x,y]])
        flag(net,x,y)

    if code=="C347222":
        put("U1",300,300,label=(250,342))
        put("C1",165,255,270,(120,261))
        put("C2",420,255,270)
        wire(["U1.3",[165,290],[165,325]],[[165,290],"C1.1"])
        flag("VIN",165,325)
        wire(["U1.2",[225,300],[225,210],[390,210],[390,300],"U1.4"],
             [[390,300],[420,300],[420,325]],[[420,300],"C2.1"])
        flag("3V3",420,325)
        wire(["U1.1",[200,310],[200,270]])
        flag("GND",200,270)
        for x,r in [(165,"C1"),(420,"C2")]:
            stub(r+".2","GND",x,230)
    elif code=="C19191089":
        put("U1",300,300,label=(270,360))
        put("C1",155,350,270)
        put("C2",190,225,270)
        put("C3",500,205,270)
        put("C4",390,280,270)
        put("L1",435,310,label=(420,340))
        put("R1",420,205,270)
        put("D1",420,150,90)
        wire(["U1.1",[235,310],[235,370],"C1.1"])
        stub("C1.2","GND",155,315)
        wire(["U1.2",[215,300],[215,265],[190,265],[100,265]],[[190,265],"C2.1"])
        flag("VBAT",100,265)
        stub("C2.2","GND",190,190)
        wire(["U1.8",[390,310],"L1.1"],[[390,310],"C4.1"])
        wire(["U1.7",[365,300],[365,260],"C4.2"])
        wire(["U1.6",[355,290],[355,245],[500,245],[500,310],"L1.2"],
             [[500,245],"C3.1"],[[500,310],[500,345]])
        flag("VIN",500,345)
        stub("C3.2","GND",500,170)
        wire(["U1.9",[355,320],[355,395],[395,395],[395,380]])
        flag("GND",395,380)
        wire(["R1.2","D1.2"])
        stub("D1.1","GND",420,120)
        led=["U1.5",[345,280],[345,225]]
        idx=2
        if "R2" in parts and parts["R2"]["pins"]["1"]=="@LED":
            put("R2",365,165,270)
            wire(led+[[365,225],"R1.1"],[[365,225],"R2.1"])
            stub("R2.2","GND",365,120)
            idx+=1
        else:
            wire(led+["R1.1"])
        if "R"+str(idx) in parts:
            r="R"+str(idx)
            put(r,250,205,270)
            wire(["U1.4",[250,280],r+".1"])
            stub(r+".2","GND",250,165)
        else:
            view["routes"].append(dict(paths=[["U1.4",[245,280],[245,210],[305,210]]],
                                       label="NTC",at=[250,210]))
    else:
        require(code=="C701342","未知布局")
        put("U1",300,300,label=(225,460))
        for number,net in parts["U1"]["pins"].items():
            if net:
                side=symbols["U1"]["pins"][number][2]
                pin="U1."+number
                if side=="top":
                    view["routes"].append(dict(paths=[[pin,[405,430]]],label=net,at=[345,430]))
                else:
                    x,y=view["parts"]["U1"][5][number]
                    end=x-80 if side=="left" else x+80
                    view["routes"].append(dict(paths=[[pin,[end,y]]],label=net,at=[min(x,end)+10,y]))
        put("C1",155,120,270)
        put("C2",220,120,270)
        put("R1",330,150,270)
        put("C3",330,90,270)
        wire(["C1.1",[155,160],[220,160],"C2.1"],[[155,160],[155,180]])
        flag("3V3",155,180)
        wire(["C1.2",[155,80],[220,80],"C2.2"],[[155,80],[155,60]])
        flag("GND",155,60)
        stub("R1.1","3V3",330,185)
        view["routes"].append(dict(paths=[["R1.2",[330,120],"C3.1"],[[330,120],[420,120]]],
                                   label="EN",at=[370,120]))
        stub("C3.2","GND",330,55)
    return view

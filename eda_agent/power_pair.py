"""Compact A4 layout for two pinned, verified revisions. Never changes their pin lists."""
import batch_plan

CHARGER = "83fff40f012b4af2e4f2d3978fd77c400f3bc478111a05e42cd09c3f195588e3"
CONVERTER = "3cbea5f333cc005d3647b5bb8cc9996372c5d59f11ff28fefa54a2338e4df12d"
USB_MODEL = "TYPEC-304YSSW-ACP16"
USB_CODE = "C2840392"
USB_FOOTPRINT = "USB-SMD_TYPEC-304YSSW-ACP16"


def is_usb(p):
    return (p["part"],p["code"],p.get("package"))==(USB_MODEL,USB_CODE,USB_FOOTPRINT)


MAP = {CHARGER: {"5V":"IN5V","BAT+":"BAT","GND":"GND"},
       CONVERTER: {"T630_VIN":"BAT","T630_GND":"GND","T630_5V":"5V","T630_PG":"PG"}}


def shift(c, x, y):
    dx,dy=x-c["x"],y-c["y"]
    for p in [c]+c["pins"]+c["attributes"]:
        p["x"]+=dx
        p["y"]+=dy


def flag(net,x,y,ground=False):
    return dict(kind="netflag",type="Ground" if ground else "Power",net=net,x=x,y=y,rotation=0)


def wiring(layout):
    layout.update(wires=[],wireNets=[],labelAt=[],terminals=[],texts=[])
    def add(*paths,net="",at=None):
        layout["wires"].append([[*a,*b] for path in paths for a,b in zip(path,path[1:])])
        layout["wireNets"].append(net)
        layout["labelAt"].append(at)
    return add


def charger(layout):
    c={p["ref"]:p for p in layout["components"]}
    for ref,x,y in [('U1',345,355),('R1',110,475),('C1',155,425),('D2',200,440),('D1',245,440),
                    ('R2',245,390),('R3',200,390),('R4',425,290),('C2',470,375)]:
        shift(c[ref],x,y)
    for r,x in [('D2',212),('D1',257)]:
        c[r]['attributes'][0].update(x=x,y=447)
    c["R1"]["attributes"][0]["y"]=489
    for r,value in [('R1','400mΩ'),('R2','1kΩ'),('R3','1kΩ'),('R4','3kΩ'),('C1','10uF'),('C2','10uF')]:
        c[r]["nameExpression"]=value
    c['C2']['attributes'][-1]['x']=481
    c['C2']['attributes'][0]['x']=481
    w=wiring(layout)
    w([(75,495),(75,475),(90,475)])
    w([(130,475),(155,475),(200,475),(245,475),(275,475),(275,415),(275,385),(285,385)],
      [(155,475),(155,445)],[(200,475),(200,460)],[(245,475),(245,460)],[(275,415),(285,415)])
    w([(155,405),(155,380)])
    w([(200,420),(200,410)])
    w([(245,420),(245,410)])
    w([(200,370),(200,325),(285,325)])
    w([(245,370),(245,355),(285,355)])
    w([(345,275),(345,255)])
    w([(405,325),(425,325),(425,310)])
    w([(425,270),(425,255)])
    w([(405,355),(435,355),(435,380),(405,380)],
      [(435,355),(435,335),(455,335),(470,335),(470,355)])
    w([(405,415),(470,415),(470,445)],[(470,415),(470,395)])
    layout["terminals"]=[flag("5V",75,495),flag("BAT+",470,445)]+[
        flag("GND",x,y,True) for x,y in [(155,380),(345,255),(425,255),(455,335)]]
    layout["texts"]=[dict(x=212,y=432,text="充满"),dict(x=257,y=432,text="充电")]


def converter(layout):
    c={p["ref"]:p for p in layout["components"]}
    for r,x,y in [('U630',810,490),('L630',810,650),('R633',685,505),('R630',925,525),
                  ('R631',980,500),('R632',1050,495),('C637',675,370)]:
        shift(c[r],x,y)
    for j,x in enumerate([550,595,640,930,970,1010,1050]):
        shift(c['C'+str(630+j)],x,505 if j<3 else 630)
    w=wiring(layout)
    w([(740,580),(720,580),(720,650),(790,650)])
    w([(880,580),(900,580),(900,650),(830,650)])
    w([(550,565),(550,545),(595,545),(640,545),(685,545),(740,545)],
      *[[(x,545),(x,525)] for x in (550,595,640,685)])
    w([(550,485),(550,465),(595,465),(640,465),(640,485)],[(595,485),(595,465)])
    w([(685,485),(685,465),(685,440),(740,440)],[(685,465),(740,465)])
    w([(725,500),(740,500)])
    w([(740,410),(675,410),(675,390)])
    w([(675,350),(675,330)])
    # Keep all four output capacitors on the same bus, folded above the divider.
    w([(880,545),(925,545),(1050,545),(1080,545),(1090,545)],[(1050,545),(1050,515)],
      [(1080,545),(1080,670),(1050,670),(1010,670),(970,670),(930,670)],
      *[[(x,670),(x,650)] for x in (930,970,1010,1050)])
    w([(880,500),(925,500),(960,500)],[(925,505),(925,500)])
    w([(1000,500),(1015,500)])
    w([(880,450),(1050,450),(1110,450)],[(1050,475),(1050,450)],net="T630_PG",at=[1055,450])
    w([(880,425),(905,425),(905,400),(880,400)])
    w([(930,610),(930,590),(970,590),(1010,590),(1050,590),(1050,610)],
      [(970,610),(970,590)],[(1010,610),(1010,590)])
    layout["terminals"]=[flag("T630_VIN",550,565),flag("T630_5V",1090,545)]+[
        flag("T630_GND",x,y,True) for x,y in [(595,465),(725,500),(675,330),(1015,500),(905,400),(1010,590)]]


def typec_design(input_net,ground,*,standalone=False):
    """Power-only 16-pin receptacle, derived from the checked P1 wiring and trace 4."""
    pins={"16":[365,610],"15":[365,620],"14":[365,710],"13":[365,720],
          "B8":[265,610],"B7":[265,620],"B6":[265,630],"B5":[265,640],
          "B4A9":[265,650],"B1A12":[265,660],"A8":[265,670],"A7":[265,680],
          "A6":[265,690],"A5":[265,700],"A4B9":[265,710],"A1B12":[265,720]}
    nets={n:None for n in pins}
    nets.update({n:ground for n in ("A1B12","B1A12","13","14","15","16")})
    nets.update(A4B9=input_net,B4A9=input_net,A5="@CC1",B5="@CC2")
    def attr(x,y,visible=True):
        return [dict(key=k,x=x,y=y-23*i,rotation=0,keyVisible=False,valueVisible=not i or visible)
                for i,k in enumerate(("Designator","Name"))]
    parts={"USB1":[USB_MODEL,USB_FOOTPRINT,315,670,0,pins]}
    attrs={"USB1":attr(278,733,False)}
    specs={"USB1":dict(code=USB_CODE,pins=nets,spec=USB_MODEL+" 纯供电")}
    for j,y in [(1,700),(2,640)]:
        ref=f"R{210+j}"
        parts[ref]=["FRC0603F5101TS","R0603",150,y,0,{"1":[130,y],"2":[170,y]}]
        specs[ref]=dict(code="C2907044",pins={"1":ground,"2":f"@CC{j}"},spec="5.1kΩ ±1% 0603")
        attrs[ref]=attr(137,y+9)
    routes=[dict(paths=[[[205,y],[265,y]]],label=n,at=[205,y]) for n,y in
            [(ground,720),(input_net,710),(ground,660),(input_net,650)]]
    routes.extend([dict(paths=[["R211.2","USB1.A5"]]),dict(paths=[["R212.2","USB1.B5"]]),
                   dict(paths=[["R211.1",[90,700],[90,640],[90,605]],["R212.1",[90,640]]]),
                   dict(paths=[[[390,720],[390,710],[390,620],[390,610],[390,600]]]+
                        [[[365,y],[390,y]] for y in (720,710,620,610)])])
    terminals=[["Ground",ground,[90,605]],["Ground",ground,[390,600]]]
    names={"R211":"5.1kΩ","R212":"5.1kΩ"}
    # The coupled charger already supplies the input capacitor. P1's standalone frame includes it.
    if standalone:
        parts["C1"]=["FCC0603X106M250CT","C0603",455,655,90,{"1":[455,635],"2":[455,675]}]
        specs["C1"]=dict(code="C7467055",pins={"1":ground,"2":input_net},spec="10uF 25V X5R 0603")
        attrs["C1"]=attr(468,660)
        attrs["C1"][1]["y"]=648
        names["C1"]="10uF"
        routes.extend([dict(paths=[["C1.2",[455,700]]]),dict(paths=[["C1.1",[455,605]]])])
        terminals.extend([["Power",input_net,[455,700]],["Ground",ground,[455,605]]])
    for part in specs.values():
        part["basis"]=part["spec"]
    return specs,dict(parts=parts,attributes=attrs,routes=routes,terminals=terminals,displayNames=names)


def typec(input_net,ground):
    specs,drawing=typec_design(input_net,ground)
    layout,bom=batch_plan.expand(dict(components=specs),drawing)
    for row in bom:
        row['规格']=specs[row['位号']]['spec']
    layout["noConnect"]=[f"USB1.{n}" for n,v in specs["USB1"]["pins"].items() if v is None]
    layout["nets"]={}
    for ref,part in specs.items():
        for n,net in part["pins"].items():
            if net is not None:
                layout["nets"].setdefault(net,[]).append(f"{ref}.{n}")
    return layout,bom

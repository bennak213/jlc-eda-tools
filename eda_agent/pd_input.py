"""One power-receiver frame, scoped to the two actual catalog devices and CH224 v2.0."""
import hashlib

from . import ai_drafts, power_pair
from library import require
import auto_layout
import design_check
import routing_preflight

DOC="3961c67d7f277764ad3e095e2e83fc497ec1850bfc3d887e96198db312b1bfb8"
# WCH Table 5-1, requested SPR voltages. 5 V uses another configuration.
GEARS={"9":("6.8kΩ","C49330131","AST036K8F"),
       "12":("24kΩ","C153122","RM06FTN2402"),
       "15":("56kΩ","C2841982","ARG03FTD5602"),
       "20":("120kΩ","C5356160","SC0603F1203F2BNRH")}


def detect(store,parts):
    usb=[p for p in parts if power_pair.is_usb(p)]
    chip=[p for p in parts if (p["part"],p["code"])==("CH224A","C42459160")]
    if len(usb)!=1 or len(chip)!=1 or not hasattr(store,"details"):
        return None
    ref=next((r for r in ai_drafts.references(store,chip[0]) if r["sha"]==DOC and r["page"]==9 and
              not r["warning"] and not r["manual"]),None)
    if ref:
        return dict(usb=usb[0]["id"],chip=chip[0]["id"],figure=ref["id"],token=ref["token"],
                    gears={k:v[0] for k,v in GEARS.items()})


def build(store,parts,choice,geometry):
    pd=detect(store,parts)
    require(pd and isinstance(choice,dict) and choice.get("token")==pd["token"],
            "请重新核对 Type-C 座、CH224A 和第 9 页应用图")
    voltage=choice.get("voltage")
    pg=choice.get("pg")
    require(isinstance(voltage,str) and voltage in GEARS and type(pg) is bool,"请选择 PD 请求电压和 PG 接法")
    ref=ai_drafts.selected_reference(store,store.get(pd["chip"]),pd)
    value,resistor,mpn=GEARS[voltage]
    usb={"A1B12":"GND","B1A12":"GND","A4B9":"PD_VBUS","B4A9":"PD_VBUS",
         "A5":"CC1","B5":"CC2","A6":"USB_DP","B6":"USB_DP","A7":"USB_DM","B7":"USB_DM",
         "A8":None,"B8":None,**{str(i):"GND" for i in range(13,17)}}
    chip=dict(zip(map(str,range(1,12)),["PD_VBUS",None,None,"USB_DP","USB_DM","CC2","CC1",
                                      "PD_VBUS","@SET","PG" if pg else None,"GND"]))
    data={
        "U1":("C42459160","CH224A","ESSOP-10_L4.9-W3.9-P1.0-LS6.0-TL-EP",chip,"CH224A"),
        "J1":(power_pair.USB_CODE,power_pair.USB_MODEL,power_pair.USB_FOOTPRINT,usb,"Type-C 16P"),
        "C1":("C20070310","CSA0603X5R105K500JT","C0603",{"1":"PD_VBUS","2":"GND"},"1uF 50V X5R 0603"),
        "R1":(resistor,mpn,"R0603",{"1":"@SET","2":"GND"},value+" ±1% 0603")}
    devices=geometry([r[0] for r in data.values()])
    components={}
    bom=[]
    symbols={}
    for key,(code,model,footprint,pins,spec) in data.items():
        g=devices.get(code)
        require(g and (g["name"],g["code"],g["footprint"])==(model,code,footprint) and set(pins)==set(g["pins"]),
                "PD 组合的器件或引脚已变化 "+model)
        symbols[key]=g
        components[key]=dict(code=code,pins=pins,spec=spec,basis=model+" "+spec)
        bom.append({"位号":key,"立创编号":code,"型号":model,"规格":spec})
    for key,names in {"U1":["VHV","CFG2/SCL","CFG3/SDA","DP","DM","CC2","CC1","VBUS","CFG1","PG","GND"],
                      "J1":["GND","GND","VBUS","VBUS","CC1","CC2","DP1","DP2","DN1","DN2","SBU1","SBU2"]+["GND"]*4}.items():
        require([symbols[key]["pins"][k][3] for k in components[key]["pins"]]==names,"PD 组合引脚定义不符 "+key)
    source="CH224A C42459160 · WCH V2.0 表 4-1、表 5-1 和第 9 页 6.1.1 · "+ref["source"]
    note=(f"请求 {voltage} V，CFG1 通过 {value} 下拉。CC1 和 CC2 分别接协议芯片，不加两只 5.1 kΩ。"
          "D+、D− 分别合并正反插同名脚。VHV 与 VBUS 同网，1 µF 去耦。EP 为库脚 11。CFG2、CFG3、SBU 悬空。"+
          ("PG 为开漏，已引出，需后级上拉。" if pg else "PG 标 NC。")+
          "实际电压取决于电源协商，须核对后级输入范围和保护。")
    plan=dict(project="draft",page="draft",components=components,sources=[source],decisions=[note],unresolved=[])
    design_check.validate(plan)
    drawing=layout(components,symbols,value,pg)
    job,_,_=routing_preflight.compile_routes(plan,drawing,True)
    result=job["layout"]
    for c in result["components"]:
        for pin in c["pins"]:
            pin["name"]=symbols[c["ref"]]["pins"][pin["number"]][3]
    result["noConnect"]=[r+"."+n for r,c in components.items() for n,v in c["pins"].items() if v is None]
    title=f"Type-C  +  CH224A    /    {voltage} V"
    ev=dict(part=pd["chip"],figure=ref["id"],document=ref["sha"],token=ref["token"],
            image=hashlib.sha256(store.image(ref["id"])).hexdigest())
    return (dict(model=title,mpn=title,source=source,evidence=ev),dict(layout=result,bom=bom,notes=note),None)


def layout(parts,symbols,value,pg):
    v=dict(parts={},attributes={},displayNames={"R1":value,"C1":"1uF"},terminals=[],routes=[],texts=[],
           specs={k:v["spec"] for k,v in parts.items()})
    def put(key,x,y,angle,tx,ty):
        sym=symbols[key]
        pins={}
        for n,(u,w,*_) in sym["pins"].items():
            u,w=auto_layout.rotate(u,w,angle)
            pins[n]=[x+u,y+w]
        v["parts"][key]=[sym["name"],sym["footprint"],x,y,angle,pins]
        v["attributes"][key]=[dict(key=k,x=tx,y=ty-12*i,keyVisible=False,valueVisible=True,rotation=0)
                               for i,k in enumerate(("Designator","Name"))]
    def labelled(ref,n,end,tx):
        _,y=v["parts"][ref][5][n]
        v["routes"].append(dict(paths=[[ref+"."+n,[end,y]]],label=parts[ref]["pins"][n],at=[tx,y]))
    def wire(*paths):
        v["routes"].append(dict(paths=list(paths)))
    put("J1",225,300,0,183,395)
    put("U1",515,300,0,465,381)
    put("C1",365,260,270,380,265)
    put("R1",680,260,270,695,265)
    for pin in ("A1B12","B1A12","A4B9","B4A9","A5","B5","A6","B6","A7","B7"):
        labelled("J1",pin,0,10)
    wire([[300,350],[300,340],[300,250],[300,240],[300,210]],
         *[["J1."+n,[300,y]] for n,y in [("13",350),("14",340),("15",250),("16",240)]])
    wire(["U1.1",[365,315],[365,350]],[[365,315],"C1.1"])
    wire(["C1.2",[365,210]])
    for n in ("4","5"):
        labelled("U1",n,385,390)
    wire(["U1.11",[525,390],[610,390],[610,365]])
    wire(["U1.9",[680,305],"R1.1"])
    wire(["R1.2",[680,210]])
    for n in ("6","7","8"):
        labelled("U1",n,665,580)
    if pg:
        labelled("U1","10",665,580)
    v["terminals"]=[["Ground","GND",[x,y]] for x,y in ((300,210),(365,210),(610,365),(680,210))]
    v["terminals"].append(["Power","PD_VBUS",[365,350]])
    return v

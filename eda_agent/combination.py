"""Same-page placement. The client sends part IDs and choices, never drawing instructions."""
import base64
from contextlib import closing
from copy import deepcopy
import json
import math
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
from time import perf_counter
from types import SimpleNamespace

from . import ROOT, personal, power_pair as pair, ai_drafts, ai_service, pd_input, connections
import batch
import batch_plan
import design_check
import eda_tools
import layout_preview
import library
import review_card

require=library.require
WORK=ROOT/"tmp"/"combination"
TARGET_SCRIPT=Path(__file__).with_name("combination_target.js")


def matches(store, parts):
    path=store.root/"modules.sqlite3"
    if not path.exists():
        return {}
    require(not path.is_symlink(),"请使用本机模块库")
    result={}
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        for row,m,sha in library.matching_modules(db,[p["part"] for p in parts]):
            layout=m["layout"]
            anchor=next(c for c in layout["components"] if c["ref"]==layout["anchor"])
            for p in parts:
                if p["code"]!=anchor["lcsc"] or p["part"].casefold() not in (row["mpn"].casefold(),row["model"].casefold()):
                    continue
                result.setdefault(p["id"],[]).append((row,m,sha))
    return result


def selection(store, ids):
    require(isinstance(ids,list) and 1<=len(ids)<=64 and all(type(i) is int for i in ids)
            and len(set(ids))==len(ids),"请勾选 1 至 64 个不同器件")
    parts=[store.get(i) for i in ids]
    for p in parts:
        require(re.fullmatch(r"C[1-9]\d*",p["code"]),p["part"]+" 缺少立创编号")
    return parts


def preset_ports(code):
    """Use the same named nets as the local recipe. Never expose NC or internal nets."""
    if code==pair.USB_CODE:
        return ["IN5V","GND"]
    plan=ai_drafts.local_plan(code,dict(current="400",ntc="external"))
    return connections.ports(dict.fromkeys(n for n in plan["pins"].values() if n))


def options(store, ids):
    parts=selection(store,ids)
    hits=matches(store,parts)
    items=[]
    for p in parts:
        modules=[]
        for row,m,sha in hits.get(p["id"],[]):
            names=connections.ports(m["layout"]["nets"])
            modules.append(dict(version=row["version"],name=row["variant"],sha=sha,
                                ports=names,notes=m["notes"],conditions=(m.get("scenario") or {}).get("conditions","")))
        references=ai_drafts.references(store,p) if hasattr(store,"details") else []
        local=preset_ports(p["code"]) if any(f["preset"] for f in references) else []
        items.append(dict(id=p["id"],part=p["part"],code=p["code"],modules=modules,refs=references,
                          presetPorts=local))
    available={m["sha"] for p in items for m in p["modules"]}
    usb=next((p["id"] for p in parts if pair.is_usb(p)),None)
    compatible=len(parts)==(3 if usb is not None else 2) and set(pair.MAP)<=available
    model_error=""
    try:
        model=(ai_drafts.model_settings(store) or {}).get("label","")
    except ValueError as e:
        model,model_error="",str(e)
    ai=any(p["refs"] for p in items) and all(p["modules"] or p["refs"] for p in items)
    return dict(items=items,powerPair=compatible,usbId=usb if compatible else None,
                ai=ai,model=model,modelError=model_error,cache=ai_service.read(store)["cache"],
                pd=pd_input.detect(store,parts) if ai else None,
                preset={k:list(v) for k,v in pair.MAP.items()} if compatible else {})


def sessions():
    exe=shutil.which("lceda-pro")
    require(exe,"请启动嘉立创专业版客户端")
    return [dict(id=s["sessionId"],name=s.get("title") or s["sessionId"])
            for s in eda_tools.query(exe,"session","list") if s.get("status")=="alive"]


def target(session):
    exe,build=personal.client(session)
    dest=personal.invoke(exe,session,TARGET_SCRIPT.read_text("utf8"))
    dest.update(session=session,build=build)
    require(dest["width"]>0 and dest["height"]>0 and dest["titlePosition"] in ("3","none"),
            "当前只支持右下角标题栏或无标题栏的图纸")
    return dest


def args_for(dest,mode):
    return SimpleNamespace(cli="lceda-pro",mode=mode,share=[],session=dest["session"],
                           project=dest["project"],page=dest["page"],new_page=None)


def library_geometry(dest,codes):
    data=dict(plan=dict(components={k:dict(code=k) for k in codes}),hints={})
    return batch.invoke(data,args_for(dest,"auto"))


def brief(store,q):
    p=selection(store,[q["id"]])[0]
    personal.client(q["session"])
    dest=dict(session=q["session"],project="",page="")
    return ai_drafts.brief(store,p,q.get("draft"),lambda codes:library_geometry(dest,codes))


def generate_drafts(store,parts,dest,config,geometry,stats):
    return ai_drafts.generate(store,parts,config.get("drafts"),config.get("consent"),geometry,
        refresh=config.get("refresh") is True,cache_only=config.get("cacheOnly") is True,stats=stats,
        lookup=lambda terms:ai_drafts.ai_materials.search(dest["session"],terms))


def draft_ports(store,q):
    """Resolve only missing endpoints. No target page, page packing or write ticket."""
    parts=selection(store,q["ids"])
    drafts=q.get("drafts")
    require(len(parts)<=2 and isinstance(drafts,dict) and set(drafts)=={str(p["id"]) for p in parts},
            "请只选择当前起点和终点中缺少端口的模块")
    personal.client(q["session"])
    dest=dict(session=q["session"],project="",page="")
    stats=dict(hits=0,calls=0)
    modules=generate_drafts(store,parts,dest,q,lambda codes:library_geometry(dest,codes),stats)
    names={str(pid):connections.ports(module["layout"]["nets"]) for pid,(_,module,_) in modules.items()}
    return dict(ports=names,generation=stats)


def available(dest):
    # Keep the border and the full title-block strip clear.
    return (35, dest["height"]-35, dest["width"]-70,
            dest["height"]-(240 if dest["titlePosition"]=="3" else 70))


def pack(dest,sizes):
    """Fit rows to their contents, preserving the order of the selection."""
    x,y,width,height=available(dest)
    choices=[]
    for cols in range(1,len(sizes)+1):
        rows=[sizes[k:k+cols] for k in range(0,len(sizes),cols)]
        heights=[math.ceil(max(h for _,h in row)) for row in rows]
        spare=height-sum(heights)-10*(len(rows)-1)
        if spare<0:
            continue
        top=y
        boxes=[]
        for row,h in zip(rows,heights):
            h+=spare//len(rows)
            widths=[math.ceil(w) for w,_ in row]
            extra=width-sum(widths)-10*(len(row)-1)
            if extra<0:
                break
            left=x
            for w in widths:
                w+=extra//len(row)
                boxes.append([left,top,w,h])
                left+=w+10
            top-=h+10
        else:
            choices.append((sum(abs(w/h-1.65) for _,_,w,h in boxes),boxes))
    require(choices,"图页放不下所有分框。请在嘉立创打开更大的空白图页，或减少勾选数量。")
    return min(choices,key=lambda item:item[0])[1]


def draft_boxes(dest,sizes):
    # Keep a single small module readable and leave the rest of the sheet free.
    if len(sizes)==1:
        x,y,w,h=available(dest)
        a,b=map(math.ceil,sizes[0])
        if a<=w and b<=h:
            return [[x,y,min(w,a+50),min(h,b+30)]]
    # A tall MCU and two shorter power modules fit in two unequal columns.
    if len(sizes)==3:
        x,y,w,h=available(dest)
        i=max(range(3),key=lambda k:sizes[k][1])
        a,b=[k for k in range(3) if k!=i]
        left=math.ceil(max(sizes[a][0],sizes[b][0]))
        right=math.ceil(sizes[i][0])
        ha,hb=math.ceil(sizes[a][1]),math.ceil(sizes[b][1])
        if left+right+10<=w and max(ha+hb+10,sizes[i][1])<=h:
            left+=(w-10-left-right)//2
            ha+=(h-10-ha-hb)//2
            boxes=[None]*3
            boxes[a]=[x,y,left,ha]
            boxes[b]=[x,y-ha-10,left,h-ha-10]
            boxes[i]=[x+left+10,y,w-left-10,h]
            return boxes
    return pack(dest,sizes)


def caption(layout,box,title):
    x,y,w,h=box
    require(len(title)*7+30<w,"分框过窄，无法显示标题")
    layout["frames"].append(box)
    layout["texts"].append(dict(x=x+14,y=y-22,text=title,heading=True))


def center(box,bounds):
    left,bottom,right,top=bounds
    x,y,w,h=box
    return round((x+(w-left-right)/2)/5)*5,round((y-(h+22+top+bottom)/2)/5)*5


def extent(l,prefix):
    pts=[(p["x"],p["y"]) for c in l["components"] for p in [c]+c["pins"]+c["attributes"]
         if p.get("valueVisible",True)]
    pts.extend((p["x"],p["y"]) for p in l["texts"]+l["terminals"])
    pts.extend((s[i],s[i+1]) for group in l["wires"] for s in group for i in (0,2))
    display=deepcopy(l)
    display.setdefault("labelAt",[None]*len(l["wires"]))
    display["wireNets"]=[prefix+n if n else "" for n in l.get("wireNets",[""]*len(l["wires"]))]
    for t in display["terminals"]:
        t["net"]=prefix+t["net"]
    for label in layout_preview.labels({"layout":display}):
        a,b,c,d=label.box()
        pts.extend([(a,b),(c,d)])
    xs,ys=zip(*pts)
    return min(xs)-20,min(ys)-15,max(xs)+20,max(ys)+15


def empty_layout():
    return dict(components=[],wires=[],wireNets=[],labelAt=[],terminals=[],texts=[],frames=[],nets={},noConnect=[],drc=[])


def loose_job(parts,dest,used,geometries=None):
    specs,entries={},{}
    used={r.upper() for r in used}
    for p in parts:
        prefix={"电阻":"R","电感":"L","电容":"C"}.get(p["category"],"U")
        for regex,letter in [(r"^(?:SS\d|1N\d|BAT54|B581|SM[BFA]J|ESD|BZT)","D"),
                             (r"^(?:AO34|2N70|IRF|BSS|SI23|CJ34)","Q"),(r"^TYPEC","USB")]:
            if re.match(regex,p["part"]):
                prefix=letter
                break
        i=1
        while prefix+str(i) in used:
            i+=1
        ref=prefix+str(i)
        used.add(ref)
        entries[ref]=dict(code=p["code"],model=p["part"],basis="仅摆放 "+p["part"])
        specs[ref]=p["part"]
    if geometries is None:
        geometries=batch.invoke(dict(plan=dict(components=entries),hints={}),args_for(dest,"auto"))
    dims=[]
    for ref,p in entries.items():
        g=geometries[ref]
        require(g["name"].upper() in (p["model"].upper(),p["model"].upper()+"_"+p["code"]) and g["code"]==p["code"] and g["pins"],
                "库器件与所选型号不一致 "+p["model"])
        a,b,c,d=g["body"]
        pts=list(g["pins"].values())
        dims.append((min(a,*[t[0] for t in pts])-25,min(b,*[t[1] for t in pts])-20,
                     max(c,*[t[0] for t in pts],a+7*len(p["model"]))+25,max(d,*[t[1] for t in pts])+42))
    boxes=pack(dest,[(max(7*len(p["model"])+70,c-a),d-b+30) for p,(a,b,c,d) in zip(entries.values(),dims)])
    layout=empty_layout()
    for j,((ref,p),box,bounds) in enumerate(zip(entries.items(),boxes,dims),1):
        g=geometries[ref]
        x,y=center(box,bounds)
        p["pins"]={k:"" for k in g["pins"]}
        pins=[dict(number=num,x=x+u,y=y+v,name=name) for num,(u,v,side,name) in g["pins"].items()]
        attrs=[dict(key=k,x=x+g["body"][0],y=y+bounds[3]-10-12*i,rotation=0,keyVisible=False,valueVisible=True)
               for i,k in enumerate(["Designator","Name"])]
        layout["components"].append(dict(ref=ref,lcsc=p["code"],name=g["name"],footprint=g["footprint"],
            pins=pins,attributes=attrs,x=x,y=y,rotation=0,nameExpression=g["name"]))
        if g["name"]!=p["model"]:
            layout["components"][-1]["mpn"]=p["model"]
        caption(layout,box,f"{j:02d}  "+g["name"])
    plan=dict(project=dest["projectName"],page=dest["pageName"],sources=["嘉立创实时符号几何和立创编号"],
              components=entries,decisions=["只放所选器件，所有引脚留空，无外围、导线或 NC 标记。"],
              unresolved=[],placementOnly=True)
    design_check.validate(plan)
    return dict(plan=plan,layout=layout,specs=specs,destination=dest)


def module_job(store,parts,dest,used,config,*,geometry=None,stats=None):
    choices=config.get("versions",[])
    require(isinstance(choices,list) and len(choices)==len(parts),"请选择每个器件的模块版本")
    prefix=config.get("prefix","M")
    require(isinstance(prefix,str) and re.fullmatch("[A-Za-z][A-Za-z0-9]{0,4}",prefix),"网络前缀须为 1–5 位字母或数字，以字母开头")
    coupled=config["mode"]=="power"
    links=config.get("links",[])
    require(not (coupled and links),"组合供电已定义内部连线，请先切换为独立模块")
    usb=config.get("typec",False)
    require(type(usb) is bool and (not usb or coupled),"Type-C 仅适用于充电组合")
    # A selected connector occupies the existing Type-C input frame exactly once.
    if config["mode"]=="power" and len(parts)==3:
        connectors=[i for i,p in enumerate(parts) if pair.is_usb(p)]
        require(len(connectors)==1 and usb and choices[connectors[0]]=="",
                "请核对已选的 16 脚 Type-C 座及输入框")
        parts=[p for i,p in enumerate(parts) if i!=connectors[0]]
        choices=[v for i,v in enumerate(choices) if i!=connectors[0]]
    drafts={}
    read_geometry=geometry or (lambda codes:library_geometry(dest,codes))
    if config["mode"]=="pd":
        detect=pd_input.detect(store,parts)
        require(detect,"未找到匹配的 Type-C 与 CH224A 组合")
        drafts[detect["chip"]]=pd_input.build(store,parts,config.get("pd"),read_geometry)
        rest=[(p,sha) for p,sha in zip(parts,choices) if p["id"]!=detect["usb"]]
        parts=[p for p,_ in rest]
        choices=["" if p["id"]==detect["chip"] else sha for p,sha in rest]
    hit=matches(store,parts)
    if config["mode"] in ("ai","pd"):
        pending=[p for p,sha in zip(parts,choices) if sha=="" and p["id"] not in drafts]
        require(pending or drafts,"请至少为一个器件选择 AI 生成模块")
        for p,sha in zip(parts,choices):
            require(p["id"] in drafts or (p in pending and not sha) or any(d==sha for _,_,d in hit.get(p["id"],[])),
                    "所选模块已变化，请重新选择")
        if pending:
            drafts.update(generate_drafts(store,pending,dest,config,read_geometry,stats))
    chosen=[]
    for p,sha in zip(parts,choices):
        if p["id"] in drafts:
            chosen.append(drafts[p["id"]])
            continue
        rows=[r for r in hit.get(p["id"],[]) if r[2]==sha]
        require(len(rows)==1,p["part"]+" 没有匹配的已验收版本，请核对立创编号或选择仅放器件")
        row,m,digest=rows[0]
        library.validate(m)
        chosen.append((row,deepcopy(m),digest))
    aliases,connection_notes,ports=connections.bindings(links,parts,chosen,prefix,
        pd_chip=detect["chip"] if config["mode"]=="pd" else None)
    compact=not links and len(choices)==2 and set(choices)==set(pair.MAP)
    require(not coupled or compact,"此电源组合需要指定版本的 TP4056 和 TPS63070RNMR")
    if compact:
        require(dest["width"]>=1170 and dest["height"]>=825,"该排版需要 A4 横向或更大的空白图页")
        chosen.sort(key=lambda r:r[2]!=pair.CHARGER)
        boxes=[[35,545 if usb else 725,470,340 if usb else 460],[515,780 if usb else 725,620,575 if usb else 460]]
    else:
        bounds=[extent(m["layout"],f"{prefix}{i}_") for i,(_,m,_) in enumerate(chosen,1)]
        sizes=[(max(c-a,len(r["model"])*7+95),d-b+30) for (a,b,c,d),(r,_,_) in zip(bounds,chosen)]
        boxes=(draft_boxes if drafts else pack)(dest,sizes)
    layout=empty_layout()
    bom,sources,decisions=[],[],[]
    taken=set(used)
    def merge(m,offset,names):
        l=m["layout"]
        mapping=library.place_layout(m,*offset,taken)
        taken.update(mapping.values())
        idx=len(layout["frames"])+1
        renamed={}
        for j,(n,pins) in enumerate(l["nets"].items(),1):
            if n in names:
                key=names[n]
            else:
                require(n.startswith("@") or design_check.AUTO_NET.fullmatch(n),"未处理网络 "+n)
                key=f"${idx}N{j}"
            renamed[n]=key
            layout["nets"].setdefault(key,[]).extend(pins)
        for t in l["terminals"]:
            t["net"]=renamed[t["net"]]
        l["wireNets"]=[renamed[n] if n else "" for n in l.get("wireNets",[""]*len(l["wires"]))]
        l.setdefault("labelAt",[None]*len(l["wires"]))
        for k in ("components","wires","wireNets","labelAt","terminals","texts","noConnect"):
            layout[k].extend(l.get(k,[]))
        layout.setdefault("anchor",l["anchor"])
        bom.extend(m["bom"])
        return mapping
    if usb:
        l,b=pair.typec(prefix+"_IN5V",prefix+"_GND")
        merge(dict(layout=l,bom=b),(0,0),{prefix+"_"+k:prefix+"_"+k for k in ("IN5V","GND")})
        caption(layout,[35,780,470,225],"01   Type-C   /   5 V INPUT")
        sources.append("拓印库 #4 TYPEC-304YSSW-ACP16，C2840392，P1 已核对接法。TI SLVAFM6 第3页 https://www.ti.com/lit/an/slvafm6/slvafm6.pdf#page=3")
        decisions.append("Type-C 仅作 5 V 输入。CC1、CC2 各自 5.1 kΩ 下拉，外壳接地，D± 和 SBU 均 NC。使用充电模块的输入电容，不重复并联。")
    for j,((row,m,sha),box) in enumerate(zip(chosen,boxes)):
        l=m["layout"]
        sources.append(row["source"] if sha is None else f"{row['model']} / {row['variant']} v{row['version']}   {sha}")
        if compact:
            (pair.charger if sha==pair.CHARGER else pair.converter)(l)
            offset=(0,0 if usb or j else 125)
        else:
            offset=center(box,bounds[j])
        names={}
        for n in l["nets"]:
            if not n.startswith("@") and not design_check.AUTO_NET.fullmatch(n):
                names[n]=(prefix+"_"+pair.MAP[sha][n] if coupled else
                          f"{prefix}{j+1}_"+(pair.MAP[sha][n] if compact else n))
                if links:
                    names[n]=aliases.get((parts[j]["id"],n),names[n])
        refmap=merge(m,offset,names)
        title=(["TP4056   /   400 mA   /   1S","TPS63070RNMR   /   5 V"][j] if compact else row["mpn"])
        caption(layout,box,f"{len(layout['frames'])+1:02d}   "+title)
        conditions=(row.get("scenario") or {}).get("conditions") or m["notes"]
        if compact:
            conditions=("输入 5 V，单节 4.2 V，"+refmap["R4"]+" = 3 kΩ，约 400 mA。红灯充电，绿灯充满。TEMP 接地。"
                        if sha==pair.CHARGER else "输入范围按 3–5.5 V 设计，目标 5 V / 1 A。常开，允许轻载节能，PG 上拉引出。")
        decisions.extend([row["mpn"]+"   "+conditions,
                          "端口映射   "+"，".join(k+" → "+v for k,v in names.items()),
                          "位号映射   "+"，".join(k+" → "+v for k,v in refmap.items())])
    if drafts:
        decisions.append("生成内容为未验收草稿，库存未核实。请核对各框供电、保护、极性和选料，未进行实物验证。")
    if compact:
        batch_plan.style_flags(layout)
        decisions.append("紧凑分框，保留验收版选料、引脚及 NC，调整电源标记、滤波电容排布和走线。")
    if coupled:
        decisions.extend(["单节 4.2 V 锂电，电池和地共用。充电输入与稳压输出分网。电池工作区间按 3.0–4.2 V，5 V / 1 A 为设计目标。",
            "TEMP 接地，不测温。EN 和 PS/SYNC 上拉，PG 引出，VSEL 接地，FB2 标 NC。无独立电源路径，带载会影响充电终止判断，使用有保护的电池。"])
    elif links:
        decisions.extend(["跨框连接已按联动图合并网名，请核对电压、驱动方向和回流路径。",*connection_notes])
    else:
        decisions.append("每个模块单独命名电源、地和信号，模块之间不互连。")
    combined=dict(layout=layout,bom=bom,model="组合图",variant="分框",version=1,refMap={},notes="同页放置")
    job=batch_plan.prepare(combined,project=dest["projectName"],page=dest["pageName"])
    job["ports"]={str(k):v for k,v in ports.items()}
    if drafts:
        job["aiEvidence"]=[r["evidence"] for r,_,sha in chosen if sha is None]
    job["plan"].update(sources=sources,decisions=decisions,unresolved=[])
    design_check.validate(job["plan"])
    job["destination"]=dest
    return job


def check_page(job):
    x,y,width,height=available(job["destination"])
    frames=job["layout"]["frames"]
    for i,(l,t,w,h) in enumerate(frames):
        require(w>0 and h>0 and l>=x and l+w<=x+width and t<=y and t-h>=y-height,"分框超出图纸可用区域")
        for r,s,u,v in frames[:i]:
            require(l+w<=r or l>=r+u or t<=s-v or t-h>=s,"分框相互覆盖")
    def inside(points,description):
        require(any(all(l<a<l+w and t-h<b<t for a,b in points) for l,t,w,h in frames),
                description+" 超出分框，请扩大图纸或缩短网名前缀")
    for c in job["layout"]["components"]:
        inside([(p["x"],p["y"]) for p in [c]+c["pins"]],c["ref"])
    for group in job["layout"]["wires"]:
        inside([(s[i],s[i+1]) for s in group for i in (0,2)],"导线")
    for label in layout_preview.labels(job):
        a,b,c,d=label.box()
        inside([(a,b),(c,d)],label.text)


def preview(store,q):
    start=perf_counter()
    parts=selection(store,q["ids"])
    mode=q["mode"]
    require(mode in ("symbols","modules","power","ai","pd"),"请选择放置方式")
    require(mode!="symbols" or not q.get("links"),"仅放器件模式不支持接线")
    stats=dict(hits=0,calls=0)
    if q.get("sketch") is True:
        require(mode!="symbols","仅放器件需核对目标图页")
        personal.client(q["session"])
        dest=dict(session=q["session"],project="",page="",projectName="本地预览",
                  pageName="草稿",width=1170,height=825,titlePosition="3")
        job=module_job(store,parts,dest,[],q,stats=stats)
        check_page(job)
        return preview_result(job,mode,start,dict(sketch=True,version="",probe={},generation=stats))
    dest=target(q["session"])
    args=args_for(dest,"inspect")
    info=batch.inspect_target(args,dest["projectName"],dest["pageName"])
    if mode=="symbols":
        job=loose_job(parts,dest,info["used"])
    else:
        job=module_job(store,parts,dest,info["used"],q,stats=stats)
    check_page(job)
    plan=job["plan"]
    report=batch.target_report(plan,[],info)
    issues=batch.target_issues(report)
    require(not issues,"、".join(issues))
    # Resolve all source devices, including personal symbol bindings, before review.
    args.mode="probe"
    probe=batch.invoke(job,args)
    require(probe.get("ready") is True,"实时检查未通过")
    ticket=secrets.token_hex(16)
    folder=WORK/ticket
    folder.mkdir(parents=True,exist_ok=False)
    review=review_card.save(folder,job,args,report)
    require(review["action"],"目标或方案尚未确定")
    record=dict(job=job,selection=[personal.identity(p) for p in parts],version=review["version"])
    batch.write_json(folder/"review.json",record)
    return preview_result(job,mode,start,dict(ticket=ticket,version=review["version"],
                          action=review["action"],probe=probe["timings"],generation=stats),folder)


def preview_result(job,mode,start,details,folder=None):
    plan=job["plan"]
    svg,warnings=layout_preview.review(job,details["version"])
    result=dict(**details,dest=job["destination"],parts=len(plan["components"]),frames=len(job["layout"]["frames"]),
        mode=mode,decisions=plan["decisions"],sources=plan["sources"],warnings=warnings,ports=job.get("ports",{}),
        bom=[[ref,p["code"],job["specs"].get(ref,""),"不装" if p.get("dnp") else "装配"]
             for ref,p in plan["components"].items()],
        nets={n:ps for n,ps in job["layout"]["nets"].items() if not n.startswith("@")},
        nc=job["layout"].get("noConnect",[]),elapsed=round(perf_counter()-start,2))
    if folder:
        batch.write_json(folder/"summary.json",result)
    result["image"]="data:image/svg+xml;base64,"+base64.b64encode(svg.encode()).decode()
    return result


def draw(store,ticket,reply):
    start=perf_counter()
    require(isinstance(ticket,str) and re.fullmatch("[0-9a-f]{32}",ticket),"请选择有效预览")
    folder=WORK/ticket
    require(folder.resolve().is_relative_to(WORK.resolve()) and not folder.is_symlink(),"核对目录无效")
    record=design_check.load(folder/"review.json")
    job=record["job"]
    dest=job["destination"]
    args=args_for(dest,"inventory")
    args.reply=reply
    require(review_card.verify(job,args)==record["version"],"方案发生变化，请重新预览")
    ai_drafts.verify_sources(store,job.get("aiEvidence",[]))
    require([personal.identity(store.get(p["id"])) for p in record["selection"]]==record["selection"],
            "所选器件已更改，请重新预览")
    require(not (folder/"started.json").exists(),"本版已发起放置，请先检查图页，禁止重复放置")
    require(target(dest["session"])==dest,"活动窗口、工程或图页已切换，请重新核对")
    check_page(job)
    info=batch.invoke(job,args)
    require(not set(r.upper() for r in info["used"]).intersection(r.upper() for r in job["plan"]["components"]),
            "目标位号已变化，请重新预览")
    job["baseline"]=info["baseline"]
    # Exclusive claim before the only write. Even a timeout cannot trigger an automatic replay.
    try:
        with (folder/"started.json").open("x",encoding="utf8") as out:
            json.dump(dict(version=record["version"],page=dest["page"],baseline=info["baseline"]),out)
    except FileExistsError:
        raise ValueError("已发起放置，请先检查图页")
    args.mode="draw"
    try:
        data=batch.invoke(job,args)
        require(data.get("saved") is True,"未收到保存回执")
        out=ROOT/"outputs"/"元件助手"/("组合-"+record["version"]+"-"+ticket[:8])
        out.mkdir(parents=True,exist_ok=False)
        batch.export(job,data,out/"组合图")
        for name in ("方案核对.md","review.svg","summary.json"):
            shutil.copyfile(folder/name,out/name)
        batch.write_json(out/"组合图-plan.json",job["plan"])
        result=dict(saved=True,page=dest["page"],folder=str(out),version=record["version"],
                    parts=len(data["netlist"]["components"]),warnings=len(data["drc"]["local"]),
                    timings=data["timings"],elapsed=round(perf_counter()-start,2))
        batch.write_json(out/"result.json",result)
        batch.write_json(folder/"result.json",result)
        result["image"]="data:image/png;base64,"+data["detail"]
        return result
    except Exception as e:
        raise ValueError("操作可能已部分完成，请先回读图页，不要重复放置。记录 "+ticket+"。"+str(e)) from e

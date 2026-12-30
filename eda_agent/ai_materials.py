"""Translate bounded, structured AI material requirements into catalog reads."""
import json
import re

import batch
import candidate_filter as filters
import common_parts
import eda_tools
from library import require


def search(session,terms):
    # Only the fixed catalog reader runs in the editor. The model cannot supply code.
    return eda_tools.query("lceda-pro","invoke","--session",session,"--code-file",
        (batch.HERE/"candidate_search.js").as_posix(),"--args",json.dumps(dict(terms=terms)),
        "--timeout","120000",timeout=135)


def passive(spec):
    require(isinstance(spec,dict) and "value" in spec and set(spec)<={
        "value","minVoltage","minPower","minCurrent","minSaturation","maxTolerance","package","dielectric"}
        and all(isinstance(v,str) and 0<len(v)<=20 for v in spec.values()),"外围参数格式错误")
    for k in ("value","minVoltage","minPower","minCurrent","minSaturation"):
        if k in spec:
            number,unit=filters.quantity(spec[k])
            require(0<=number<=1e12 and (number>0 or (k=="value" and unit=="Ω")),"外围参数超出范围")
    val=filters.clean(spec["value"])
    kind={"F":"C","H":"L","Ω":"R"}.get(filters.quantity(val)[1])
    require(kind,"只能按参数检索电阻、电容和电感")
    if kind=="C":
        require("minVoltage" in spec,"请明确 "+val+" 陶瓷电容的最低耐压")
    if kind=="L":
        require("minCurrent" in spec and "minSaturation" in spec,"请明确 "+val+" 电感的额定和饱和电流要求")
    if "package" in spec:
        require(re.fullmatch(r"[RCL]?\d{4,5}",spec["package"]),"请使用标准贴片封装")
    if "dielectric" in spec:
        require(spec["dielectric"] in ("C0G","NP0","X5R","X7R","X7S","X6S","X8R"),"介质需核对")
    req=dict(spec,limit=30)
    if "package" in spec:
        size=spec["package"].lstrip(kind)
        require(size.isdigit(),"封装和器件类型不符")
        req["package"]=kind+size
        sizes=[size]
    else:
        sizes=["0603","0805","1206"] if kind=="C" else ["0603"] if kind=="R" else []
    term=val+(" "+spec["minVoltage"] if "minVoltage" in spec else "")
    req["terms"]=[term+" "+size for size in sizes]+[val]
    return kind,req


def resolve(raw,stock,lookup):
    """Resolve by validated values or exact manufacturer model, never by an invented code."""
    require(isinstance(raw,dict) and set(raw)=={"pins","extras","notes","unresolved"},"模型需返回完整的逐脚设计数据")
    if raw["unresolved"]:
        return raw,stock  # validate_result explains missing conditions without any search.
    require(isinstance(raw["extras"],list) and 1<=len(raw["extras"])<=36,"需要 1 至 36 个外围器件")
    requirements={}
    order=[]
    for i,e in enumerate(raw["extras"]):
        if isinstance(e,list) and len(e)==3 and isinstance(e[0],str):
            require(e[0] in stock,"未知立创编号 "+e[0][:30]+"，请按参数或完整型号选料")
            continue
        if isinstance(e,list) and len(e)==3:
            kind,req=passive(e[0])
        else:
            require(isinstance(e,dict) and set(e)=={"model","kind","pins"} and isinstance(e["pins"],dict)
                    and 1<=len(e["pins"])<=128 and isinstance(e["kind"],str) and
                    e["kind"] in ("U","Q","D","J","Y","SW","F","R","C","L") and
                    isinstance(e["model"],str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._()+/-]{1,49}",e["model"])
                    and re.search(r"[0-9]",e["model"]),"其他外围需给出完整型号、类型和逐脚接线")
            kind=e["kind"]
            req=dict(model=e["model"],terms=[e["model"]])
        key=str(i)
        requirements[key]=req
        order.append((key,kind))
    if not requirements:
        return raw,stock
    require(lookup,"当前没有连接嘉立创选料服务")
    prefs=filters.preferences(requirements,common_parts.load(),[])
    terms=list(dict.fromkeys(t for k,req in requirements.items() for t in filters.terms(req,prefs[k])))
    require(len(terms)<=96,"检索项过多，请分模块生成")
    results=filters.select(requirements,[lookup(terms)],prefs)
    stock=dict(stock)
    extras=list(raw["extras"])
    for key,kind in order:
        req=requirements[key]
        rows=[r for r in results["details"][key]["shortlist"] if r["n"] and r["p"] and
              re.fullmatch(r"C[1-9]\d*",r["code"])]
        if "value" in req:
            # The live catalog gives MLCCs a C0603-style footprint and a temperature code.
            if kind=="C":
                rows=[r for r in rows if re.fullmatch(r"C\d{4,5}",r["p"]) and
                      filters.field(filters.clean(r["desc"]),"温度系数|介质|材质").upper()
                      in ("C0G","NP0","X5R","X7R","X7S","X6S","X8R")]
            elif kind=="R":
                rows=[r for r in rows if re.fullmatch(r"R\d{4,5}",r["p"])]
            else:
                rows=[r for r in rows if r["p"].startswith("IND-SMD") or re.fullmatch(r"L\d{4,5}",r["p"])]
        name=req.get("model") or req["value"]
        require(rows,"未找到规格齐全的 "+name+"，请核对参数、封装或指定完整型号")
        if "model" in req:
            require(len(rows)==1,name+" 对应多个料号，请核对完整型号")
        row=rows[0]
        code=row["code"]
        entry=extras[int(key)]
        # Keep the exact selected catalog row for the geometry consistency check.
        found=(kind,name,(row["n"]+" "+row["p"]+" "+(row["desc"] or ""))[:340],row["n"],row["p"])
        require(code not in stock or stock[code][0]==kind,"候选器件类型不一致 "+code)
        stock[code]=found
        extras[int(key)]=([code,*entry[1:]] if isinstance(entry,list) else
                          dict(code=code,pins=entry["pins"]))
    return dict(raw,extras=extras),stock

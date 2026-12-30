"""Bind explicitly selected inter-frame ports before placement. No net is shared implicitly."""
import re
import design_check
from library import require


def ports(nets):
    return [n for n in nets if not n.startswith("@") and not design_check.AUTO_NET.fullmatch(n)]


def is_ground(name):
    return name.upper().split("_")[-1] in ("GND","AGND","DGND","PGND","VSS")


def bindings(links,parts,chosen,prefix,*,pd_chip=None):
    require(isinstance(links,list) and len(links)<=64,"每次最多连接 64 组端口")
    names={p["id"]:ports(module["layout"]["nets"]) for p,(_,module,_) in zip(parts,chosen)}
    if pd_chip is not None:
        names[pd_chip]=[n for n in names[pd_chip] if n in ("GND","PD_VBUS","PG")]
    chip={p["id"]:p for p in parts}
    index={p["id"]:i for i,p in enumerate(parts,1)}
    targets={}
    groups={}
    notes=[]
    def join_ground(a,b):
        def unique(pid):
            g=[n for n in names[pid] if is_ground(n)]
            require(len(g)==1,chip[pid]["part"]+" 无唯一地端口，请单独选择地线")
            return pid,g[0]
        union(unique(a),unique(b))
    def union(a,b):
        members=groups.get(a,{a})|groups.get(b,{b})
        require(len({i for i,_ in members})==len(members),"不能短接同一框内的两个地网")
        for endpoint in members:
            groups[endpoint]=members
    for link in links:
        require(isinstance(link,dict),"请重新选择联动端口")
        a,b=link.get("from"),link.get("to")
        x,y=link.get("out"),link.get("in")
        share=link.get("ground",False)
        require(type(a) is int and type(b) is int and a!=b and a in names and b in names and
                x in names[a] and y in names[b] and type(share) is bool,"连接端口已变化，请移除旧连线并重新选择")
        require(is_ground(x)==is_ground(y),"地网只能连接地网")
        if is_ground(x):
            union((a,x),(b,y))
        else:
            require((b,y) not in targets and (b,y) not in targets.values() and (a,x) not in targets,
                    "端口已有驱动或形成回路，请直接从源端口分支")
            require(b!=pd_chip,"快充组合的非地端口仅供输出")
            if x=="PD_VBUS" and a==pd_chip:
                require(chip[b]["code"] not in {"C16581","C109322","C347222","C701342","C19191089"},
                        "此下游模块不适用当前快充档位，请先加匹配的降压模块")
            require(not (x in ("IN5V","5V","PD_VBUS") and y in ("3V3","3V3_IN","VCC_3V3")),
                    "电压不匹配，不能直接接入 3.3 V 网络")
            require(not (y=="IN5V" and chip[b]["code"]=="C2840392") and
                    not (y=="3V3" and chip[b]["code"]=="C347222"),
                    "目标端口为电源输出，请核对连接方向")
            require(not (re.search(r"(?:^|_)(?:VOUT|3V3|5V|PD_VBUS)$",x) and
                         re.search(r"(?:^|_)(?:VOUT|PD_VBUS)$",y)),"请勿直接并联电源输出")
            targets[b,y]=(a,x)
            if share:
                join_ground(a,b)
        notes.append(f"{chip[a]['part']} · {x} → {chip[b]['part']} · {y}"+("，共地" if share else ""))
    for k,members in groups.items():
        targets[k]=min(members,key=lambda item:index[item[0]])
    return {k:f"{prefix}{index[p]}_{name}" for k,(p,name) in targets.items()},notes,names

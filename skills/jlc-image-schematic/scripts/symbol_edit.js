// Pin geometry and PART.BBOX are Y up. esym PIN/ATTR and RECT are Y down.
function reflow(snapshot, profile) {
    const {device:d,geometry:g,source}=snapshot;
    const check=(ok,what)=>{if (!ok) throw Error("符号重排停止 "+what);};
    check(d.supplierId===profile.code && d.manufacturerId===profile.name &&
          d.footprint.name===profile.footprint && g.uuid===d.symbol.uuid,"料号、型号、封装或符号不符");
    const rows=source.trim().split(/\r?\n/).map(line=>{
        const i=line.indexOf("||");
        check(i>0,"源码格式");
        return [JSON.parse(line.slice(0,i)),JSON.parse(line.slice(i+2).replace(/\|$/,""))];
    });
    const all=type=>rows.filter(([h])=>h.type===type);
    const one=type=>{
        const hits=all(type);
        check(hits.length===1,type+" 数量不符");
        return hits[0][1];
    };
    const doc=one("DOCHEAD");
    check(doc.docType==="SYMBOL" && doc.uuid===d.symbol.uuid,"错误的符号文档");
    check(rows.every(([h])=>["DOCHEAD","CANVAS","PART","ATTR","RECT","PIN","ELE_PLACEHOLDER","ELLIPSE"].includes(h.type)),
          "含特殊图形，需人工编辑副本");
    const rect=one("RECT"), part=one("PART");
    const grid=n=>Number.isSafeInteger(n) && n%5===0;
    const [l,b,r,t]=profile.body;
    check([l,b,r,t].every(grid) && l<r && b<t && !rect.rotation && !rect.locked,"矩形或网格");
    const ids=new Map(g.pins.map(p=>[p.pinId,p]));
    const count=Object.keys(profile.pins).length;
    check(count>0 && all("PIN").length===count && ids.size===count && g.pins.length===count,"引脚数量");
    const base={code:d.supplierId,name:d.manufacturerId,footprint:d.footprint.name};
    const xs=[rect.dotX1,rect.dotX2],ys=[-rect.dotY1,-rect.dotY2];
    const before={...base,body:[Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)],pins:{}};
    const after={...base,body:profile.body,pins:{}};
    const types={},slots=[];
    for (const [header,pin] of all("PIN")) {
        const p=ids.get(header.id);
        check(p && pin.x===p.x && pin.y===-p.y && pin.display && !pin.locked &&
              pin.pinShape==="NONE" && pin.length===p.length && grid(pin.length) && pin.length>=10,
              "特殊、隐藏或不一致引脚 "+header.id);
        const num=String(p.pinNumber);
        check(Object.hasOwn(profile.pins,num) && !Object.hasOwn(after.pins,num),"缺失或重复脚号 "+num);
        const [name,side,pos]=profile.pins[num];
        check(name===p.pinName && grid(pos) && ["left","right","bottom","top"].includes(side),"脚名、极性或位置 "+num);
        const attrs=all("ATTR").filter(([,a])=>a.parentId===header.id).map(([,a])=>a);
        const get=key=>attrs.find(a=>a.key===key);
        const pn=get("Pin Name"),no=get("Pin Number"),type=get("Pin Type");
        check(attrs.length===3 && pn?.value===name && String(no?.value)===num &&
              type && type.value===p.direction && pn.valueVisible && no.valueVisible &&
              !attrs.some(a=>a.locked),"脚属性 "+num);
        before.pins[num]=[p.x,p.y,p.side,name];
        types[num]=type.value;
        const hor=side==="left" || side==="right";
        const [lo,hi]=hor?[b,t]:[l,r];
        const half=hor?7:Math.max(10,3*name.length);
        check(lo+half<=pos && pos<=hi-half && !slots.some(s=>s.side===side && Math.abs(s.pos-pos)<half+s.half),
              "脚间距不足 "+num);
        slots.push({side,pos,half});
        const [dx,dy,rotation]={left:[-1,0,0],right:[1,0,180],bottom:[0,-1,90],top:[0,1,270]}[side];
        const x=hor?(dx<0?l:r):pos, y=hor?pos:(dy<0?b:t);
        const u=x+pin.length*dx,v=y+pin.length*dy;
        after.pins[num]=[u,v,side,name];
        Object.assign(pin,{x:u,y:-v,rotation});
        Object.assign(type,{x:u,y:-v});
        const move=(a,x,y,align)=>Object.assign(a,{x,y:-y,align,rotation:0});
        if (hor) {
            move(pn,x-dx*3,y,dx<0?"LEFT_MIDDLE":"RIGHT_MIDDLE");
            move(no,x+dx*(pin.length===10?1:4),y+1,dx<0?"RIGHT_BOTTOM":"LEFT_BOTTOM");
        } else {
            move(pn,x,y-dy*7,"CENTER_MIDDLE");
            move(no,x-2,y+dy*9,"RIGHT_MIDDLE");
        }
    }
    // Only a reviewed pin-one dot can move. Reject arbitrary decorative art.
    if (all("ELLIPSE").length || profile.pinOneDot) {
        const dot=one("ELLIPSE"),old=before.pins["1"],next=after.pins["1"];
        const radius=Math.abs(dot.radiusX);
        const inset=(body,side)=>side==="left"?body[0]+5:body[2]-5;
        check(profile.pinOneDot===true && ["left","right"].includes(old?.[2]) &&
              ["left","right"].includes(next?.[2]) &&
              !dot.locked && !dot.rotation && radius>0 && radius<=2 &&
              radius===Math.abs(dot.radiusY) && dot.centerX===inset(before.body,old[2]) &&
              [5,10].includes(-dot.centerY-old[1]) && next[1]+10+radius<t &&
              !slots.some(s=>s.side===next[2] && s.pos!==next[1] && Math.abs(s.pos-next[1]-10)<10),
              "请核对脚 1 标记");
        before.dot=[dot.centerX,-dot.centerY,radius];
        after.dot=[inset(after.body,next[2]),next[1]+10,radius];
        dot.centerX=after.dot[0];
        dot.centerY=-after.dot[1];
    }
    Object.assign(rect,{dotX1:l,dotY1:-b,dotX2:r,dotY2:-t});
    part.BBOX=[l,b,r,t];
    // This source always retains the identity of its input. Only a freshly
    // copied document can be submitted to updateDocumentSource.
    const edited=rows.map(([h,v])=>JSON.stringify(h)+"||"+JSON.stringify(v)).join("|\n");
    return {before,after,types,edited};
}

async function symbolSnapshot(profile) {
    const list=await eda.lib_Device.search(profile.code,undefined,undefined,undefined,30,1);
    const hits=list.filter(d=>d.supplierId===profile.code && d.name===profile.name &&
        d.manufacturerId===profile.name && d.footprint?.name===profile.footprint);
    if (hits.length!==1) throw Error("原器件未唯一匹配");
    const {name,uuid,libraryUuid,manufacturerId,supplierId,footprint,symbol}=hits[0];
    const device={name,uuid,libraryUuid,manufacturerId,supplierId,footprint,symbol};
    const geometry=await eda.lib_Symbol.getGeometry(symbol.uuid,symbol.libraryUuid);
    const source=await eda.lib_Symbol.getDocumentSource(symbol.uuid,symbol.libraryUuid);
    if (!source || !geometry) throw Error("无法读取符号几何或源码");
    return {device,geometry,source};
}

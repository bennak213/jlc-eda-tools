// Read-only, including when run without an open schematic. Never accept JS from the UI.
const requirePart = (ok,reason) => { if (!ok) throw Error(reason); };
const same=(a,b)=>a===b || (a && b && typeof a==="object" && typeof b==="object" &&
    Object.keys(a).length===Object.keys(b).length && Object.keys(a).every(k=>Object.hasOwn(b,k)&&same(a[k],b[k])));
async function geometry(symbol,footprint) {
    const s=await eda.lib_Symbol.getGeometry(symbol.uuid,symbol.libraryUuid);
    const f=await eda.lib_Footprint.getGeometry(footprint.uuid,footprint.libraryUuid);
    requirePart(s?.uuid===symbol.uuid && s.pins?.length && f?.uuid===footprint.uuid && f.pads?.length,
        "原件或副本的几何数据不完整");
    const pins=s.pins.map(p=>({number:String(p.pinNumber??""),name:p.pinName||"",x:p.x,y:p.y,
        side:p.side,length:p.length,direction:p.direction,rotation:p.rotation}));
    const pads=f.pads.map(({padId,...pad})=>({...pad,padNumber:String(pad.padNumber??"")}));
    const numbers=new Set(pins.map(p=>p.number));
    const padNumbers=new Set(pads.map(p=>p.padNumber).filter(Boolean));
    requirePart(!numbers.has("") && numbers.size===pins.length && padNumbers.size===numbers.size &&
        pins.every(p=>padNumbers.has(p.number)), "引脚与焊盘编号不一致或含多子部件，请人工核对");
    requirePart(s.bodyBBox && pins.every(p=>[p.x,p.y].every(Number.isFinite)) &&
        pads.every(p=>[p.x,p.y,p.width,p.height].every(Number.isFinite)), "缺少可预览的引脚或焊盘尺寸");
    const raw=await eda.lib_Footprint.getDocumentSource(footprint.uuid,footprint.libraryUuid);
    requirePart(typeof raw==="string" && raw.length,"未取得封装焊盘源码");
    const padSource=raw.trim().split(/\r?\n/).flatMap(line=>{
        const pos=line.indexOf("||");
        return pos>0 && JSON.parse(line.slice(0,pos)).type==="PAD" ?
             [JSON.parse(line.slice(pos+2).replace(/\|$/,""))]:[];
    });
    requirePart(padSource.length===pads.length,"焊盘源码与几何数量不符");
    const bounds=(axis,sign)=>Math.max(...pads.map(p=>sign*p[axis]+Math.hypot(p.width,p.height)/2))*sign;
    const extent=f.fullBBox || {minX:bounds("x",-1),maxX:bounds("x",1),minY:bounds("y",-1),maxY:bounds("y",1)};
    return {pins,pads,padSource,body:s.bodyBBox,extent};
}
async function inspect(input) {
    const {code,part,package:pkg}=input;
    const target=await eda.lib_LibrariesList.getPersonalLibraryUuid();
    requirePart(target,"请登录嘉立创个人库");
    const list=await eda.lib_Device.search(code||part,undefined,undefined,undefined,50,1);
    const hits=list.filter(d=>d.libraryUuid!==target && d.symbol?.uuid && d.footprint?.uuid &&
        (!code || d.supplierId===code) && d.manufacturerId?.toUpperCase()===part &&
        (!pkg || pkg.toUpperCase()===d.footprint.name?.toUpperCase()));
    requirePart(hits.length===1,"料号、完整厂商型号及封装未唯一匹配，请核对立创编号和封装全名。匹配数 "+hits.length);
    const d=hits[0];
    const device=await eda.lib_Device.get(d.uuid,d.libraryUuid);
    requirePart(d.supplierId && device?.uuid===d.uuid && device.libraryUuid===d.libraryUuid &&
        device.association?.symbol?.libraryUuid===d.symbol.libraryUuid &&
        device.association?.footprint?.libraryUuid===d.footprint.libraryUuid &&
        device.association?.symbol?.uuid===d.symbol.uuid && device.association?.footprint?.uuid===d.footprint.uuid &&
        device.property?.supplierId===d.supplierId && device.property.manufacturerId===d.manufacturerId,
        "库器件绑定或物料不一致");
    const association=a=>({uuid:a.uuid,libraryUuid:a.libraryUuid,name:a.name});
    const geom=await geometry(d.symbol,d.footprint);
    // Compare the same JSON representation as the desktop bridge, including optional fields.
    return JSON.parse(JSON.stringify({target,device:association(d),symbol:association(d.symbol),
         footprint:association(d.footprint),code:d.supplierId,part:d.manufacturerId,
         maker:device.property.manufacturer||"",geom}));
}

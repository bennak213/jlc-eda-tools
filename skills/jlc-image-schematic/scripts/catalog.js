// An edited symbol must come from the reviewed device copy. Its library name
// differs from the manufacturer's part number used by the BOM.
async function readCopy(copy, code) {
    const {libraryUuid,deviceUuid,symbolUuid,deviceName,model,footprint,footprintUuid}=copy;
    const d=await eda.lib_Device.get(deviceUuid,libraryUuid);
    const a=d?.association, p=d?.property;
    if (!d || d.uuid!==deviceUuid || d.libraryUuid!==libraryUuid || d.name!==deviceName ||
        !p || p.supplierId!==code || p.manufacturerId!==model ||
        a?.symbol?.uuid!==symbolUuid || a.symbol.libraryUuid!==libraryUuid ||
        a.footprint?.uuid!==footprintUuid || a.footprint.libraryUuid!==copy.footprintLibraryUuid)
        throw Error("符号副本绑定不符 "+code);
    return {libraryUuid,uuid:deviceUuid,name:model,placementName:deviceName,supplierId:code,
            symbol:a.symbol,footprint:{...a.footprint,name:footprint}};
}

// Only library reads run concurrently. Keep the same search scope and exact
// match rules, including the ambiguity check, regardless of completion order.
async function catalog(instances, expected, limit=4) {
    async function lookup(requests, read) {
        const queue = requests.entries();
        const results = new Map();
        async function worker() {
            for (const [key,item] of queue) results.set(key,await read(key,item));
        }
        await Promise.all(Array.from({length:Math.min(limit,requests.size)},worker));
        return results;
    }
    const codes = new Map(), geometries = new Map();
    const keyOf=c=>JSON.stringify([expected[c.ref].code,c.symbolCopy || null]);
    for (const {c,mirror} of instances) {
        if (mirror) throw Error("镜像布局需单独核对 "+c.ref);
        if (!codes.has(keyOf(c))) codes.set(keyOf(c),c);
    }
    const devices = await lookup(codes,async (_,c)=>{
        const code=expected[c.ref].code;
        if (c.symbolCopy) return readCopy(c.symbolCopy,code);
        const list = await eda.lib_Device.search(code,undefined,undefined,undefined,30,1);
        const found = list.filter(d=>d.supplierId===code && d.libraryUuid && d.symbol?.uuid &&
            (!c.name || d.name===c.name) && (!c.footprint || d.footprint?.name===c.footprint));
        if (found.length!==1) throw Error("库器件未唯一匹配 "+c.ref+" "+code);
        return found[0];
    });
    const symbolKey = ({device:d,sub})=>JSON.stringify([d.symbol.libraryUuid,d.symbol.uuid,sub]);
    for (const inst of instances) {
        const {c} = inst;
        const d = devices.get(keyOf(c));
        if (!d.footprint?.name || !d.name || (c.name && c.name!==d.name) ||
            (c.footprint && c.footprint!==d.footprint.name)) throw Error("型号或封装冲突 "+c.ref);
        inst.device = d;
        geometries.set(symbolKey(inst),inst);
    }
    const symbols = await lookup(geometries,async (_, {device:d,sub,c})=>{
        const g = await eda.lib_Symbol.getGeometry(d.symbol.uuid,d.symbol.libraryUuid,sub);
        if (!g?.pins?.length) throw Error("未获取引脚 "+c.ref);
        return g;
    });
    for (const inst of instances) {
        const {x,y,rotation} = inst;
        inst.geometry = symbols.get(symbolKey(inst));
        if (inst.c.symbolCopy) {
            const want=inst.c.symbolCopy.pins, got=inst.geometry.pins;
            if (got.length!==Object.keys(want).length || new Set(got.map(p=>String(p.pinNumber))).size!==got.length ||
                got.some(p=>JSON.stringify(want[p.pinNumber])!==JSON.stringify([p.x,p.y,p.side,p.pinName,p.direction])))
                throw Error("副本引脚已变化 "+inst.c.ref);
        }
        inst.libraryPins = inst.geometry.pins.map(pin=>{
            let u=pin.x, v=pin.y;
            for(let i=0;i<rotation;i+=90) [u,v]=[-v,u];
            return {...pin,x:x+u,y:y+v};
        });
    }
    return devices.size;
}

// This entry point only uses library APIs. No canvas or active document is required.
async function symbolData(plan, hints) {
    const items = Object.entries(plan.components).map(([ref,p]) => ({
        c:{ref, name:hints.models?.[ref] || p.model, footprint:hints.footprints?.[ref] || p.footprint,
           symbolCopy:hints.symbolCopies?.[ref]},
        x:0, y:0, rotation:0
    }));
    await catalog(items,plan.components);
    const result = {};
    for (const {c,device,geometry} of items) {
        const {minX,minY,maxX,maxY} = geometry.bodyBBox;
        const pins = {};
        for (const p of geometry.pins) {
            if (Object.hasOwn(pins,p.pinNumber)) throw Error("重复脚号 "+c.ref+"."+p.pinNumber);
            pins[p.pinNumber] = [p.x,p.y,p.side,p.pinName];
        }
        result[c.ref] = {code:device.supplierId, name:device.name, footprint:device.footprint.name,
                         body:[minX,minY,maxX,maxY], pins};
        if(device.manufacturerId && device.manufacturerId!==device.name)
            result[c.ref].mpn=device.manufacturerId;
    }
    return result;
}

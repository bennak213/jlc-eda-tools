// One library lookup per LCSC code, one geometry request per symbol and subpart.
async function catalog(instances, expected) {
    const devices = new Map(), symbols = new Map();
    for (const inst of instances) {
        const {c,sub,x,y,rotation,mirror} = inst;
        const part = expected[c.ref];
        const code = part.code;
        if (!devices.has(code)) {
            const list = await eda.lib_Device.search(code,undefined,undefined,undefined,30,1);
            const found = list.filter(d=>d.supplierId===code && d.libraryUuid && d.symbol?.uuid &&
                (!c.name || d.name===c.name) && (!c.footprint || d.footprint?.name===c.footprint));
            if (found.length!==1) throw Error("库器件未唯一匹配 "+c.ref+" "+code);
            devices.set(code,found[0]);
        }
        const d = devices.get(code);
        if (!d.footprint?.name || !d.name || (c.name && c.name!==d.name) ||
            (c.footprint && c.footprint!==d.footprint.name)) throw Error("型号或封装冲突 "+c.ref);
        const key = JSON.stringify([d.symbol.libraryUuid,d.symbol.uuid,sub]);
        if (!symbols.has(key)) {
            const g = await eda.lib_Symbol.getGeometry(d.symbol.uuid,d.symbol.libraryUuid,sub);
            if (!g?.pins?.length) throw Error("未获取引脚 "+c.ref);
            symbols.set(key,g);
        }
        if (mirror) throw Error("镜像布局需单独核对 "+c.ref);
        inst.geometry = symbols.get(key);
        inst.libraryPins = inst.geometry.pins.map(pin=>{
            let u=pin.x, v=pin.y;
            for(let i=0;i<rotation;i+=90) [u,v]=[-v,u];
            return {...pin,x:x+u,y:y+v};
        });
        inst.device = d;
    }
    return devices.size;
}

// This entry point only uses library APIs. No canvas or active document is required.
async function symbolData(plan, hints) {
    const items = Object.entries(plan.components).map(([ref,p]) => ({
        c:{ref, name:hints.models?.[ref] || p.model, footprint:hints.footprints?.[ref] || p.footprint},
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
    }
    return result;
}

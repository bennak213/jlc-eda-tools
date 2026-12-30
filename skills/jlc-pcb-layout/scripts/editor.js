// Invocation body. The local driver supplies op, target and optionally reviewed data.
const ensure = (ok, why) => { if (!ok) throw Error(why); };
async function guard() {
    const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    ensure(target.project && target.pcb && doc?.uuid===target.pcb &&
        doc.parentProjectUuid===target.project, "当前工程或 PCB 已切换");
}
async function pages(get) {
    const rows = [], used = new Set();
    let cursor, total;
    do {
        const page = await get({limit:200,cursor});
        ensure(Array.isArray(page?.items), "分页返回值无效");
        if (page.total!=null) {
            ensure(total==null || total===page.total,"分页总数变化");
            total=page.total;
        }
        rows.push(...page.items);
        cursor = page.nextCursor;
        ensure((!page.hasMore || cursor) && !used.has(cursor), "分页不完整或重复");
        used.add(cursor);
    } while (cursor);
    ensure(total==null || total===rows.length,"分页数量不符");
    return rows;
}
const key = x => JSON.stringify(x);
const byKey = (a,b) => key(a).localeCompare(key(b));
const canonical = obj => Array.isArray(obj) ? obj.map(canonical) :
    obj && typeof obj==="object" ? Object.fromEntries(Object.keys(obj).sort().map(k=>[k,canonical(obj[k])])) : obj;
const same = (a,b) => key(canonical(a))===key(canonical(b));
const lineKey = ([n,l,w,x,y,u,v]) => x>u || (x===u && y>v) ? [n,l,w,u,v,x,y] : [n,l,w,x,y,u,v];

async function snapshot() {
    await guard();
    const layers = (await eda.pcb_Layer.getAllLayers()).filter(l=>
        ["SIGNAL","PLANE"].includes(l.type) && l.layerStatus===1).map(l=>l.id).sort((a,b)=>a-b);
    ensure(same(layers,[1,2]),"需单独核对叠层");
    const nativeRules = await eda.pcb_Drc.getCurrentRuleConfiguration();
    ensure(nativeRules && Object.keys(nativeRules).length,"无法读取设计规则");
    const unsupported = [], parts = Object.create(null), tracks = [], vias = [], outline = [];
    const ids = new Set();
    const remember = p => { const id=p.getState_PrimitiveId(); ids.add(id); return id; };
    for (const part of await eda.pcb_PrimitiveComponent.getAll()) {
        const id = remember(part), ref = part.getState_Designator();
        ensure(id && ref && !Object.hasOwn(parts,ref),"缺失或重复位号 "+ref);
        const bbox = await eda.pcb_Primitive.getPrimitivesBBox([id]);
        const pads = [];
        for (const pad of await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id)) {
            remember(pad);
            const special = pad.getState_SpecialPad();
            ensure(pad.getState_Hole()===null && (special==null || (Array.isArray(special) && !special.length)),
                "孔或特殊焊盘需单独核对 "+ref);
            const raw = pad.getState_Pad(), angle = pad.getState_Rotation();
            ensure(Array.isArray(raw) && Number.isFinite(angle) && angle%90===0, "焊盘几何未覆盖 "+ref);
            let [kind,w,h] = raw;
            if (kind==="ELLIPSE" && h==null) h=w;
            const shape = kind==="RECT" && !raw.slice(3).some(Boolean) ? "rect" :
                (["OVAL","ELLIPSE"].includes(kind) && w===h ? "circle" : null);
            ensure(shape && pad.getState_PadNumber()!=null, "需单独核对焊盘形状或编号 "+ref);
            if (angle%180) [w,h]=[h,w];
            pads.push([String(pad.getState_PadNumber()),pad.getState_Net()||"",pad.getState_Layer(),
                pad.getState_X(),pad.getState_Y(),w,h,shape]);
        }
        const fp = part.getState_Footprint();
        const inBom = part.getState_AddIntoBom();
        ensure(typeof inBom==="boolean","无法确认 BOM 状态 "+ref);
        parts[ref] = {id,footprint:typeof fp==="string"?fp:fp?.name,code:part.getState_SupplierId()||"",
            bom:inBom?"yes":"no",
            x:part.getState_X(),y:part.getState_Y(),rotation:part.getState_Rotation(),
            layer:part.getState_Layer(),locked:part.getState_PrimitiveLock(),
            body:[bbox.minX,bbox.minY,bbox.maxX,bbox.maxY],pads:pads.sort(byKey)};
    }
    for (const l of await eda.pcb_PrimitiveLine.getAll()) {
        const layer = l.getState_Layer();
        if (![1,2,11].includes(layer)) continue;
        remember(l);
        const xy = [l.getState_StartX(),l.getState_StartY(),l.getState_EndX(),l.getState_EndY()];
        if (layer===11) outline.push(xy);
        else tracks.push(lineKey([l.getState_Net(),layer,l.getState_LineWidth(),...xy]));
    }
    for (const h of await eda.pcb_PrimitiveVia.getAll()) {
        remember(h);
        ensure(h.getState_ViaType()===0, "仅支持普通贯穿过孔");
        vias.push([h.getState_Net(),h.getState_X(),h.getState_Y(),h.getState_Diameter(),h.getState_HoleDiameter()]);
    }
    // Include multilayer objects and holes. Unrecognized shapes block the simple copper model.
    const all = await pages(opt=>eda.pcb_Primitive.findPrimitives({...opt,layers:[1,2,11,12]}));
    for (const obj of all) if (!ids.has(obj.primitiveId)) unsupported.push(obj.primitiveId||"unknown");
    for (const kind of ["Region","Pour","Fill","Arc","Polyline","Pad"]) {
        for (const item of await eda["pcb_Primitive"+kind].getAll()) {
            if (kind==="Region" || ([1,2,11,12].includes(item.getState_Layer()) &&
                !ids.has(item.getState_PrimitiveId()))) unsupported.push(kind);
        }
    }
    const ratlines = await pages(opt=>eda.pcb_Document.getRatlines(opt));
    await guard();
    const drcPassed = await eda.pcb_Drc.check(true,false,false);
    ensure(typeof drcPassed==="boolean","无法确认原生 DRC 结果");
    await guard();
    return {project:target.project,pcb:target.pcb,unit:"mil",native:true,layers,parts,nativeRules,
        tracks:tracks.sort(byKey),vias:vias.sort(byKey),outline:outline.sort(byKey),drcPassed,
        unsupported:unsupported.sort(),ratlines:ratlines.length};
}
function checkBoard(live,planned) {
    for (const k of ["project","pcb","unit","layers","nativeRules","parts","unsupported"]) {
        ensure(same(live[k],planned[k]),"回读变化 "+k);
    }
    const edges = b=>b.outline.map(xy=>lineKey(["",11,0,...xy])).sort(byKey);
    ensure(same(edges(live),edges(planned)),"板框已变化");
    ensure(same(live.tracks,planned.tracks.map(lineKey).sort(byKey)) &&
        same(live.vias,[...planned.vias].sort(byKey)), "线段或过孔不符");
}
await guard();
ensure((await eda.dmt_Pcb.getAllPcbsInfo()).some(p=>p.uuid===target.pcb),"未定位到 PCB");
const live = await snapshot();
if (op==="capture") return live;
ensure(op==="apply" && review.action && review.reply===review.action,"未经本版确认");
const {source,expected,moved} = review.payload;
checkBoard(live,source);
ensure(live.ratlines===source.ratlines && live.drcPassed===source.drcPassed &&
    !live.unsupported.length,"飞线、DRC 或模型改变");
await guard();
const group = await eda.pcb_Document.beginCommandGroup("PCB "+review.action);
ensure(group?.groupId,"无法开启命令组");
let committing = false;
try {
    for (const ref of moved) {
        await guard();
        const c = expected.parts[ref];
        ensure(!live.parts[ref].locked && c.id===live.parts[ref].id,"器件状态不符");
        ensure(await eda.pcb_PrimitiveComponent.modify(c.id,{x:c.x,y:c.y}),"无法平移 "+ref);
    }
    for (const [n,x,y,d,h] of expected.vias.slice(source.vias.length)) {
        await guard();
        ensure(await eda.pcb_PrimitiveVia.create(n,x,y,h,d,0,null,null,false),"过孔失败 "+n);
    }
    for (const [n,l,w,x,y,u,v] of expected.tracks.slice(source.tracks.length)) {
        await guard();
        ensure(await eda.pcb_PrimitiveLine.create(n,l,x,y,u,v,w,false),"走线失败 "+n);
    }
    const now = await snapshot();
    checkBoard(now,expected);
    ensure(now.ratlines===0 && now.drcPassed,"飞线或 DRC 未通过");
    await guard();
    committing = true;
    ensure(await eda.pcb_Document.commitCommandGroup(group.groupId),"命令组状态待查");
} catch (err) {
    if (!committing) {
        await guard();
        ensure(await eda.pcb_Document.rollbackCommandGroup(group.groupId),"回滚失败，需回读");
    }
    throw err;
}
await guard();
ensure(await eda.pcb_Document.save(),"保存状态待查");
const saved = await snapshot();
checkBoard(saved,expected);
ensure(saved.ratlines===0 && saved.drcPassed,"保存后检查未通过");
await guard();
return saved;

// Async invoke body. batch.py supplies data and embeds the existing region renderer.
const {project, page, mode, shared} = __CLI__.args;
const {plan, layout} = input;
const expected = plan.components;
const refs = Object.keys(expected);
const ensure = (ok, msg) => { if (!ok) throw Error(msg); };
function value(r) {
    ensure(r?.ok, JSON.stringify(r?.error || "EDA 调用失败"));
    return r.value;
}
async function guard() {
    const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    ensure(project && page && doc?.uuid === page && doc.parentProjectUuid === project, "活动工程或图页已改变");
}
async function sync() {
    value(await eda.sch_SourceDocument.waitForPersistReady({projectId:project}));
    value(await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000}));
    await guard();
}
await guard();
ensure(["catalog","draw","probe","export"].includes(mode), "未知操作");
const owner = await eda.dmt_Project.getCurrentProjectInfo();
ensure(owner.uuid === project && owner.friendlyName === plan.project, "计划工程名或 UUID 不匹配");
const sheet = (await eda.dmt_Schematic.getAllSchematicsInfo()).find(s =>
    s.parentProjectUuid === project && s.page.some(p => p.uuid === page && p.name === plan.page));
ensure(sheet, "图页名或 UUID 不匹配");
const id = {projectId:project, schematicName:sheet.name, pageName:plan.page};
await sync();
if (mode==="catalog") {
    const items = Object.keys(layout.parts).map(ref=>{
        const [x,y,rotation] = layout.parts[ref];
        return {c:{ref,name:layout.models?.[ref],footprint:layout.footprints?.[ref]},x,y,rotation};
    });
    await catalog(items,expected);
    const parts = {};
    for (const {c,device,x,y,rotation,libraryPins} of items) {
        const pins = Object.fromEntries(libraryPins.map(p=>[p.pinNumber,[p.x,p.y]]));
        ensure(Object.keys(pins).length===libraryPins.length &&
            Object.keys(pins).length===Object.keys(expected[c.ref].pins).length &&
            Object.keys(pins).every(n=>Object.hasOwn(expected[c.ref].pins,n)), "库引脚集合不符 "+c.ref);
        parts[c.ref]=[device.name,device.footprint.name,x,y,rotation,pins];
    }
    await guard();
    return {...layout,parts};
}
const component = eda.sch_PrimitiveComponent;
const source = eda.sch_SourcePrimitiveComponent;
const attributes = eda.sch_PrimitiveAttribute;
const wire = eda.sch_PrimitiveWire;
const readBoard = async () => Object.values(JSON.parse(await eda.sch_Netlist.getNetlist("JLCEDA")).components);
const geometry = async primitiveId => value(await eda.sch_SourcePin.getGeometry({...id,primitiveId}));
const instances = layout.components.flatMap(c => (c.subParts || [{}]).map(s => ({
    c, sub:s.subPartName, x:c.x+(s.dx || 0), y:c.y+(s.dy || 0),
    rotation:s.rotation ?? c.rotation ?? 0, mirror:s.mirror ?? c.mirror ?? false,
    pins:c.pins.filter(p=>!s.subPartName || p.subPartName === s.subPartName)
})));
const before = await readBoard();
const isAuto = n => /^\$\d+N\d+$/.test(n);
const pinKey = c => Object.values(c.pinInfoMap).map(p=>[c.props.Designator+"."+p.number,p.net || ""]);
function boardSignature(board) {
    const pairs = board.flatMap(pinKey);
    const groups = new Map();
    for (const [key,n] of pairs) {
        if (!groups.has(n)) groups.set(n,[]);
        groups.get(n).push(key);
    }
    return JSON.stringify(pairs.map(([key,n])=>[key,isAuto(n) ? groups.get(n).sort() : n]).sort());
}
async function blank() {
    await guard();
    ensure((await component.getAll()).every(o=>o.componentType==="sheet") &&
           !(await wire.getAll()).length && !(await eda.sch_PrimitiveText.getAll()).length,
           "仅向空白独立图页批量放置。已有内容，请只读复核");
    const region = {minX:-100000,minY:-100000,maxX:100000,maxY:100000};
    const elements = value(await eda.sch_Document.getElementsInRegion({...id,region}));
    ensure(!elements.some(e=>e.type!=="Sheet" && e.type!=="DrawingSheet"), "图页含其他图元，请先检查");
}
function checkPins(inst, pins) {
    // SourcePin may return every unit at the same origin. Inspect this unit only.
    if (inst.sub) pins = pins.filter(g => inst.pins.some(p => String(g.pinNumber)===String(p.number)));
    const wrong = inst.pins.find(p => !pins.some(g => String(g.pinNumber)===String(p.number) &&
        p.x===g.x && p.y===g.y && (!p.name || p.name===g.pinName)));
    ensure(inst.pins.length && !wrong && inst.pins.length===pins.length,
           "引脚位置或定义不符 "+inst.c.ref+"."+(wrong?.number || "?"));
}
async function inspect() {
    await guard();
    const parts = await component.getAll("part");
    ensure(parts.length === instances.length, "图页实例数量不符");
    const nc = [];
    for (const inst of instances) {
        const {c,sub,x,y} = inst;
        const part = parts.find(p=>p.designator===c.ref && (!sub || p.subPartName===sub));
        ensure(part && part.x===x && part.y===y && part.supplierId===c.lcsc &&
               part.footprint?.name===c.footprint, "图页实例或封装不符 "+c.ref);
        checkPins(inst,await geometry(part.primitiveId));
        const pins = await component.getAllPinsByPrimitiveId(part.primitiveId);
        if (sub) ensure(pins.length===inst.pins.length &&
            pins.every(g=>inst.pins.some(p=>String(g.pinNumber)===String(p.number))), "分部引脚不符 "+c.ref);
        for (const p of pins) if (p.noConnected) nc.push(c.ref+"."+p.pinNumber);
    }
    const board = await readBoard();
    if (mode==="draw") {
        const old = board.filter(c=>!refs.includes(c.props.Designator));
        ensure(boardSignature(old)===boardSignature(before),"原工程的其他连接发生变化");
    }
    const components = {};
    const internals = new Map();
    for (const c of layout.components) {
        const ref = c.ref, want = expected[ref];
        const matches = board.filter(p=>p.props.Designator===ref);
        ensure(matches.length===1,"缺少或重复位号 "+ref);
        const {props,pinInfoMap} = matches[0];
        const pins = Object.fromEntries(Object.values(pinInfoMap).map(p=>[p.number,p.net || ""]));
        components[ref] = {code:props["Supplier Part"],mpn:props["Manufacturer Part"],
            manufacturer:props.Manufacturer, footprint:props.FootprintName,
            bom:props["Add into BOM"],pcb:props["Convert to PCB"],pins};
        const row = components[ref];
        ensure(row.code===want.code && row.mpn===(c.mpn || c.name) && row.footprint===c.footprint &&
               row.bom===(want.dnp?"no":"yes") && row.pcb==="yes","料号、型号、封装或装配不符 "+ref);
        ensure(Object.keys(pins).length===Object.keys(want.pins).length,"脚数不符 "+ref);
        for (const [num,net] of Object.entries(want.pins)) {
            const got = pins[num], k = ref+"."+num;
            ensure((net===null)===nc.includes(k),"NC 状态不符 "+k);
            if (net?.startsWith("@")) {
                if (!internals.has(net)) internals.set(net,got);
                ensure(isAuto(got) && internals.get(net)===got, "内部网断开 "+k);
            } else ensure(got===(net ?? ""), k+" 预期 "+net+" 实际 "+got);
        }
    }
    ensure(new Set(internals.values()).size===internals.size,"内部网短接");
    const all = await eda.sch_Drc.check(true,false,true);
    const local = all.filter(d=>d.primitives?.some(p=>p.sheet===page));
    const errors = all.filter(d=>d.type!=="warn" && (local.includes(d) || !d.primitives?.length));
    const overlaps = await eda.sch_Document.checkComponentOverlaps();
    ensure(!errors.length && overlaps.pageUuid===page && !overlaps.overlaps.length &&
        !overlaps.uncheckedComponents.length, "DRC 或重叠检查未通过 "+JSON.stringify([errors,overlaps]).slice(0,500));
    await guard();
    return {netlist:{project:plan.project,page:plan.page,pageUuid:page,schematic:sheet.name,
                     components,noConnect:nc},drc:{strict:true,local,projectCount:all.length,overlaps}};
}

if (mode!=="export") {
    await blank();
    const used = new Set([...before.map(c=>c.props.Designator),
        ...(await component.getAll("part",true)).map(c=>c.designator)].map(r=>r.toUpperCase()));
    const occupied = refs.filter(r=>used.has(r.toUpperCase()));
    ensure(!occupied.length,"位号已占用 "+occupied.join(","));
    const existing = new Set(before.flatMap(pinKey).map(p=>p[1]).filter(Boolean));
    const conflicts = Object.values(expected).flatMap(c=>Object.values(c.pins))
        .filter(n=>existing.has(n) && !shared.includes(n));
    ensure(!conflicts.length,"跨页网名未确认 "+[...new Set(conflicts)].join(","));
    const devices = await catalog(instances,expected);
    for (const inst of instances) checkPins(inst,inst.libraryPins);
    await blank();
    ensure(boardSignature(await readBoard())===boardSignature(before),"选料期间工程发生变化");
    if (mode==="probe") return {ready:true,devices,instances:instances.length};
    for (const inst of instances) {
        await guard();
        const {c,x,y,rotation,mirror,sub} = inst;
        const {libraryUuid,name} = inst.device;
        const opts = {...id,libraryUuid,name,x,y,rotation,mirror,designator:c.ref};
        if (sub) opts.subPartName = sub;
        const {primitiveId} = value(await source.add(opts));
        inst.primitiveId = primitiveId;
        const pins = await geometry(primitiveId);
        checkPins(inst,pins);
        for (const pin of pins) if (expected[c.ref].pins[pin.pinNumber]===null) {
            await guard();
            value(await eda.sch_SourcePin.setNoConnect({...id,primitiveId,pinId:pin.pinId,noConnect:true}));
        }
        for (const a of c.attributes || []) {
            if (sub && a.subPartName!==sub) continue;
            const {key,x,y,rotation,keyVisible,valueVisible} = a;
            await guard();
            value(await source.updateAttribute({...id,primitiveId,key,x,y,rotation,keyVisible,valueVisible}));
        }
    }
    await sync();
    const placed = await component.getAll("part");
    ensure(placed.length===instances.length, "放置后器件实例数不符");
    for (const {c,primitiveId} of instances) {
        const part = placed.find(o=>o.primitiveId===primitiveId);
        ensure(part?.supplierId===c.lcsc && part.designator===c.ref && part.footprint?.name===c.footprint,
               "接线前器件绑定不符 "+c.ref);
        if (c.nameExpression && part.name!==c.nameExpression) {
            await guard();
            ensure(await component.modify(primitiveId,{name:c.nameExpression}),"恢复器件显示失败 "+c.ref);
        }
        if (expected[c.ref].dnp) {
            await guard();
            ensure(await component.modify(primitiveId,{addIntoBom:false,addIntoPcb:true}), "DNP 设置失败");
        }
    }
    for (const [i,group] of layout.wires.entries()) {
        const [x,y,u,v] = group[0];
        if (x===u && y===v) continue;
        await guard();
        const w = await wire.create(group,layout.wireNets[i] || undefined);
        ensure(w,"导线失败 "+i);
        if (layout.labelAt[i]) {
            const [x,y] = layout.labelAt[i];
            const attrs = await attributes.getAll(w.getState_PrimitiveId());
            const a = attrs.find(a=>a.key==="Name" && a.value===layout.wireNets[i]);
            await guard();
            ensure(a && await attributes.modify(a.primitiveId,{x,y,valueVisible:true,rotation:0}),"标签失败 "+i);
        }
    }
    for (const t of layout.terminals) {
        await guard();
        const call = t.kind==="netport" ? "createNetPort" : "createNetFlag";
        ensure(await component[call](t.type,t.net,t.x,t.y,t.rotation || 0,!!t.mirror),"端口失败 "+t.net);
    }
    for (const t of layout.texts) {
        await guard();
        ensure(await eda.sch_PrimitiveText.create(t.x,t.y,t.text,t.rotation || 0),"文本失败");
    }
    await sync();
    await inspect();
    ensure(await eda.sch_Document.save(),"保存失败");
    await sync();
}
const result = await inspect();
const file = await eda.sch_ManufactureData.getExportDocumentFile("schematic","PNG",
    {theme:"Black on White",lineWidth:"Always 1px"},"Current Schematic Page");
ensure(file,"整页导出失败");
const bytes = new Uint8Array(await file.arrayBuffer());
let binary = "";
for (let i=0;i<bytes.length;i+=8192) binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
await guard();
const detail = await renderDetail({args:{project,page,refs,width:1300,padding:22}});
return {...result,png:btoa(binary),detail:detail.png,saved:mode==="draw"};

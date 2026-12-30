// Async invoke body. batch.py supplies data and embeds the existing region renderer.
const {project, page, mode, shared} = __CLI__.args;
const {plan, layout} = input;
const expected = plan.components;
const refs = Object.keys(expected);
const ensure = (ok, msg) => { if (!ok) throw Error(msg); };
const timings = {}, recoveredGroups = [];
let started = Date.now();
function elapsed(stage) {
    const now = Date.now();
    timings[stage] = now - started;
    started = now;
}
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
ensure(["catalog","draw","probe","export","inventory","inspect","resume","place"].includes(mode), "未知操作");
const owner = await eda.dmt_Project.getCurrentProjectInfo();
ensure(owner.uuid === project && owner.friendlyName === plan.project, "计划工程名或 UUID 不匹配");
const sheet = (await eda.dmt_Schematic.getAllSchematicsInfo()).find(s =>
    s.parentProjectUuid === project && s.page.some(p => p.uuid === page && p.name === plan.page));
ensure(sheet, "图页名或 UUID 不匹配");
if (__CLI__.args.newPageParent) ensure(sheet.name === __CLI__.args.newPageParent, "新图页所属原理图与确认方案不符");
if (input.destination) {
    const dest=input.destination;
    const info=await eda.dmt_Schematic.getSchematicPageInfo(page);
    const data=info.titleBlockData;
    ensure(sheet.uuid===dest.sheet && sheet.name===dest.schematic && sheet.parentBoardName===dest.board &&
        Number(data?.Width?.value)===dest.width && Number(data?.Height?.value)===dest.height &&
        String(data?.["Title Block Position"]?.value)===dest.titlePosition,
        "目标板、原理图或图纸尺寸已变化，请重新核对");
}
const id = {projectId:project, schematicName:sheet.name, pageName:plan.page};
await sync();
if (mode==="catalog") {
    const items = Object.keys(layout.parts).map(ref=>{
        const [x,y,rotation] = layout.parts[ref];
        return {c:{ref,name:layout.models?.[ref],footprint:layout.footprints?.[ref],
                   symbolCopy:layout.symbolCopies?.[ref]},x,y,rotation};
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
async function geometry(primitiveId,inst) {
    const pins=value(await eda.sch_SourcePin.getGeometry({...id,primitiveId}));
    if (pins.length || !inst.c.symbolCopy || inst.sub) return pins;
    // Some renamed single-part symbols keep the original subpart name.
    // SourcePin then reports an empty array even after persistence. Read
    // the placed pins directly, retaining the same strict checkPins gate.
    await sync();
    const visible=await component.getAllPinsByPrimitiveId(primitiveId);
    ensure(visible?.length && visible.every(p=>p.primitiveId && p.pinName &&
        p.pinType===inst.c.symbolCopy.pins[p.pinNumber]?.[4]),"副本引脚类型不符 "+inst.c.ref);
    return visible;
}
const instances = layout.components.flatMap(c => (c.subParts || [{}]).map(s => ({
    c, sub:s.subPartName, x:c.x+(s.dx || 0), y:c.y+(s.dy || 0),
    rotation:s.rotation ?? c.rotation ?? 0, mirror:s.mirror ?? c.mirror ?? false,
    pins:c.pins.filter(p=>!s.subPartName || p.subPartName === s.subPartName)
})));
const boardAtStart = await readBoard();
const recovering = mode==="resume";
const writing = ["draw","place","resume"].includes(mode);
const before = recovering || (mode==="export" && input.baseline!==undefined)
    ? boardAtStart.filter(c=>!refs.includes(c.props.Designator)) : boardAtStart;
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
if (mode==="inventory" || mode==="inspect") {
    await blank();
    const used = [...new Set([...before.map(c=>c.props.Designator),
        ...(await component.getAll("part",true)).map(c=>c.designator)])].filter(Boolean);
    if (mode==="inspect") {
        const named = [...new Set(before.flatMap(pinKey).map(p=>p[1]).filter(n=>n && !isAuto(n)))];
        await guard();
        return {used,named,schematic:sheet.name};
    }
    return {used,baseline:boardSignature(before)};
}
if (input.baseline !== undefined || recovering) {
    ensure(input.baseline===boardSignature(before), "工程基线已变化，请复核本次任务");
}
// The editor can reorder segments and reverse their endpoints on readback.
function wireKey(coords, net) {
    ensure(coords.length % 4 === 0, "导线坐标无效");
    const segments = [];
    for (let i=0;i<coords.length;i+=4) {
        segments.push([coords.slice(i,i+2).join(","),coords.slice(i+2,i+4).join(",")].sort().join("/"));
    }
    return JSON.stringify([net || "",segments.sort()]);
}
const existingParts = new Map(), existingWires = new Map();
async function readPartial() {
    existingParts.clear();
    existingWires.clear();
    const parts = await component.getAll("part"), wires = await wire.getAll();
    const ids = new Set([...parts,...wires].map(o=>o.primitiveId));
    const region = {minX:-100000,minY:-100000,maxX:100000,maxY:100000};
    const elements = value(await eda.sch_Document.getElementsInRegion({...id,region}));
    ensure(elements.every(e=>["Sheet","DrawingSheet"].includes(e.type) || ids.has(e.primitiveId) ||
        (e.type==="NetLabel" && wires.some(w=>w.primitiveId===e.parentId && w.net===e.net))),
        "续画页含额外图元或已进入端口阶段，请先只读复核");
    ensure((await component.getAll()).every(o=>["part","sheet"].includes(o.componentType)) &&
        !(await eda.sch_PrimitiveText.getAll()).length, "端口或文字已经放置，请使用 export 复核");
    for (const p of parts) {
        const inst = instances.find(i=>i.c.ref===p.designator && (!i.sub || i.sub===p.subPartName));
        ensure(inst && !existingParts.has(inst) && p.x===inst.x && p.y===inst.y &&
            p.rotation===inst.rotation && !!p.mirror===inst.mirror && p.supplierId===inst.c.lcsc &&
            p.footprint?.name===inst.c.footprint,"续画时器件与计划不符 "+p.designator);
        checkPins(inst,await geometry(p.primitiveId,inst));
        existingParts.set(inst,p.primitiveId);
    }
    const planned = new Set(layout.wires.map((g,i)=>wireKey(g.flat(),layout.wireNets[i])));
    for (const w of wires) {
        const key = wireKey(w.line,w.net);
        ensure(planned.has(key) && !existingWires.has(key),"已有导线与计划不一致");
        existingWires.set(key,w.primitiveId);
    }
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
    if (layout.frames?.length) {
        const rects=await eda.sch_PrimitiveRectangle.getAll();
        const boxes=rects.map(r=>[r.getState_TopLeftX(),r.getState_TopLeftY(),r.getState_Width(),r.getState_Height()]);
        ensure(boxes.length===layout.frames.length && layout.frames.every(want=>
            boxes.some(got=>want.every((v,i)=>got[i]===v))),"分框回读与预览不符 "+JSON.stringify(boxes));
    }
    const parts = await component.getAll("part");
    ensure(parts.length === instances.length, "图页实例数量不符");
    const nc = [];
    for (const inst of instances) {
        const {c,sub,x,y} = inst;
        const part = parts.find(p=>p.designator===c.ref && (!sub || p.subPartName===sub));
        ensure(part && part.x===x && part.y===y && part.supplierId===c.lcsc &&
               part.footprint?.name===c.footprint, "图页实例或封装不符 "+c.ref);
        checkPins(inst,await geometry(part.primitiveId,inst));
        const pins = await component.getAllPinsByPrimitiveId(part.primitiveId);
        if (sub) ensure(pins.length===inst.pins.length &&
            pins.every(g=>inst.pins.some(p=>String(g.pinNumber)===String(p.number))), "分部引脚不符 "+c.ref);
        for (const p of pins) if (p.noConnected) nc.push(c.ref+"."+p.pinNumber);
    }
    const board = await readBoard();
    if (writing) {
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
    if (recovering) await readPartial();
    else await blank();
    const recoveredIds = new Set(existingParts.values());
    const used = new Set([...before.map(c=>c.props.Designator),
        ...(await component.getAll("part",true)).filter(c=>!recoveredIds.has(c.primitiveId)).map(c=>c.designator)].map(r=>r.toUpperCase()));
    const occupied = refs.filter(r=>used.has(r.toUpperCase()));
    ensure(!occupied.length,"位号已占用 "+occupied.join(","));
    const existing = new Set(before.flatMap(pinKey).map(p=>p[1]).filter(Boolean));
    const conflicts = Object.values(expected).flatMap(c=>Object.values(c.pins))
        .filter(n=>existing.has(n) && !shared.includes(n));
    ensure(!conflicts.length,"跨页网名未确认 "+[...new Set(conflicts)].join(","));
    const missing = instances.filter(inst=>!existingParts.has(inst));
    elapsed("targetMs");
    const devices = await catalog(missing,expected);
    for (const inst of missing) checkPins(inst,inst.libraryPins);
    elapsed("catalogMs");
    if (!recovering) await blank();
    else await guard();
    ensure(boardSignature(await readBoard())===boardSignature(boardAtStart),"选料期间工程发生变化");
    elapsed("recheckMs");
    if (mode==="probe") return {ready:true,devices,instances:instances.length,timings};
    for (const inst of instances) {
        await guard();
        const {c,x,y,rotation,mirror,sub} = inst;
        let primitiveId = existingParts.get(inst);
        if (primitiveId===undefined) {
            const {libraryUuid,placementName} = inst.device;
            const name = placementName || inst.device.name;
            const opts = {...id,libraryUuid,name,x,y,rotation,mirror,designator:c.ref};
            if (sub) opts.subPartName = sub;
            primitiveId = value(await source.add(opts)).primitiveId;
        }
        inst.primitiveId = primitiveId;
        const pins = await geometry(primitiveId,inst);
        checkPins(inst,pins);
        for (const pin of pins) if (expected[c.ref].pins[pin.pinNumber]===null) {
            await guard();
            if (pin.pinId!=null) {
                value(await eda.sch_SourcePin.setNoConnect({...id,primitiveId,pinId:pin.pinId,noConnect:true}));
            } else {
                ensure(c.symbolCopy && pin.primitiveId,"副本引脚 ID 缺失 "+c.ref);
                if (!pin.noConnected) await eda.sch_PrimitivePin.modify(pin,{noConnected:true});
                await sync();
                const live=await component.getAllPinsByPrimitiveId(primitiveId);
                checkPins(inst,live);
                ensure(live.find(p=>p.primitiveId===pin.primitiveId)?.noConnected,
                    "副本 NC 回读不符 "+c.ref+"."+pin.pinNumber);
            }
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
    elapsed("placementMs");
    if (mode==="place") {
        await sync();
        return {paused:true,timings,parts:placed.length};
    }
    const completedWires = new Set(existingWires.keys());
    for (const [i,group] of layout.wires.entries()) {
        const [x,y,u,v] = group[0];
        if (x===u && y===v) continue;
        await guard();
        const key = wireKey(group.flat(),layout.wireNets[i]);
        let wireId = existingWires.get(key);
        if (wireId===undefined) {
            try {
                const w = await wire.create(group,layout.wireNets[i] || undefined);
                wireId = w?.getState_PrimitiveId();
                ensure(wireId!=null,"未返回导线 ID");
            } catch (error) {
                // Lost acknowledgement: accept an exact readback only. Never issue a second create.
                await sync();
                await readPartial();
                await guard();
                ensure(instances.every(inst=>existingParts.get(inst)===inst.primitiveId) &&
                    existingWires.has(key) && existingWires.size===completedWires.size+1 &&
                    [...completedWires].every(k=>existingWires.has(k)),
                    "导线失败 "+i+"，回读不完整，停止写入。"+String(error).slice(0,160));
                wireId = existingWires.get(key);
                recoveredGroups.push(i);
            }
        }
        completedWires.add(key);
        if (layout.labelAt[i]) {
            const [x,y] = layout.labelAt[i];
            const attrs = await attributes.getAll(wireId);
            const a = attrs.find(a=>a.key==="Name" && a.value===layout.wireNets[i]);
            await guard();
            ensure(a && await attributes.modify(a.primitiveId,{x,y,valueVisible:true,rotation:0}),"标签失败 "+i);
        }
    }
    for (const t of layout.terminals) {
        await guard();
        const call = t.kind==="netport" ? "createNetPort" : "createNetFlag";
        const flag = await component[call](t.type,t.net,t.x,t.y,t.rotation || 0,!!t.mirror);
        ensure(flag,"端口失败 "+t.net);
        if (t.nameAt && t.kind==="netflag") {
            const [x,y,alignMode] = t.nameAt;
            const fid = flag.getState_PrimitiveId();
            // In 4.1.128 createNetFlag can reflect a horizontal rotation.
            // Check the placed flag, then use its state setter before labeling.
            if (t.rotation===90 || t.rotation===270) {
                const readFlag=async ()=>(await component.getAll("netflag")).find(f=>
                    f.primitiveId===fid && f.x===t.x && f.y===t.y && f.net===t.net);
                await sync();
                const placedFlag=await readFlag();
                ensure(placedFlag,"未找到水平电源符号 "+t.net);
                if (placedFlag.rotation!==t.rotation) {
                    await guard();
                    await placedFlag.setState_Rotation(t.rotation).done();
                    await sync();
                    ensure((await readFlag())?.rotation===t.rotation,"电源方向不符 "+t.net);
                }
            }
            const readName = async () => (await attributes.getAll(fid)).find(a=>a.key==="Name" && a.value===t.net);
            const matches = a=>a && a.x===x && a.y===y && a.alignMode===alignMode && !a.rotation && a.valueVisible;
            const a = await readName();
            ensure(a,"未找到电源网名 "+t.net);
            if (!matches(a)) {
                await guard();
                ensure(await attributes.modify(a.primitiveId,{x,y,alignMode,rotation:0,valueVisible:true}) &&
                       matches(await readName()),"电源网名位置不符 "+t.net);
            }
        }
    }
    for (const [x,y,w,h] of layout.frames || []) {
        await guard();
        ensure(await eda.sch_PrimitiveRectangle.create(x,y,w,h,0,0,"#252525","none",1),"分框失败");
    }
    for (const t of layout.texts) {
        await guard();
        const style=t.heading ? ["#252525",null,12,true] : [];
        ensure(await eda.sch_PrimitiveText.create(t.x,t.y,t.text,t.rotation || 0,...style),"文本失败");
    }
    await sync();
    elapsed("wiringMs");
    await inspect();
    ensure(await eda.sch_Document.save(),"保存失败");
    await sync();
}
const result = await inspect();
elapsed("checkAndSaveMs");
const file = await eda.sch_ManufactureData.getExportDocumentFile("schematic","PNG",
    {theme:"Black on White",lineWidth:"Always 1px"},"Current Schematic Page");
ensure(file,"整页导出失败");
const bytes = new Uint8Array(await file.arrayBuffer());
let binary = "";
for (let i=0;i<bytes.length;i+=8192) binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
await guard();
const boxes=layout.frames;
const region=boxes?.length ? [
    Math.min(...boxes.map(f=>f[0]))-8, Math.min(...boxes.map(f=>f[1]-f[3]))-8,
    Math.max(...boxes.map(f=>f[0]+f[2]))+8, Math.max(...boxes.map(f=>f[1]))+8
]:undefined;
const detail = await renderDetail({args:{project,page,refs,region,width:region?2200:1300,padding:22}});
elapsed("renderMs");
return {...result,png:btoa(binary),detail:detail.png,saved:writing,timings,recoveredGroups};

// Read only. Capture a complete single-module page or one framed module, keeping original geometry and native source.
let {refs, target, region, frame, listFrames} = __CLI__.args;
let {project, page} = __CLI__.args;
const current = () => eda.dmt_SelectControl.getCurrentDocumentInfo();
const editor = eda.dmt_EditorControl;
const before = await current();
const info = await eda.dmt_Project.getCurrentProjectInfo();
const sheets = await eda.dmt_Schematic.getAllSchematicsInfo();
if (target) {
    if (!target.project || info?.friendlyName !== target.project) throw Error("会话与目标工程不符");
    project = info.uuid;
    const matches = sheets.filter(s => s.parentProjectUuid === project &&
        s.parentBoardName === target.board && s.name === target.schematic)
        .flatMap(s => s.page.filter(p => p.name === target.page));
    if (matches.length !== 1) throw Error("无法唯一定位板、原理图和图页");
    page = matches[0].uuid;
}
const sheet = sheets
    .find(s => s.parentProjectUuid === project && s.page.some(p => p.uuid === page));
if (!project || info?.uuid !== project || !sheet) throw Error("请核对工程和图页");
if (frame != null && region) throw Error("按框采集时不另设预览区域");
const id = {projectId:project, schematicName:sheet.name, pageName:sheet.page.find(p => p.uuid === page).name};
const plain = obj => JSON.parse(JSON.stringify(obj));
function unwrap(r) {
    if (!r?.ok) throw Error(JSON.stringify(r?.error || "读取失败"));
    return r.value;
}
const rectBounds = r => ({minX:r.topLeftX, minY:r.topLeftY-r.height, maxX:r.topLeftX+r.width, maxY:r.topLeftY});
const inside = (b, x, y) => x >= b.minX && x <= b.maxX && y >= b.minY && y <= b.maxY;
const overlap = (a, b) => a.minX <= b.maxX && a.maxX >= b.minX && a.minY <= b.maxY && a.maxY >= b.minY;
const fullyInside = (a, b) => a.minX >= b.minX && a.maxX <= b.maxX && a.minY >= b.minY && a.maxY <= b.maxY;
// Clip each segment separately. The bounding box of an L-shaped route can
// overlap the selected frame even when all its segments stay outside.
function touchesFrame(line, b) {
    for (let i=0; i<line.length; i+=4) {
        let lo=0, hi=1;
        for (const [j,min,max] of [[i,b.minX,b.maxX],[i+1,b.minY,b.maxY]]) {
            const p=line[j], delta=line[j+2]-p;
            if (!delta) {
                if (p<min || p>max) { hi=-1; break; }
            } else {
                const a=(min-p)/delta, z=(max-p)/delta;
                lo=Math.max(lo,Math.min(a,z));
                hi=Math.min(hi,Math.max(a,z));
            }
        }
        if (lo<=hi) return true;
    }
    return false;
}

// Keep the native records verbatim, including wire segments and attributes.
// This is an excerpt, never a replacement page or an importable project.
function frameSource(source, roots, wires, pins) {
    const lines = source.split(/\r?\n/).filter(Boolean);
    const pinIds = new Set(Object.values(pins).flat().map(p=>p.pinId).filter(Boolean));
    const seen = new Set(), groups = new Set(), result = [];
    for (const line of lines) {
        const sep = line.indexOf("||");
        if (sep < 0) throw Error("无法识别本机图页源码格式");
        const head = JSON.parse(line.slice(0,sep));
        let keep = roots.has(head.id);
        if (keep) seen.add(head.id);
        if (head.type==="ATTR" || head.type==="LINE") {
            const data = JSON.parse(line.slice(sep+2).replace(/\|$/, ""));
            if (head.type==="LINE") {
                keep = roots.has(data.lineGroup);
                if (keep) groups.add(data.lineGroup);
            } else keep = roots.has(data.parentId) || pinIds.has(data.parentId);
        }
        if (keep) result.push(line);
    }
    if (seen.size!==roots.size || wires.some(w=>!groups.has(w.primitiveId)))
        throw Error("图框源码缺少图元或导线段，请核对编辑器版本及图页");
    return result.join("\n");
}
function wireBox(w) {
    const line = w.line;
    if (!line || !line.length || line.length % 4) throw Error("导线格式不匹配");
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (let i = 0; i < line.length; i += 2) {
        if (!Number.isFinite(line[i]) || !Number.isFinite(line[i+1])) throw Error("导线坐标无效");
        minX = Math.min(minX, line[i]); maxX = Math.max(maxX, line[i]);
        minY = Math.min(minY, line[i+1]); maxY = Math.max(maxY, line[i+1]);
    }
    return {minX, minY, maxX, maxY};
}
async function checkPage() {
    const doc = await current();
    if (doc?.uuid !== page || doc?.parentProjectUuid !== project) throw Error("活动图页发生变化");
}
try {
    if (before?.uuid !== page) {
        const tab = await editor.openDocument(page);
        if (!tab || !await editor.activateDocument(tab)) throw Error("无法打开目标页");
    }
    if (!await editor.waitForDocumentReady(page,30000)) throw Error("图页未就绪");
    unwrap(await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000}));
    await checkPage();
    const checkRefs = actual => {
        if (JSON.stringify([...actual].sort()) !== JSON.stringify([...refs].sort())) throw Error("位号不一致 " + [...actual].sort());
    };
    const allObjects = plain(await eda.sch_PrimitiveComponent.getAll()).filter(o=>o.componentType !== "sheet");
    const allParts = allObjects.filter(o => o.componentType === "part");
    const allRectangles = plain(await eda.sch_PrimitiveRectangle.getAll());
    const ordered = [...allRectangles].sort((a,b) => (b.topLeftY-a.topLeftY) || (a.topLeftX-b.topLeftX));
    const allTexts = plain(await eda.sch_PrimitiveText.getAll());
    if (listFrames) {
        await checkPage();
        return {target, frames:ordered.map((r,i)=>{
            const bounds=rectBounds(r);
            const inFrame=o=>inside(bounds,o.x,o.y);
            return {index:i+1, bounds, rotation:r.rotation, texts:allTexts.filter(inFrame).map(t=>t.content),
                refs:allParts.filter(inFrame).map(o=>o.designator).sort()};
        })};
    }
    let objects, parts, wires, texts, rectangles, scope = "page", frameInfo = null, frameBounds = null;
    if (frame !== undefined && frame !== null) {
        if (!Number.isInteger(frame) || frame < 1 || frame > ordered.length)
            throw Error("图框编号无效，请使用 1 到 " + ordered.length + " 之间的整数");
        const r = ordered[frame-1];
        if (r.rotation) throw Error("所选图框有旋转，无法自动界定模块边界");
        frameBounds = rectBounds(r);
        const framedParts = allParts.filter(p => inside(frameBounds, p.x, p.y));
        if (!framedParts.length) throw Error("所选图框内没有器件");
        if (ordered.some(other=>other!==r && !other.rotation &&
                framedParts.some(p=>inside(rectBounds(other),p.x,p.y))))
            throw Error("有器件同时位于多个图框内，请先核对归属");
        if (!refs?.length) refs = framedParts.map(p => p.designator);
        checkRefs(framedParts.map(p => p.designator));
        const allWires = plain(await eda.sch_PrimitiveWire.getAll());
        const boxedWires = allWires.map(w => ({wire:w, box:wireBox(w)}));
        const crossing = boxedWires.filter(({wire,box}) => overlap(box,frameBounds) &&
            !fullyInside(box,frameBounds) && touchesFrame(wire.line,frameBounds));
        if (crossing.length) throw Error("图框边界穿过导线，请调整图框：" + crossing.map(({wire}) => wire.primitiveId).join(","));
        objects = allObjects.filter(o => inside(frameBounds, o.x, o.y));
        parts = objects.filter(o => o.componentType === "part");
        checkRefs(parts.map(p => p.designator));
        wires = boxedWires.filter(({box}) => fullyInside(box,frameBounds)).map(({wire}) => wire);
        texts = allTexts.filter(t => inside(frameBounds,t.x,t.y));
        rectangles = [r];
        scope = "frame";
        frameInfo = {index:frame, total:ordered.length, bounds:frameBounds,
            pagePartCount:allParts.length, capturedPartCount:parts.length};
        // Leave room for the stroke but keep the neighbouring border out of the preview.
        let pad=2;
        for (const other of ordered.filter(o=>o!==r && !o.rotation)) {
            const a=rectBounds(other), b=frameBounds;
            const gap=Math.max(b.minX-a.maxX,a.minX-b.maxX,b.minY-a.maxY,a.minY-b.maxY);
            if (gap>=0) pad=Math.min(pad,gap/2);
        }
        region = {minX:frameBounds.minX-pad, minY:frameBounds.minY-pad,
                  maxX:frameBounds.maxX+pad, maxY:frameBounds.maxY+pad};
    } else {
        if (!refs?.length) throw Error("请提供 --refs；若按图框拓印，请用 --frame 指定图框编号");
        checkRefs(allParts.map(p => p.designator));
        objects = allObjects;
        parts = allParts;
        wires = plain(await eda.sch_PrimitiveWire.getAll());
        texts = allTexts;
        rectangles = allRectangles;
        if (!region) {
            if (rectangles.length !== 1 || rectangles[0].rotation)
                throw Error("自动取景需要一个未旋转的矩形外框；多图框页请用 --frame 指定图框编号");
            const {topLeftX:x,topLeftY:y,width,height} = rectangles[0];
            region = {minX:x-5, minY:y-height-5, maxX:x+width+5, maxY:y+5};
        }
        if (rectangles.length === 1 && !rectangles[0].rotation)
            frameInfo = {index:1, total:1, bounds:rectBounds(rectangles[0]), pagePartCount:allParts.length, capturedPartCount:parts.length};
    }
    const {minX,minY,maxX,maxY} = region;
    if (![minX,minY,maxX,maxY].every(Number.isFinite) || minX >= maxX || minY >= maxY ||
        (maxY-minY)/(maxX-minX) > 6000/1800) throw Error("预览范围无效或过高");
    if (objects.some(o => !inside(region, o.x, o.y)))
        throw Error("存在预览范围外的器件或特殊符号");
    const outsideWires = wires.filter(w => !fullyInside(wireBox(w), region));
    if (outsideWires.length) throw Error("预览范围未覆盖全部导线 " + outsideWires.map(w => w.primitiveId).join(","));
    const elements = unwrap(await eda.sch_Document.getElementsInRegion({...id,region}));
    const wanted = new Set([...objects, ...wires, ...texts, ...rectangles].map(o => o.primitiveId));
    const selectedElements = elements.filter(e => wanted.has(e.primitiveId) ||
        (e.type==="NetLabel" && wanted.has(e.parentId)));
    if (frameBounds && elements.some(e=>e.type==="Component" && !wanted.has(e.primitiveId)))
        throw Error("图框边缘与其他器件相交，请核对图框");
    checkRefs(selectedElements.filter(e => e.type === "Component").map(e => e.designator));
    const attrs = {}, pins = {};
    for (const {primitiveId} of [...objects,...wires]) {
        attrs[primitiveId] = plain(await eda.sch_PrimitiveAttribute.getAll(primitiveId));
    }
    for (const {primitiveId,designator} of parts) {
        pins[designator] = unwrap(await eda.sch_SourcePin.getGeometry({...id,primitiveId}));
        if (frameBounds && pins[designator].some(p=>!inside(frameBounds,p.x,p.y) ||
                (p.bodyBBox && !fullyInside(p.bodyBBox,frameBounds))))
            throw Error("器件本体或引脚越过图框 " + designator);
    }
    const board = Object.values(JSON.parse(await eda.sch_Netlist.getNetlist("JLCEDA")).components);
    const netlist = board.filter(c=>refs.includes(c.props.Designator));
    checkRefs(netlist.map(c => c.props.Designator));
    if (frameBounds) {
        for (const values of Object.values(attrs)) {
            if (values.some(a=>(a.valueVisible || a.keyVisible) && a.value && !inside(frameBounds,a.x,a.y)))
                throw Error("可见标注越过图框，请核对位号、网标和数值");
        }
        const outside = new Set(allParts.map(o=>o.designator).filter(ref=>!refs.includes(ref)));
        const nets = rows=>new Set(rows.flatMap(c=>Object.values(c.pinInfoMap).map(p=>p.net)).filter(Boolean));
        const otherNets = nets(board.filter(c=>outside.has(c.props.Designator)));
        frameInfo.sharedNets = [...nets(netlist)].filter(net=>otherNets.has(net)).sort();
    }
    await checkPage();
    let source = await eda.sys_FileManager.getDocumentSource();
    if (!source) throw Error("无法读取图页源码");
    if (frameBounds) source = frameSource(source,wanted,wires,pins);
    const file = unwrap(await eda.sch_Document.renderRegion({...id,region,width:1800,format:"png"}));
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i=0;i<bytes.length;i+=8192) binary += String.fromCharCode(...bytes.subarray(i,i+8192));
    await checkPage();
    return {format:1, editor:eda.sys_Environment.getEditorCurrentVersion(), scope, frame:frameInfo, sourceScope:scope,
        location:{...id, projectName:info.friendlyName, board:sheet.parentBoardName, schematicId:sheet.uuid, pageId:page},
        region, objects, wires, texts, rectangles, attrs, pins, elements:selectedElements, netlist, source, png:btoa(binary)};
} finally {
    if (before?.tabId && before.uuid !== page && (await current())?.uuid === page)
        await editor.activateDocument(before.tabId);
}

// Read only. Capture a single-module page, keeping original geometry and native source.
const {refs, target} = __CLI__.args;
let {project, page, region} = __CLI__.args;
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
if (!project || info?.uuid !== project || !sheet || !refs?.length) throw Error("请核对工程、图页和位号清单");
const id = {projectId:project, schematicName:sheet.name, pageName:sheet.page.find(p => p.uuid === page).name};
const plain = obj => JSON.parse(JSON.stringify(obj));
function unwrap(r) {
    if (!r?.ok) throw Error(JSON.stringify(r?.error || "读取失败"));
    return r.value;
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
    const objects = plain(await eda.sch_PrimitiveComponent.getAll()).filter(o=>o.componentType !== "sheet");
    const parts = objects.filter(o=>o.componentType === "part");
    const checkRefs = actual => {
        if (JSON.stringify(actual.sort()) !== JSON.stringify([...refs].sort())) throw Error("位号不一致 " + actual);
    };
    checkRefs(parts.map(p=>p.designator));
    const rectangles = plain(await eda.sch_PrimitiveRectangle.getAll());
    if (!region) {
        if (rectangles.length !== 1 || rectangles[0].rotation)
            throw Error("自动取景需要一个未旋转的矩形外框。请指定 --region 覆盖完整单模块页");
        const {topLeftX:x,topLeftY:y,width,height} = rectangles[0];
        region = {minX:x-5, minY:y-height-5, maxX:x+width+5, maxY:y+5};
    }
    const {minX,minY,maxX,maxY} = region;
    if (![minX,minY,maxX,maxY].every(Number.isFinite) || minX >= maxX || minY >= maxY ||
        (maxY-minY)/(maxX-minX) > 6000/1800) throw Error("预览范围无效或过高");
    if (objects.some(o=>o.x<minX || o.x>maxX || o.y<minY || o.y>maxY))
        throw Error("存在预览范围外的器件或特殊符号");
    const elements = unwrap(await eda.sch_Document.getElementsInRegion({...id,region}));
    checkRefs(elements.filter(e=>e.type==="Component").map(e=>e.designator));
    const wires = plain(await eda.sch_PrimitiveWire.getAll());
    const texts = plain(await eda.sch_PrimitiveText.getAll());
    const attrs = {}, pins = {};
    for (const {primitiveId} of [...objects,...wires]) {
        attrs[primitiveId] = plain(await eda.sch_PrimitiveAttribute.getAll(primitiveId));
    }
    for (const {primitiveId,designator} of parts) {
        pins[designator] = unwrap(await eda.sch_SourcePin.getGeometry({...id,primitiveId}));
    }
    const netlist = Object.values(JSON.parse(await eda.sch_Netlist.getNetlist("JLCEDA")).components)
        .filter(c=>refs.includes(c.props.Designator));
    checkRefs(netlist.map(c=>c.props.Designator));
    await checkPage();
    const source = await eda.sys_FileManager.getDocumentSource();
    if (!source) throw Error("无法读取图页源码");
    const file = unwrap(await eda.sch_Document.renderRegion({...id,region,width:1800,format:"png"}));
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i=0;i<bytes.length;i+=8192) binary += String.fromCharCode(...bytes.subarray(i,i+8192));
    await checkPage();
    return {format:1, editor:eda.sys_Environment.getEditorCurrentVersion(),
        location:{...id, projectName:info.friendlyName, board:sheet.parentBoardName, schematicId:sheet.uuid, pageId:page},
        region, objects, wires, texts, rectangles, attrs, pins, elements, netlist, source, png:btoa(binary)};
} finally {
    if (before?.tabId && before.uuid !== page && (await current())?.uuid === page)
        await editor.activateDocument(before.tabId);
}

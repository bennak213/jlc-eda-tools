// Read-only lceda-pro invoke body. All coordinates use schematic units (10 mil).
const {project, page, refs, region, width, padding} = __CLI__.args;
const requireOk = r => {
    if (!r?.ok) throw Error(JSON.stringify(r?.error || "画布未就绪"));
    return r.value;
};
async function guard(stage) {
    const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (!project || !page || doc?.parentProjectUuid !== project || doc?.uuid !== page)
        throw Error(stage + "时当前工程或图页与目标不符，请核对活动图页");
}
await guard("启动");
requireOk(await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000}));
await guard("等待同步后");
const sheets = await eda.dmt_Schematic.getAllSchematicsInfo();
const sheet = sheets.find(s => s.parentProjectUuid === project && s.page.some(p => p.uuid === page));
if (!sheet) throw Error("无法确认图页所属原理图");
const id = {projectId:project, schematicName:sheet.name, pageName:sheet.page.find(p => p.uuid === page).name};
const area = (minX,minY,maxX,maxY) => ({minX,minY,maxX,maxY});
let bounds = area(Infinity,Infinity,-Infinity,-Infinity);
function point(x,y,dx=0,dy=0) {
    if (!Number.isFinite(x) || !Number.isFinite(y)) return;
    bounds.minX = Math.min(bounds.minX,x-dx);
    bounds.minY = Math.min(bounds.minY,y-dy);
    bounds.maxX = Math.max(bounds.maxX,x+dx);
    bounds.maxY = Math.max(bounds.maxY,y+dy);
}
function label(p,text) {
    // Attribute positions may be left-, right- or centre-aligned.
    const size = Math.max(p.fontSize || 0, 8);
    const span = [...String(text || "")].reduce((n,c) => n + (/[^\x00-\x7f]/.test(c) ? 1 : 0.68),0)*size;
    const vertical = Math.abs(p.rotation || 0)%180 === 90;
    point(p.x,p.y,vertical ? size : span,vertical ? span : size);
}
const padded = () => area(Math.floor(bounds.minX-padding),Math.floor(bounds.minY-padding),
                          Math.ceil(bounds.maxX+padding),Math.ceil(bounds.maxY+padding));
const read = async box => requireOk(await eda.sch_Document.getElementsInRegion({...id,region:box}));
const selected = new Set((refs || []).map(r => r.toUpperCase()));
const pins = new Set(), ends = new Set(), groups = new Set();
const key = (x,y) => x + "," + y;
let box;
if (region) {
    if (region.length !== 4 || !region.every(Number.isFinite) ||
        region[0]>=region[2] || region[1]>=region[3]) throw Error("无效区域");
    box = area(...region);
} else {
    if (!selected.size) throw Error("需要指定模块位号或区域");
    const objects = await eda.sch_PrimitiveComponent.getAll();
    const parts = objects.filter(o=>o.componentType === "part");
    const matches = parts.filter(p=>selected.has(p.designator.toUpperCase()));
    const missing = [...selected].filter(r=>!matches.some(p=>p.designator.toUpperCase()===r));
    if (missing.length) throw Error("未找到位号 " + missing.join(", "));
    // Use the actual instance pins, including every matching subpart.
    for (const p of matches) {
        point(p.x,p.y,12,12);
        const actual = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(p.primitiveId);
        if (!actual.length) throw Error("无法读取引脚 " + p.designator);
        for (const pin of actual) {
            point(pin.x,pin.y,10,10);
            pins.add(key(pin.x,pin.y));
        }
        const attrs = await eda.sch_PrimitiveAttribute.getAll(p.primitiveId);
        for (const attr of attrs.filter(a=>a.valueVisible || a.keyVisible)) {
            const raw = String(attr.value ?? "");
            const value = raw.replace(/=\{([^}]+)\}/g,(_,name)=>
                attrs.find(a=>a.key===name)?.value ?? p.manufacturerId ?? name);
            label(attr,(attr.keyVisible ? attr.key+" " : "") + (attr.valueVisible ? value : ""));
        }
    }
    // Use connected wire groups, never the net name alone (GND can span a whole board).
    for (const wire of await eda.sch_PrimitiveWire.getAll()) {
        const line = wire.line;
        if (line.length % 2) throw Error("未知导线格式");
        const points = [];
        for (let i=0;i<line.length;i+=2) points.push([line[i],line[i+1]]);
        if (!points.some(([x,y])=>pins.has(key(x,y)))) continue;
        groups.add(wire.primitiveId);
        for (const [x,y] of points) {
            point(x,y);
            ends.add(key(x,y));
        }
    }
    for (const flag of objects.filter(o=>["netflag","netport"].includes(o.componentType))) {
        const k = key(flag.x,flag.y);
        if (pins.has(k) || ends.has(k)) {
            // A net port's text starts beyond the arrow, away from the wire anchor.
            const margin = flag.componentType==="netport" ? 54 + 6*String(flag.net || flag.name || "").length : 24;
            point(flag.x,flag.y,margin,24);
            label(flag,flag.net);
        }
    }
    const nearby = await read(padded());
    for (const e of nearby) {
        if (e.type === "NetLabel" && groups.has(e.parentId)) label(e,e.text || e.net);
    }
    const vicinity = padded();
    for (const text of await eda.sch_PrimitiveText.getAll()) {
        if (text.x>=vicinity.minX && text.x<=vicinity.maxX &&
            text.y>=vicinity.minY && text.y<=vicinity.maxY) label(text,text.content);
    }
    box = padded();
}
const height = width*(box.maxY-box.minY)/(box.maxX-box.minX);
if (!(height>0 && height<=6000 && width>=320 && width<=2400))
    throw Error("范围过大或无效，请用 --region 分块");
const elements = await read(box);
const visible = new Set(elements.filter(e=>e.designator).map(e=>e.designator.toUpperCase()));
if ([...selected].some(ref=>!visible.has(ref))) throw Error("区域回读缺少目标器件");
await guard("渲染前");
const file = requireOk(await eda.sch_Document.renderRegion({...id,region:box,width,format:"png"}));
const bytes = new Uint8Array(await file.arrayBuffer());
let binary = "";
for (let i=0;i<bytes.length;i+=8192) binary += String.fromCharCode(...bytes.subarray(i,i+8192));
await guard("渲染后");
return {pageName:id.pageName,region:box,visible:[...visible],elements:elements.length,png:btoa(binary)};

// Read-only lceda-pro invoke --code-file. Use on a single, isolated module sheet.
const {page, project, anchor, ports} = __CLI__.args;
const cur = await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (!page || !project || cur.uuid !== page || cur.parentProjectUuid !== project) throw Error("图页不匹配");
const ready = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
if (!ready.ok) throw Error("原理图尚未同步");
const sheets = await eda.dmt_Schematic.getAllSchematicsInfo();
const sch = sheets.find(s => s.page.some(p => p.uuid === page));
const ident = {projectId:project, schematicName:sch.name, pageName:sch.page.find(p=>p.uuid===page).name};
const plain = x => JSON.parse(JSON.stringify(x));
const objects = plain(await eda.sch_PrimitiveComponent.getAll());
if (objects.some(o => !["sheet","part","netflag","netport"].includes(o.componentType))) throw Error("不支持的图元");
const parts = objects.filter(o => o.componentType === "part");
const origin = parts.find(o => o.designator === anchor);
if (!origin) throw Error("未找到基准器件");
const xy = a => ({x:a.x-origin.x, y:a.y-origin.y, rotation:a.rotation || 0});
const components = [];
for (const p of parts) {
    const attrs = plain(await eda.sch_PrimitiveAttribute.getAll(p.primitiveId));
    const g = await eda.sch_SourcePin.getGeometry({...ident,primitiveId:p.primitiveId});
    if (!g.ok) throw Error(JSON.stringify(g.error));
    components.push({...xy(p), ref:p.designator, name:p.component.name, lcsc:p.supplierId,
        footprint:p.footprint.name, mirror:p.mirror, symbol:p.symbol.name,
        pins:g.value.map(pin=>({...xy(pin), number:pin.pinNumber, name:pin.pinName})),
        attributes:attrs.filter(a=>["Name","Designator","Value"].includes(a.key) || a.valueVisible)
             .map(a=>({...xy(a),key:a.key, valueVisible:!!a.valueVisible,keyVisible:!!a.keyVisible}))});
}
const nets = {};
const pageRefs = new Set(parts.map(p => p.designator));
for (const c of Object.values(JSON.parse(await eda.sch_Netlist.getNetlist("JLCEDA")).components)) {
    if (!pageRefs.has(c.props.Designator)) continue;
    for (const p of Object.values(c.pinInfoMap)) {
        if (!p.net) throw Error("未连接引脚");
        (nets[p.net] ??= []).push(c.props.Designator+"."+p.number);
    }
}
const rawWires = plain(await eda.sch_PrimitiveWire.getAll());
const wires = rawWires.map(w => {
    if (w.line.length % 4) throw Error("未知线型，需另行核对");
    const segs = [];
    for (let i=0; i<w.line.length; i+=4) {
        segs.push(w.line.slice(i,i+4).map((v,j)=>v-(j%2?origin.y:origin.x)));
    }
    return segs;
});
const wireNets = rawWires.map(w => w.net || "");
const terminals = objects.filter(p=>["netflag","netport"].includes(p.componentType))
    .map(p=>({...xy(p),net:p.net,kind:p.componentType,type:ports[p.net],mirror:p.mirror}));
if (terminals.some(t=>!t.type)) throw Error("端口类型未声明");
const texts = plain(await eda.sch_PrimitiveText.getAll()).map(t=>({...xy(t),text:t.content}));
const drc = (await eda.sch_Drc.check(true,false,true))
    .filter(d => d.primitives?.some(p => p.sheet === page))
    .map(d=>({type:d.type, rule:d.rule}));
return {format:1,editor:eda.sys_Environment.getEditorCurrentVersion(),anchor,components,terminals,wires,wireNets,texts,nets,drc};

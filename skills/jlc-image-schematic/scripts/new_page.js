// Inspection ends before the create branch. Only a verified draw may enter it.
const {project,projectName,newPageParent,pageName,mode} = __CLI__.args;
const P=eda.dmt_Project, S=eda.dmt_Schematic, E=eda.dmt_EditorControl;
async function target() {
    const current=await P.getCurrentProjectInfo();
    if (!project || current?.uuid!==project || current.friendlyName!==projectName)
        throw Error("活动工程不匹配");
    const sheets=(await S.getAllSchematicsInfo()).filter(s=>s.parentProjectUuid===project);
    const found=sheets.filter(s=>s.name===newPageParent);
    if (!newPageParent || found.length!==1 || !pageName) throw Error("目标原理图不唯一或页名为空");
    return {sheet:found[0],pages:sheets.flatMap(s=>s.page)};
}
const {sheet,pages}=await target();
if (pages.some(p=>p.name===pageName)) throw Error("已有同名图页，请只读核对");
const {refs,nets,shared}=__CLI__.args;
const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (sheet.page.length && (doc?.parentProjectUuid!==project || !sheet.page.some(p=>p.uuid===doc.uuid)))
    throw Error("请先只读打开目标原理图中已有的图页，以核对位号和独立网名");
const raw=sheet.page.length ? await eda.sch_Netlist.getNetlist("JLCEDA") : null;
if (sheet.page.length && !raw) throw Error("当前文档未返回网表，尚未创建图页");
const board=raw ? Object.values(JSON.parse(raw).components) : [];
const used=new Set(board.map(c=>c.props.Designator.toUpperCase()));
if (sheet.page.length) {
    for (const c of await eda.sch_PrimitiveComponent.getAll("part",true)) {
        if (c.designator) used.add(c.designator.toUpperCase());
    }
    const active=await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (active?.uuid!==doc.uuid || active.parentProjectUuid!==project)
        throw Error("检查期间活动图页改变，未创建图页");
}
const named=new Set(board.flatMap(c=>Object.values(c.pinInfoMap).map(p=>p.net)));
if (mode==="inspect") {
    if ((await target()).sheet.uuid!==sheet.uuid) throw Error("原理图已改变");
    return {used:[...used],named:[...named].filter(n=>n && !/^\$\d+N\d+$/.test(n)),schematic:sheet.name};
}
if (mode!=="create") throw Error("未知操作，未创建图页");
if (refs.some(r=>used.has(r.toUpperCase())) || nets.some(n=>named.has(n) && !shared.includes(n)))
    throw Error("跨页位号或独立网名冲突，请先核对");
if ((await target()).sheet.uuid!==sheet.uuid) throw Error("原理图已改变");
const page=await S.createSchematicPage(sheet.uuid);
if (!page || pages.some(p=>p.uuid===page) || !await P.waitForReady(project,15000))
    throw Error("新图页 ID 或工程状态待核对");
async function verifiedPage() {
    const now=await target();
    const p=now.sheet.page.find(p=>p.uuid===page);
    if (now.sheet.uuid!==sheet.uuid || !p || p.parentSchematicUuid!==sheet.uuid ||
        now.pages.some(o=>o.name===pageName && o.uuid!==page))
        throw Error("图页所属或名称冲突，请只读核对");
    return p;
}
await verifiedPage();
const tab=await E.openDocument(page);
if (!tab || !await E.waitForDocumentReady(tab,30000) || !await E.activateDocument(tab))
    throw Error("新页未就绪或无法激活，请核对实际图页");
const active=await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (active?.uuid!==page || active.parentProjectUuid!==project) throw Error("活动图页不匹配");
if ((await verifiedPage()).name!==pageName) {
    const ok=await S.modifySchematicPageName(page,pageName);
    // The tree may still show the temporary page name after a successful response.
    for (let i=0;i<12;i++) {
        if (!await P.waitForReady(project,15000)) break;
        if ((await verifiedPage()).name===pageName) return {project,page};
        if (!ok) break;
        await E.waitForDocumentReady(page,2000);
    }
    throw Error("新页名称待回读，禁止重复创建。请核对 UUID "+page);
}
return {project,page};

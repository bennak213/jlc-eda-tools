const project=await eda.dmt_Project.getCurrentProjectInfo();
const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
const sheets=(await eda.dmt_Schematic.getAllSchematicsInfo()).filter(
 s=>s.parentProjectUuid===project.uuid && s.page.some(p=>p.uuid===doc?.uuid));
if(sheets.length!==1 || doc.parentProjectUuid!==project.uuid)
 throw Error("请在所选嘉立创窗口打开目标空白原理图页");
const sheet=sheets[0],page=await eda.dmt_Schematic.getSchematicPageInfo(doc.uuid);
const data=page.titleBlockData, width=Number(data?.Width?.value),height=Number(data?.Height?.value);
if(!Number.isFinite(width)||!Number.isFinite(height))throw Error("无法确定图纸尺寸");
return {project:project.uuid,projectName:project.friendlyName,board:sheet.parentBoardName,
 sheet:sheet.uuid,schematic:sheet.name,page:doc.uuid,pageName:page.name,width,height,
 titlePosition:String(data?.["Title Block Position"]?.value)};

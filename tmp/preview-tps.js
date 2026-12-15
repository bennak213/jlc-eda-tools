const tab=await eda.dmt_EditorControl.openDocument('a372c5986a443a69');
await eda.dmt_EditorControl.activateDocument(tab);
await eda.dmt_EditorControl.waitForDocumentReady(tab,30000);
const file=await eda.sch_ManufactureData.getExportDocumentFile('tps54560-p2','PNG',{theme:'Black on White',lineWidth:'Always 1px'},'Current Schematic Page');
if(!file)throw Error('PNG export returned no file');
const dest='C:/Users/Administrator/Documents/LCEDA-Pro/projects/tps54560-p2.png';
if(!await eda.sys_FileSystem.saveFileToFileSystem(dest,file))throw Error('PNG save refused');
return {name:file.name,size:file.size,path:dest};

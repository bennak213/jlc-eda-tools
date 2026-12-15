const tab=await eda.dmt_EditorControl.openDocument('a372c5986a443a69');
await eda.dmt_EditorControl.activateDocument(tab);
await eda.dmt_EditorControl.waitForDocumentReady(tab,30000);
return {project:await eda.dmt_Project.getCurrentProjectInfo(),document:await eda.dmt_SelectControl.getCurrentDocumentInfo(),parts:(await eda.sch_PrimitiveComponent.getAll('part')).map(p=>({ref:p.designator,id:p.primitiveId||p.id,x:p.x,y:p.y,rotation:p.rotation})),paths:await eda.sys_FileSystem.getProjectsPaths()};

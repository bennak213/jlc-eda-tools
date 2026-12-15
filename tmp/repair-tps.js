const id={projectId:'04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f',schematicName:'Schematic1',pageName:'P2'};
const tab=await eda.dmt_EditorControl.openDocument('a372c5986a443a69');
await eda.dmt_EditorControl.activateDocument(tab);
await eda.dmt_EditorControl.waitForDocumentReady(tab,30000);
const list=[['R10','622b50e314a0e88d','C25803'],['R11','b66ea899ebfe4615','C15402'],['C8','2f26ab3df781bacc','C1591'],['D3','715f8e1c1acac283','C3018534']];
const out=[];
for(const [ref,primitiveId,lcsc] of list){
 const d=(await eda.lib_Device.search(lcsc,undefined,undefined,undefined,15,1)).find(x=>x.supplierId===lcsc);
 if(!d)throw Error('missing library part '+lcsc);
 const r=await eda.sch_SourcePrimitiveComponent.replace({...id,primitiveId,libraryUuid:d.libraryUuid,name:d.name});
 out.push({ref,ok:r.ok,error:r.error});
 if(!r.ok)break;
}
await eda.sch_SourceDocument.waitForPersistReady({projectId:id.projectId});
await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
return out;

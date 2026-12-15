const id={projectId:'04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f',schematicName:'Schematic1',pageName:'P2'};
const tab=await eda.dmt_EditorControl.openDocument('a372c5986a443a69');
await eda.dmt_EditorControl.activateDocument(tab);
await eda.dmt_EditorControl.waitForDocumentReady(tab,30000);
const moves=[['R10','622b50e314a0e88d',450,520],['R11','b66ea899ebfe4615',530,580],['C8','2f26ab3df781bacc',620,580],['D3','715f8e1c1acac283',745,360]];
for(const [ref,primitiveId,x,y] of moves){
 const r=await eda.sch_SourcePrimitiveComponent.update({...id,primitiveId,x,y});
 if(!r.ok)throw Error('move '+ref+' '+JSON.stringify(r.error));
}
await eda.sch_SourceDocument.waitForPersistReady({projectId:id.projectId});
await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
const dnp=[['C10','3043478a079152d7'],['C16','2564e7ca600a636f'],['C17','28a4334c24f9403f']];
const out=[];
for(const [ref,primitiveId] of dnp){
 await eda.sch_PrimitiveComponent.modify(primitiveId,{addIntoBom:false,addIntoPcb:true});
 const p=await eda.sch_PrimitiveComponent.get(primitiveId);
 out.push([ref,p.getState_AddIntoBom(),p.getState_AddIntoPcb()]);
}
return {dnp:out,moves:await Promise.all(moves.map(async ([ref,primitiveId])=>({ref,pins:(await eda.sch_SourcePin.getGeometry({...id,primitiveId})).value.map(p=>[p.pinNumber,p.x,p.y])})))};

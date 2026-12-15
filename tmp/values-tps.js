const id={projectId:'04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f',schematicName:'Schematic1',pageName:'P2'};
const list=[['R10','622b50e314a0e88d'],['C12','a85825551b96bff3'],['C13','a14018b1a9f2a78e'],['C14','4c0359db6a5b611d'],['C15','5e5fa04db38841f1']];
const out=[];
for(const [ref,primitiveId] of list){
 const r=await eda.sch_SourcePrimitiveComponent.updateAttribute({...id,primitiveId,key:'Value',valueVisible:true,keyVisible:false});
 out.push([ref,r]);
}
await eda.sch_SourceDocument.waitForPersistReady({projectId:id.projectId});
await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
return out;

const id={projectId:'04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f',schematicName:'Schematic1',pageName:'P2'};
const moved=await eda.sch_SourcePrimitiveComponent.updateAttribute({...id,primitiveId:'622b50e314a0e88d',key:'Value',x:410,y:490});
if(!moved.ok)throw Error('R10 label '+JSON.stringify(moved.error));
const lines=[
 {text:'TPS54560DDAR-JSM | 24V typ (20-28V) -> 5V / 5A | 300kHz',x:120,y:650},
 {text:'NC / DNP: C10, C16, C17 (PCB footprints retained; excluded from assembly BOM)',x:120,y:230}
];
const out=[];
for(const p of lines){const r=await eda.sch_SourcePrimitiveText.add({...id,...p});if(!r.ok)throw Error(JSON.stringify(r.error));out.push(r.value.primitiveId)}
await eda.sch_SourceDocument.waitForPersistReady({projectId:id.projectId});
await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
return out;

const id={projectId:'04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f',schematicName:'Schematic1',pageName:'P2'};
const out=[];
for(const [ref,primitiveId] of [['R10','622b50e314a0e88d'],['C12','a85825551b96bff3'],['C11','74029691d092d124']]){
 const r=await eda.sch_SourcePrimitiveComponent.get({...id,primitiveId});
 out.push({ref,result:r});
}
return out;

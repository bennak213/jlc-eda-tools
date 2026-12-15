const id={projectId:'04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f',schematicName:'Schematic1',pageName:'P2'};
const parts=[['R10','622b50e314a0e88d'],['C12','a85825551b96bff3'],['C13','a14018b1a9f2a78e'],['C14','4c0359db6a5b611d'],['C15','5e5fa04db38841f1']];
const reserved=new Set(['Symbol','SymbolName','Device','DeviceName','Devices','Footprint','FootprintName','Footprints','Unique ID']);
const changed=[];
for(const [ref,primitiveId] of parts){
  const current=await eda.sch_SourcePrimitiveComponent.get({...id,primitiveId});
  if(!current.ok||current.value.designator!==ref)throw Error('read '+ref+' '+JSON.stringify(current));
  const old=current.value.properties;
  const found=(await eda.lib_Device.search(old['Supplier Part'],undefined,undefined,undefined,15,1)).find(x=>x.supplierId===old['Supplier Part']);
  if(!found)throw Error('library item missing '+ref);
  const canonical=found.otherProperty?.Name;
  if(canonical!=='={Value}')throw Error('unexpected library Name '+ref+' '+canonical);
  const properties=Object.fromEntries(Object.entries(old).filter(([key])=>!reserved.has(key)));
  properties.Name=canonical;
  const result=await eda.sch_SourcePrimitiveComponent.update({...id,primitiveId,properties});
  if(!result.ok)throw Error('update '+ref+' '+JSON.stringify(result.error));
  changed.push({ref,from:old.Name,to:canonical});
}
const persist=await eda.sch_SourceDocument.waitForPersistReady({projectId:id.projectId});
if(persist?.ok===false)throw Error('persist '+JSON.stringify(persist));
const consistent=await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
if(consistent?.ok===false)throw Error('consistent '+JSON.stringify(consistent));
const drc=await eda.sch_Drc.check(true,false,true);
return {changed,drc:drc.map(x=>({type:x.type,rule:x.rule,items:x.primitives?.map(p=>({name:p.name,sheet:p.sheet}))}))};

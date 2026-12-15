const id={projectId:'04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f',schematicName:'Schematic1',pageName:'P2'};
const page='a372c5986a443a69';
const tab=await eda.dmt_EditorControl.openDocument(page);
if(!await eda.dmt_EditorControl.activateDocument(tab)||!await eda.dmt_EditorControl.waitForDocumentReady(tab,30000))throw Error('P2 unavailable');
if((await eda.sch_PrimitiveComponent.getAll('part')).map(p=>p.designator).join()!=='U1')throw Error('P2 changed');
const renamed=await eda.sch_SourcePrimitiveComponent.update({...id,primitiveId:'b7a2db61f2382211',designator:'U2'});
if(!renamed.ok)throw Error('rename U1 '+JSON.stringify(renamed.error));
const parts=[
  ['R5','C23196',1090,390,90],['R12','C22843',1090,330,90],['R6','C25804',1090,250,90],
  ['R7','C31850',650,275,90],['R8','C23137',470,355,90],['R9','C25811',425,355,90],
  ['R10','C25803',425,520,90],['R11','C15402',515,540,0],
  ['C3','C48970891',120,520,270],['C4','C106051',190,520,90],['C5','C106051',260,520,90],
  ['C6','C106051',330,520,90],['C7','C77456',390,520,90],['C8','C1591',595,540,0],
  ['C9','C123518',650,350,0],['C10','C1591',720,275,90],['C11','C1591',800,395,90],
  ['C12','C7419439',855,395,90],['C13','C7419439',910,395,90],['C14','C7419439',965,395,90],
  ['C15','C7419439',1020,395,90],['C16','C1591',880,270,90],['C17','C1591',970,270,90],
  ['L1','C51905202',750,460,0],['D3','C3018534',700,360,0]
];
const out=[];
for(const [ref,lcsc,x,y,rotation] of parts){
 const d=(await eda.lib_Device.search(lcsc,undefined,undefined,undefined,15,1)).find(x=>x.supplierId===lcsc);
 if(!d)throw Error('LCSC missing '+lcsc);
 const r=await eda.sch_SourcePrimitiveComponent.add({...id,libraryUuid:d.libraryUuid,name:d.name,designator:ref,x,y,rotation});
 if(!r.ok)throw Error('place '+ref+' '+JSON.stringify(r.error));
 const g=await eda.sch_SourcePin.getGeometry({...id,primitiveId:r.value.primitiveId});
 if(!g.ok)throw Error('pins '+ref+' '+JSON.stringify(g.error));
 out.push({ref,lcsc,id:r.value.primitiveId,pins:g.value.map(p=>[p.pinNumber,p.x,p.y])});
}
const w=await eda.sch_SourceDocument.waitForPersistReady({projectId:id.projectId});
const ready=await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
if(!w.ok||!ready.ok)throw Error('sync failed');
return out;

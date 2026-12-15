const page='a372c5986a443a69';
const tab=await eda.dmt_EditorControl.openDocument(page);
await eda.dmt_EditorControl.activateDocument(tab);
await eda.dmt_EditorControl.waitForDocumentReady(tab,30000);
const wires=await eda.sch_PrimitiveWire.getAll();
const clear=new Set(['EN','RT_CLK','BOOT','BOOT_RC','SW','FB_TOP','COMP_RC']);
const found=new Map();
for(const w of wires){
  if(!clear.has(w.net))continue;
  if(found.has(w.net))throw Error('duplicate wire group '+w.net);
  found.set(w.net,w.primitiveId);
}
for(const name of clear)if(!found.has(name))throw Error('missing wire group '+name);
const result=[];
for(const [name,primitiveId] of found){
  const options={net:''};
  if(name==='EN') options.line=[
    [450,440,500,440],
    [450,500,450,440],
    [425,440,450,440],
    [425,375,425,440]
  ];
  const updated=await eda.sch_PrimitiveWire.modify(primitiveId,options);
  if(!updated)throw Error('failed wire '+name);
  result.push({name,primitiveId,newNet:updated.getState_Net()});
}
await eda.sch_SourceDocument.waitForPersistReady({projectId:'04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f'});
await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
const drc=(await eda.sch_Drc.check(true,false,true)).filter(x=>x.primitives?.some(p=>p.sheet===page));
return {result,drc:drc.map(x=>({type:x.type,rule:x.rule}))};

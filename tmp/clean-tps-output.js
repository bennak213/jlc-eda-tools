const id={projectId:'04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f',schematicName:'Schematic1',pageName:'P2'};
const tab=await eda.dmt_EditorControl.openDocument('a372c5986a443a69');
await eda.dmt_EditorControl.activateDocument(tab);
await eda.dmt_EditorControl.waitForDocumentReady(tab,30000);
const moves=[
  ['C16','2564e7ca600a636f',850,600],
  ['C17','28a4334c24f9403f',950,600],
  ['C16-GND','586c239b9e2e73d9',850,550]
];
for(const [name,primitiveId,x,y] of moves){
  const result=await eda.sch_SourcePrimitiveComponent.update({...id,primitiveId,x,y});
  if(!result.ok)throw Error('move '+name+' '+JSON.stringify(result.error));
}
const wires=[
  ['C16-VOUT','3a4f5cb0c928ba17',[[850,620,850,650]],''],
  ['C16-GND','ced28baef25b50bc',[[850,580,850,550]],undefined],
  ['C17-VOUT','4f80394d5681986c',[[950,620,950,650]],''],
  ['C17-FB','212d5e0b26346848',[[950,580,950,550]],'FB']
];
for(const [name,primitiveId,line,net] of wires){
  const options={line};
  if(net!==undefined)options.net=net;
  const result=await eda.sch_PrimitiveWire.modify(primitiveId,options);
  if(!result)throw Error('wire '+name);
}
const bus=await eda.sch_PrimitiveWire.modify('661c6e8a0218424b',{net:''});
if(!bus)throw Error('VOUT bus');
const flags=[];
for(const [x,y] of [[1100,460],[850,650],[950,650]]){
  const result=await eda.sch_SourcePrimitiveComponent.addNetFlag({...id,type:'Power',net:'VOUT_5V',x,y});
  if(!result.ok)throw Error('VOUT flag '+x+','+y+' '+JSON.stringify(result.error));
  flags.push({x,y,id:result.value.primitiveId});
}
const persist=await eda.sch_SourceDocument.waitForPersistReady({projectId:id.projectId});
if(persist?.ok===false)throw Error('persist '+JSON.stringify(persist));
const consistent=await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
if(consistent?.ok===false)throw Error('consistent '+JSON.stringify(consistent));
const drc=(await eda.sch_Drc.check(true,false,true)).filter(x=>x.primitives?.some(p=>p.sheet==='a372c5986a443a69'));
const n=JSON.parse(await eda.sch_Netlist.getNetlist('JLCEDA'));
return {moves,flags,drc:drc.map(x=>({type:x.type,rule:x.rule})),parts:Object.values(n.components).filter(c=>['C16','C17','R5','R6','U2'].includes(c.props.Designator)).map(c=>({ref:c.props.Designator,pins:Object.values(c.pinInfoMap).map(p=>[p.number,p.net])}))};

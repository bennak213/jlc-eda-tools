const projectId='04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f';
const tab=await eda.dmt_EditorControl.openDocument('a372c5986a443a69');
await eda.dmt_EditorControl.activateDocument(tab);
await eda.dmt_EditorControl.waitForDocumentReady(tab,30000);
await eda.sch_SourceDocument.waitForPersistReady({projectId});
await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
const n=JSON.parse(await eda.sch_Netlist.getNetlist('JLCEDA'));
const refs=['U2',...Array.from({length:8},(_,i)=>`R${i+5}`),...Array.from({length:15},(_,i)=>`C${i+3}`),'D3','L1'];
const all=Object.values(n.components);
const parts=refs.map(ref=>{const p=all.filter(x=>x.props.Designator===ref);if(p.length!==1)throw Error(`${ref}: found ${p.length}`);return p[0]});
const exp={
 U2:{1:'BOOT',2:'VIN_24V',3:'EN',4:'RT_CLK',5:'FB',6:'COMP',7:'GND',8:'SW',9:'GND'},
 R5:{1:'FB_TOP',2:'VOUT_5V'},R12:{1:'FB',2:'FB_TOP'},R6:{1:'GND',2:'FB'},
 R7:{1:'GND',2:'COMP_RC'},R8:{1:'GND',2:'RT_CLK'},R9:{1:'GND',2:'EN'},
 R10:{1:'EN',2:'VIN_24V'},R11:{1:'BOOT',2:'BOOT_RC'},
 C3:{1:'VIN_24V',2:'GND'},C4:{1:'GND',2:'VIN_24V'},C5:{1:'GND',2:'VIN_24V'},
 C6:{1:'GND',2:'VIN_24V'},C7:{1:'GND',2:'VIN_24V'},C8:{1:'BOOT_RC',2:'SW'},
 C9:{1:'COMP_RC',2:'COMP'},C10:{1:'GND',2:'COMP'},
 C11:{1:'GND',2:'VOUT_5V'},C12:{1:'GND',2:'VOUT_5V'},C13:{1:'GND',2:'VOUT_5V'},
 C14:{1:'GND',2:'VOUT_5V'},C15:{1:'GND',2:'VOUT_5V'},C16:{1:'GND',2:'VOUT_5V'},
 C17:{1:'FB',2:'VOUT_5V'},D3:{1:'GND',2:'SW',3:'GND'},L1:{1:'SW',2:'VOUT_5V'}
};
const expectedGroups={};
for(const [ref,pins] of Object.entries(exp))for(const [pin,net] of Object.entries(pins))(expectedGroups[net]??=[]).push(ref+'.'+pin);
const actualGroups={};
for(const p of parts){
 const ref=p.props.Designator;
 if(!p.props.Device||!p.props.Footprint||!p.props['Supplier Part'])throw Error(`${ref}: incomplete part binding`);
 const actual=Object.fromEntries(Object.values(p.pinInfoMap).map(x=>[x.number,x.net]));
 if(Object.keys(actual).length!==Object.keys(exp[ref]).length)throw Error(`${ref}: pin count mismatch`);
 for(const [pin,net] of Object.entries(actual))(actualGroups[net]??=[]).push(ref+'.'+pin);
 const dnp=['C10','C16','C17'].includes(ref);
 if((p.props['Add into BOM']==='no')!==dnp)throw Error(`${ref}: assembly flag mismatch`);
 if(p.props['Convert to PCB']!=='yes')throw Error(`${ref}: PCB footprint disabled`);
}
const signatures=groups=>Object.values(groups).map(pins=>pins.sort().join('|')).sort();
if(JSON.stringify(signatures(actualGroups))!==JSON.stringify(signatures(expectedGroups)))throw Error('P2 pin connectivity differs from reference');
for(const net of ['VIN_24V','VOUT_5V','GND']){
 if((actualGroups[net]||[]).sort().join('|')!==(expectedGroups[net]||[]).sort().join('|'))throw Error('P2 external net mismatch '+net);
}
const drc=await eda.sch_Drc.check(true,false,true);
const pageDrc=drc.filter(x=>x.primitives?.some(y=>y.sheet==='a372c5986a443a69'));
if(pageDrc.length)throw Error('P2 DRC findings '+JSON.stringify(pageDrc));
const rows=parts.map(p=>({ref:p.props.Designator,lcsc:p.props['Supplier Part'],mpn:p.props['Manufacturer Part']||'',manufacturer:p.props.Manufacturer||'',value:p.props.Value||'',footprint:p.props.FootprintName||'',assembly:p.props['Add into BOM']==='no'?'DNP':'fit'}));
const q=x=>'"'+String(x??'').replaceAll('"','""')+'"';
const headers=['ref','lcsc','mpn','manufacturer','value','footprint','assembly'];
const csv=[headers.join(','),...rows.map(r=>headers.map(k=>q(r[k])).join(','))].join('\r\n')+'\r\n';
const base='C:/Users/Administrator/Documents/LCEDA-Pro/projects/';
const files=[
 ['tps54560-review-bom.csv',csv,'text/csv'],
 ['tps54560-assembly-bom.csv',[headers.join(','),...rows.filter(r=>r.assembly==='fit').map(r=>headers.map(k=>q(r[k])).join(','))].join('\r\n')+'\r\n','text/csv'],
 ['tps54560-review-netlist.json',JSON.stringify({project:'ai测试',page:'P2',parts:parts.map(p=>({ref:p.props.Designator,pins:Object.fromEntries(Object.values(p.pinInfoMap).map(x=>[x.number,x.net]))}))},null,2),'application/json'],
 ['tps54560-review-drc.json',JSON.stringify(pageDrc,null,2),'application/json']
];
for(const [name,body,mime] of files){if(!await eda.sys_FileSystem.saveFileToFileSystem(base+name,new Blob([body],{type:mime})))throw Error(`save ${name}`)}
return {parts:parts.length,fit:rows.filter(x=>x.assembly==='fit').length,dnp:rows.filter(x=>x.assembly==='DNP').map(x=>x.ref),pageDrc:pageDrc.length,projectDrc:drc.length,files:files.map(x=>x[0])};

const tab=await eda.dmt_EditorControl.openDocument('a372c5986a443a69');
await eda.dmt_EditorControl.activateDocument(tab);
await eda.dmt_EditorControl.waitForDocumentReady(tab,30000);
await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
const n=JSON.parse(await eda.sch_Netlist.getNetlist('JLCEDA'));
const d=await eda.sch_Drc.check(true,false,true);
return {components:Object.values(n.components||{}).filter(c=>['U2','R5','R6','R7','R8','R9','R10','R11','R12','D3','L1','C8','C9','C10','C16','C17'].includes(c.props.Designator)).map(c=>({ref:c.props.Designator,device:c.props.Device,footprint:c.props.Footprint,bom:c.props['Add into BOM'],pins:Object.values(c.pinInfoMap||{}).map(p=>[p.number,p.net])})),drc:d};

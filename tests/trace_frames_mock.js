// Run the actual invoke body against two adjacent frames, without any editor writes.
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const run = new AsyncFunction("eda","__CLI__",fs.readFileSync(
    path.join(__dirname,"../skills/jlc-module-library/scripts/trace-page.js"),"utf8"));
const boxes = [105,0].map(x=>({primitiveId:"rect"+x, topLeftX:x, topLeftY:100, width:100, height:100}));
const parts = [1,2].map(i=>({primitiveId:"p"+i, componentType:"part", designator:"U"+i,
    x:50+105*(i-1), y:50}));
const wires = [{primitiveId:"w1",line:[20,20,50,20]}, {primitiveId:"w2",line:[120,20,155,20]},
    {primitiveId:"bypass",line:[-5,50,-5,110,-5,110,70,110]}];
const elements = parts.map(p=>({...p,type:"Component"}));
const records = [];
for (const {primitiveId} of boxes) records.push([{type:"RECT",id:primitiveId},{}]);
for (const i of [1,2]) {
    elements.push({type:"NetLabel",parentId:"w"+i,primitiveId:"label"+i});
    records.push([{type:"COMPONENT",id:"p"+i},{}], [{type:"WIRE",id:"w"+i},{}],
        [{type:"LINE",id:"segment"+i},{lineGroup:"w"+i}],
        [{type:"ATTR",id:"nc"+i},{parentId:"p"+i+"-pin",key:"NO_CONNECT",value:"yes"}]);
}
const netlist = parts.map(p=>({props:{Designator:p.designator},pinInfoMap:{"1":{net:"GND"}}}));
const ok = value=>({ok:true,value});
const eda = {
    dmt_Project:{getCurrentProjectInfo:()=>({uuid:"project"})},
    dmt_SelectControl:{getCurrentDocumentInfo:()=>({uuid:"page",parentProjectUuid:"project"})},
    dmt_EditorControl:{waitForDocumentReady:()=>true},
    dmt_Schematic:{getAllSchematicsInfo:()=>[{name:"S",parentProjectUuid:"project",page:[{uuid:"page",name:"P"}]}]},
    sch_Document:{waitForAllDocsConsistent:()=>ok(true),getElementsInRegion:()=>ok(elements),
        renderRegion:()=>ok({arrayBuffer:()=>new ArrayBuffer(0)})},
    sch_PrimitiveComponent:{getAll:()=>parts}, sch_PrimitiveWire:{getAll:()=>wires},
    sch_PrimitiveText:{getAll:()=>[]}, sch_PrimitiveRectangle:{getAll:()=>boxes},
    sch_PrimitiveAttribute:{getAll:()=>[]},
    sch_SourcePin:{getGeometry:({primitiveId})=>ok([{pinId:primitiveId+"-pin",
        x:parts.find(o=>o.primitiveId===primitiveId).x,y:50}])},
    sch_Netlist:{getNetlist:()=>JSON.stringify({components:netlist})},
    sys_FileManager:{getDocumentSource:()=>records.map(([h,v])=>JSON.stringify(h)+"||"+JSON.stringify(v)).join("|\n")},
    sys_Environment:{getEditorCurrentVersion:()=>"mock"}
};
const capture = args=>run(eda,{args:{project:"project",page:"page",...args}});
async function main(){
    const {frames}=await capture({listFrames:true});
    assert.deepEqual(frames.map(f=>f.refs),[["U1"],["U2"]]);
    // Both components on the preview would mean the margin leaked into the other frame.
    const getElements = eda.sch_Document.getElementsInRegion;
    eda.sch_Document.getElementsInRegion=({region})=>ok(elements.filter(e=>!e.designator ||
        e.x>=region.minX && e.x<=region.maxX));
    for(const i of [1,2]) {
        const v = await capture({frame:i});
        assert.equal(v.scope,"frame");
        assert.equal(v.sourceScope,"frame");
        assert.deepEqual(v.frame.sharedNets,["GND"]);
        assert.deepEqual(v.objects.map(o=>o.designator),["U"+i]);
        assert.deepEqual(v.elements.map(e=>e.primitiveId),["p"+i,"label"+i]);
        assert.deepEqual(v.wires.map(w=>w.primitiveId),["w"+i]);
        assert.equal(v.netlist.length,1);
        assert.ok(v.source.includes("segment"+i) && v.source.includes("nc"+i));
        assert.ok(!v.source.includes("p"+(3-i)));
    }
    await assert.rejects(capture({frame:3}),/编号/);
    await assert.rejects(capture({frame:1,refs:["U2"]}),/位号/);
    await assert.rejects(capture({frame:1,region:{}}),/预览区域/);
    wires.push({primitiveId:"through",line:[-1,5,110,5]});
    await assert.rejects(capture({frame:1}),/导线/);
    wires.pop();
    eda.sch_Document.getElementsInRegion=getElements;
    await assert.rejects(capture({frame:1}),/相交/);
    eda.sch_Document.getElementsInRegion=()=>ok(elements.slice(0,1));
    eda.sch_SourcePin.getGeometry=()=>ok([{x:101,y:50}]);
    await assert.rejects(capture({frame:1}),/引脚/);
    boxes[1].rotation=90;
    await assert.rejects(capture({frame:1}),/旋转/);
}
main().catch(e=>{console.error(e);process.exitCode=1;});

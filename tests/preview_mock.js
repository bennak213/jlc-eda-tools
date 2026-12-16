const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const source = fs.readFileSync(path.join(__dirname, "../skills/jlc-image-schematic/scripts/preview.js"), "utf8");
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const render = new AsyncFunction("eda", "__CLI__", source);
const success = value => ({ok:true, value});
let active = "page";
const parts = [
    {componentType:"part", designator:"U1", primitiveId:"a", x:0, y:0},
    {componentType:"part", designator:"U1", primitiveId:"b", x:100, y:0},
    {componentType:"part", designator:"U2", primitiveId:"other", x:950, y:0},
    {componentType:"netflag", net:"3V3", x:-50, y:30}
];
const eda = {
    dmt_SelectControl:{getCurrentDocumentInfo:()=>({uuid:active,parentProjectUuid:"project"})},
    dmt_Schematic:{getAllSchematicsInfo:()=>[{parentProjectUuid:"project", name:"sch",page:[{uuid:"page",name:"demo"}]}]},
    sch_PrimitiveComponent:{
        getAll:()=>parts,
        getAllPinsByPrimitiveId:id=>[{x:id==="a"?-10:110,y:0}]
    },
    sch_PrimitiveAttribute:{getAll:()=>[{valueVisible:true,value:"U1",x:0,y:56}]},
    sch_PrimitiveWire:{getAll:()=>[
        {primitiveId:"on",line:[-10,0,-50,0,-50,0,-50,30],net:"3V3"},
        {primitiveId:"off",line:[940,0,1000,0],net:"3V3"}
    ]},
    sch_PrimitiveText:{getAll:()=>[{x:10,y:0,content:"part"}, {x:1030,y:0,content:"other"}]},
    sch_Document:{
        waitForAllDocsConsistent:()=>success(true),
        getElementsInRegion:()=>success([{designator:"U1"},{type:"NetLabel",parentId:"on",x:-25,y:0,text:"3V3"}]),
        renderRegion:()=>success({arrayBuffer:()=>new Uint8Array([1,2,3]).buffer})
    }
};
const shot = opts=>render(eda,{args:{project:"project",page:"page",width:800,padding:22,...opts}});
(async()=>{
    const {region} = await shot({refs:["u1"]});
    assert(region.minX <= -65 && region.maxY >= 78);
    assert(region.maxX >= 132 && region.maxX < 500);
    assert.equal((await shot({region:[5,10,40,80]})).region.minX,5);
    await assert.rejects(shot({refs:["U3"]}),/未找到位号/);
    await assert.rejects(shot({region:[0,0,-20,100]}),/无效区域/);
    active="other";
    await assert.rejects(shot({refs:["U1"]}),/与目标不符/);
})().catch(err=>{ console.error(err); process.exitCode=1; });

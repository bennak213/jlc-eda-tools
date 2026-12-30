// Exercise the exact JS used by the desktop bridge with no real client.
const fs=require("node:fs");
const assert=require("node:assert/strict");
const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
const source=["inspect","create"].map(name=>fs.readFileSync("eda_agent/"+name+".js","utf8")).join("\n");
const run=new AsyncFunction("eda",source+"\nreturn {inspect,createPersonal};");
const input={part:"DEMO531A",code:"C12345",package:"SOT-23"};
function mock({auto=false,ambiguous=false,badNumber=false,changedCopy=false}={}){
    const log=[],target="mine",box={minX:-10,minY:-10,maxX:10,maxY:10};
    const symbol={name:"Demo",uuid:"srcS",libraryUuid:"public"};
    const footprint={name:"SOT-23",uuid:"srcF",libraryUuid:"public"};
    const property={manufacturerId:input.part,supplierId:input.code,manufacturer:"Example"};
    const device={name:input.part,uuid:"srcD",libraryUuid:"public",symbol,footprint,...property};
    const origin={...device,property,association:{symbol,footprint}};
    const info=(uuid)=>({name:"cloned",libraryUuid:target,uuid});
    const children={symbol:info("newS"),footprint:info("newF")};
    let copy;
    const lib_Device={
        search:async (name,lib)=>lib===target?[]:ambiguous?[device,device]:[device],
        get:async id=>id==="srcD"?origin:copy,
        copy:async (id,from,to,folder,name)=>{
            assert.deepEqual([id,from,to],["srcD","public",target]);
            log.push("device");
            copy={...info("newD"),property,name,association:auto?children:origin.association};
            return "newD";
        },
        modify:async(id,lib,a,b,assoc)=>{
            assert.deepEqual([id,lib],["newD",target]);
            assert.deepEqual(assoc,{symbolUuid:"newS",footprintUuid:"newF"});
            log.push("modify");
            copy={...copy,association:children};
            return true;
        }
    };
    const lib_Symbol={
        getGeometry:async uuid=>({uuid,bodyBBox:box,pins:["1","2"].map((pinNumber,i)=>({
            pinNumber,pinName:"P"+pinNumber,x:10,y:i*10,side:"right",direction:"Undefined"}))}),
        copy:async()=>{log.push("symbol");return "newS"},
        get:async()=>children.symbol
    };
    const num=badNumber?"9":"2";
    const lib_Footprint={
        getGeometry:async uuid=>({uuid,fullBBox:box,pads:["1",num,num].map((padNumber,i)=>({
            padId:uuid+i,padNumber,width:3,height:5,x:i*5,y:10}))}),
        getDocumentSource:async uuid=>["1",num,num].map(n=>
            '{"type":"PAD"}||'+JSON.stringify({num:n,width:changedCopy&&uuid==="newF"?4:3})+"|").join("\n"),
        get:async()=>children.footprint,
        copy:async()=>{log.push("footprint");return "newF"}
    };
    const eda={lib_Device,lib_Symbol,lib_Footprint,lib_LibrariesList:{getPersonalLibraryUuid:async()=>target}};
    return {eda,log,origin};
}
(async()=>{
    for(const auto of [true,false]){
        const {eda,log,origin}=mock({auto});
        const {inspect,createPersonal}=await run(eda);
        const review={input,snapshot:await inspect(input)};
        assert.equal(review.snapshot.geom.pads.length,3);
        assert.deepEqual(log,[]);
        const bound=await createPersonal(review,"A234567890");
        assert.equal(bound.deviceName,input.part+"_REF_A234567890");
        assert.equal(bound.footprintUuid,"newF");
        assert.equal(bound.symbolUuid,"newS");
        assert.equal(origin.association.footprint.uuid,"srcF");
        assert.deepEqual(log,auto?["device"]:["device","symbol","footprint","modify"]);
    }
    for(const opts of [{ambiguous:true},{badNumber:true}]){
        const {eda,log}=mock(opts);
        await assert.rejects((await run(eda)).inspect(input),/匹配数|编号不一致/);
        assert.deepEqual(log,[]);
    }
    const {eda,log}=mock({changedCopy:true});
    const {inspect,createPersonal}=await run(eda);
    const snapshot=await inspect(input);
    await assert.rejects(createPersonal({input,snapshot:{...snapshot,target:"another"}},"X"),/发生变化/);
    assert.deepEqual(log,[]);
    await assert.rejects(createPersonal({input,snapshot},"X"),/焊盘或外框变化/);
    assert.ok(!log.includes("modify"));
})().catch(e=>{console.error(e);process.exitCode=1});

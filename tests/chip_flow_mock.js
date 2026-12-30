const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path");
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
function script(name) {
    return new AsyncFunction("eda","__CLI__",fs.readFileSync(
        path.join(__dirname,"../skills/jlc-image-schematic/scripts",name),"utf8"));
}
const create = script("new_page.js");
const search = script("candidate_search.js");
const args = {project:"P",projectName:"test",newPageParent:"S",pageName:"target",mode:"create",
              refs:["U1"],nets:["P_5V"],shared:[]};
async function run() {
    let calls=0;
    const searchResult=await search({lib_Device:{search:t=>{
        calls++;
        return [{supplierId:t,name:"test",description:"desc",footprint:{name:"pkg"}}];
    }}},{args:{terms:["C1","C1","C2"]}});
    assert.equal(calls,2);
    assert.equal(searchResult.res.C1.rows[0].p,"pkg");
    for (const state of ["wrong","duplicate","exists","net","used","hidden","closed","empty","stale","ok"]) {
        const pages=[{name:state==="exists"?"target":"P2",uuid:"old"}];
        const sheet={uuid:"sheet",name:"S",parentProjectUuid:"P",page:pages};
        const components=[{props:{Designator:state==="used"?"u1":"R2"},pinInfoMap:[{net:state==="net"?"P_5V":"OTHER"}]}];
        let count=0, ready=false, delay=0;
        const eda={
            dmt_Project:{getCurrentProjectInfo:()=>({uuid:state==="wrong"?"Q":"P",friendlyName:"test"}),waitForReady:()=>{
                if(delay && --delay===0) pages[1].name="target";
                return true;
            }},
            dmt_Schematic:{getAllSchematicsInfo:()=>state==="duplicate"?[sheet,sheet]:[sheet],
                createSchematicPage:id=>{count++;pages.push({uuid:"new",parentSchematicUuid:id});return "new";},
                modifySchematicPageName:(id,name)=>{
                    assert(ready);
                    if(state==="stale") delay=3;
                    else pages.find(p=>p.uuid===id).name=name;
                    return true;
                }},
            sch_Netlist:{getNetlist:()=>state==="empty"?"":JSON.stringify({components})},
            sch_PrimitiveComponent:{getAll:()=>state==="hidden"?[{designator:"u1"}]:[]},
            dmt_EditorControl:{openDocument:id=>id,waitForDocumentReady:()=>{ready=true;return true;},activateDocument:()=>true},
            dmt_SelectControl:{getCurrentDocumentInfo:()=>state==="closed"?null:{uuid:count?"new":"old",parentProjectUuid:"P"}}
        };
        const inspect=()=>create(eda,{args:{...args,mode:"inspect"}});
        if (["ok","stale","used","net","hidden"].includes(state)) {
            assert.deepEqual(await inspect(),{used:state==="hidden"?["R2","U1"]:[state==="used"?"U1":"R2"],
                named:[state==="net"?"P_5V":"OTHER"],schematic:"S"});
            await assert.rejects(create(eda,{args:{...args,mode:"unknown"}}));
        } else {
            await assert.rejects(inspect());
        }
        assert.equal(count,0);
        assert.equal(ready,false);
        if (state==="ok" || state==="stale") {
            assert.deepEqual(await create(eda,{args}),{project:"P",page:"new"});
            assert.equal(count,1);
        } else {
            await assert.rejects(create(eda,{args}));
            assert.equal(count,0);
        }
    }
}
run().catch(e=>{console.error(e);process.exitCode=1;});

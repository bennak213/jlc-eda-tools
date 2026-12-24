// Run the actual CLI body. Derive the returned netlist from created geometry.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const {job,source,checkpoint} = JSON.parse(fs.readFileSync(0,"utf8"));
const run = new AsyncFunction("eda","__CLI__",source);
const fromCheckpoint = checkpoint && new AsyncFunction("eda","__CLI__",checkpoint);
const {layout,plan} = job;
const ok = value=>({ok:true,value});
const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=","base64");
const file = {arrayBuffer:()=>png};
function mock(fault) {
    const parts=[], flags=[], wires=[], text=[], nc=new Set();
    const stats={saved:0,moved:0,lookups:0};
    const cfg={project:"p",page:"s",shared:[],mode:"draw"};
    const call=(execute=run)=>execute(eda,{args:cfg});
    const byCode=code=>layout.components.find(p=>p.lcsc===code);
    const template=id=>layout.components.find(p=>p.ref===id);
    const placed=id=>parts.find(p=>p.designator===id);
    const point=p=>p.x+","+p.y;
    function netlist() {
        const nets=new Map(flags.map(f=>[point(f),f.net]));
        for (const w of wires) {
            const ends = w.line.reduce((a,n,i,l)=>i%2?a.concat(l[i-1]+","+n):a,[]);
            const name=w.net || ends.map(k=>nets.get(k)).find(Boolean) || "$1N"+w.primitiveId;
            for (const k of ends) nets.set(k,name);
        }
        const result=parts.map(p=>{
            const c=template(p.designator);
            const props={Designator:c.ref,"Supplier Part":c.lcsc,"Manufacturer Part":c.name,
                Manufacturer:"example", FootprintName:c.footprint,"Convert to PCB":"yes",
                "Add into BOM":p.addIntoBom===false?"no":"yes"};
            const pinInfoMap=c.pins.map(pin=>({number:pin.number,net:nets.get(point(pin)) || ""}));
            if(fault==="net" && c.ref==="U3") pinInfoMap[0].net="bad";
            return {props,pinInfoMap};
        });
        if(fault==="shared") result.push({props:{Designator:"U99"},pinInfoMap:[{number:1,net:"3V3"}]});
        return JSON.stringify({components:result});
    }
    const eda = {
        dmt_SelectControl:{getCurrentDocumentInfo:()=>({parentProjectUuid:"p",
            uuid:fault==="switch" && parts.length?"other":"s"})},
        dmt_Project:{getCurrentProjectInfo:()=>({uuid:"p",friendlyName:plan.project})},
        dmt_Schematic:{getAllSchematicsInfo:()=>[{parentProjectUuid:"p",name:"sch",page:[{name:plan.page,uuid:"s"}]}]},
        lib_Device:{search:code=>{
            ++stats.lookups;
            const c=byCode(code);
            const row={name:c.name,supplierId:code,libraryUuid:"lib",symbol:{uuid:code},footprint:{name:c.footprint}};
            return fault==="ambiguous"?[row,row]:[row];
        }},
        lib_Symbol:{getGeometry:code=>{
            const c=byCode(code);
            return {pins:c.pins.map(pin=>{
                let x=pin.x-c.x,y=pin.y-c.y;
                for(let i=0;i<c.rotation;i+=90) [x,y]=[y,-x];
                return {x:x+(fault==="library"?1:0),y,pinNumber:pin.number};
            })};
        }},
        sch_Netlist:{getNetlist:netlist},
        sch_SourceDocument:{waitForPersistReady:()=>ok(true)},
        sch_SourcePrimitiveComponent:{
            add:o=>{
                assert.equal(o.pageName,plan.page);
                const c=template(o.designator);
                const p={...o,primitiveId:c.ref,componentType:"part",supplierId:c.lcsc,footprint:{name:c.footprint}};
                assert.equal(o.rotation,c.rotation);
                parts.push(p);
                return ok(p);
            },updateAttribute:()=>ok(true)
        },
        sch_SourcePin:{
            getGeometry:({primitiveId:id})=>ok(template(id).pins.map(p=>({
                x:p.x+(fault==="pin"?1:0),y:p.y,pinNumber:p.number,pinId:id+"."+p.number}))),
            setNoConnect:o=>{nc.add(o.pinId);return ok(true);}
        },
        sch_PrimitiveComponent:{
            getAll:type=>type==="part"?parts:parts.concat(flags),
            modify:(id,o)=>Object.assign(placed(id),o),
            getAllPinsByPrimitiveId:id=>template(id).pins.map(p=>({...p,pinNumber:p.number,noConnected:nc.has(id+"."+p.number)})),
            createNetFlag:(type,net,x,y)=>flags.push({x,y,net,componentType:"netflag"}),
            createNetPort:(type,net,x,y)=>flags.push({x,y,net,componentType:"netport"})
        },
        sch_PrimitiveWire:{
            getAll:()=>wires,create:(group,net)=>{
                const primitiveId=wires.length+1;
                if(fault==="missing" && primitiveId===2) return null;
                assert(group.some(([x,y,u,v])=>x!==u||y!==v));
                wires.push({line:group.flat(),net,primitiveId});
                if(fault==="lost" && primitiveId===2) throw Error("ack");
                if(fault==="changed" && primitiveId===2) { wires[0].line[0]++; return null; }
                return {getState_PrimitiveId:()=>primitiveId};
            }
        },
        sch_PrimitiveAttribute:{
            getAll:id=>typeof id==="number"?[{primitiveId:id,key:"Name",value:wires[id-1].net}]:[],
            modify:()=>++stats.moved
        },
        sch_PrimitiveText:{getAll:()=>text,create:(x,y,content)=>text.push({x,y,content})},
        sch_Drc:{check:()=>fault==="drc"?[{type:"error",primitives:[{sheet:"s"}]}]:[]},
        sch_Document:{
            getElementsInRegion:()=>ok(fault==="busy"?[{type:"Line"}]:parts),
            save:()=>++stats.saved,renderRegion:()=>ok(file),
            waitForAllDocsConsistent:()=>ok(true),
            checkComponentOverlaps:()=>({pageUuid:"s",overlaps:fault==="overlap"?[{}]:[],uncheckedComponents:[]})
        },
        sch_ManufactureData:{getExportDocumentFile:()=>file}
    };
    return {call,cfg,parts,flags,wires,stats};
}
(async()=>{
    for(const fault of ["library","ambiguous","busy","shared","pin","switch","drc","net","overlap"]) {
        const m=mock(fault);
        await assert.rejects(m.call());
        assert.equal(m.stats.saved,0,fault);
        if(["library","ambiguous","busy","shared"].includes(fault)) assert.equal(m.parts.length,0);
        if(["switch","pin"].includes(fault)) assert.equal(m.wires.length,0);
    }
    const m=mock();
    m.cfg.mode="probe";
    assert((await m.call()).ready);
    assert.equal(m.parts.length,0);
    m.cfg.mode="draw";
    const result=await m.call();
    const lost=mock("lost");
    const recovered=await lost.call();
    assert.equal(recovered.recoveredGroups.length,1);
    assert.deepEqual(recovered.netlist,result.netlist);
    assert.equal(lost.wires.length,m.wires.length);
    for (const fault of ["missing","changed"]) {
        const failed=mock(fault);
        await assert.rejects(failed.call(),/导线/);
        assert.equal(failed.stats.saved,0);
        assert.equal(failed.wires.length,fault==="missing"?1:2);
    }
    assert.equal(m.stats.saved,1);
    assert.equal(m.parts.length,6);
    assert.equal(m.flags.length,6);
    assert.equal(m.wires.length,layout.wires.filter(g=>g.some(([x,y,u,v])=>x!==u||y!==v)).length);
    assert.equal(m.stats.moved,layout.labelAt.filter(Boolean).length);
    await assert.rejects(m.call(),/空白/);
    m.cfg.mode="export";
    assert.equal((await m.call()).saved,false);
    assert.equal(m.stats.saved,1);
    if (fromCheckpoint) {
        const partial=mock();
        partial.cfg.mode="inventory";
        assert.deepEqual(await partial.call(),{used:[],baseline:"[]"});
        partial.cfg.mode="place";
        assert.equal((await partial.call(fromCheckpoint)).paused,true);
        assert.equal(partial.wires.length,0);
        const reads=partial.stats.lookups;
        // Simulate a wire already created before a timeout. The editor may
        // reverse segment direction and reorder segments on readback.
        const i=layout.wires.findIndex(g=>g.length>1);
        const line=layout.wires[i].map(([x,y,u,v])=>[u,v,x,y]).reverse().flat();
        partial.wires.push({line,net:layout.wireNets[i],primitiveId:1});
        partial.cfg.mode="resume";
        partial.parts[0].x++;
        await assert.rejects(partial.call(fromCheckpoint),/器件与计划不符/);
        partial.parts[0].x--;
        line[0]++;
        await assert.rejects(partial.call(fromCheckpoint),/已有导线/);
        line[0]--;
        assert.equal(partial.stats.saved,0);
        const resumed=await partial.call(fromCheckpoint);
        assert.deepEqual(resumed.netlist,result.netlist);
        assert.equal(partial.stats.lookups,reads);
        assert.equal(partial.stats.saved,1);
        assert.equal(partial.parts.length,m.parts.length);
        assert.equal(partial.wires.length,m.wires.length);
        await assert.rejects(partial.call(fromCheckpoint),/端口/);
        partial.cfg.mode="export";
        assert.equal((await partial.call(fromCheckpoint)).saved,false);
        assert.equal(partial.stats.saved,1);
        const changed=mock("shared");
        changed.cfg.mode="resume";
        await assert.rejects(changed.call(fromCheckpoint),/基线/);
        assert.equal(changed.parts.length,0);
    }
    process.stdout.write(JSON.stringify(result));
})().catch(e=>{console.error(e);process.exitCode=1;});

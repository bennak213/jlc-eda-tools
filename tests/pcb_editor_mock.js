const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const review=JSON.parse(fs.readFileSync(0,"utf8"));
const target={project:"test",pcb:"board"};
const AsyncFunction=Object.getPrototypeOf(async()=>{}).constructor;
const run=new AsyncFunction("eda","target","op","review",
    fs.readFileSync(path.join(__dirname,"../skills/jlc-pcb-layout/scripts/editor.js"),"utf8"));
const item=obj=>Object.fromEntries(Object.entries(obj).map(([k,v])=>["getState_"+k,()=>v]));

function mock() {
    const board=structuredClone(review.payload.source);
    const parts=Object.values(board.parts);
    const log=[], empty={getAll:async()=>[]};
    const select=id=>parts.find(p=>p.id===id);
    const eda={
        dmt_SelectControl:{getCurrentDocumentInfo:async()=>({uuid:board.pcb,parentProjectUuid:board.project})},
        dmt_Pcb:{getAllPcbsInfo:async()=>[{uuid:board.pcb}]},
        pcb_Layer:{getAllLayers:async()=>[1,2,15].map(id=>({id,type:"SIGNAL",layerStatus:id===15?0:1}))},
        pcb_Primitive:{
            getPrimitivesBBox:async([id])=>{
                const [minX,minY,maxX,maxY]=select(id).body;
                return {minX,minY,maxX,maxY};
            },
            findPrimitives:async opts=>opts.cursor?{items:[]}: {items:[],hasMore:true,nextCursor:"next"}
        },
        pcb_PrimitiveComponent:{
            getAll:async()=>Object.entries(board.parts).map(([k,p])=>item({Designator:k,
                PrimitiveId:p.id,X:p.x,Y:p.y,Layer:p.layer,Rotation:p.rotation,Footprint:{name:p.footprint},
                SupplierId:p.code,PrimitiveLock:p.locked,AddIntoBom:p.bom==="yes"})),
            getAllPinsByPrimitiveId:async id=>select(id).pads.map(([n,net,layer,x,y,w,h,shape])=>
                item({PrimitiveId:id+"."+n,PadNumber:n,Net:net,Layer:layer,X:x,Y:y,Rotation:0,
                    Hole:null,SpecialPad:[],Pad:[shape==="rect"?"RECT":"ELLIPSE",w,h]})),
            modify:async(id,pos)=>{
                const c=select(id), dx=pos.x-c.x,dy=pos.y-c.y;
                Object.assign(c,pos);
                c.body=c.body.map((v,i)=>v+(i%2?dy:dx));
                for (const pad of c.pads) {pad[3]+=dx;pad[4]+=dy;}
                log.push("move");
                return c;
            }
        },
        pcb_PrimitiveLine:{
            getAll:async()=>board.tracks.concat(board.outline.map(t=>["",11,1,...t]))
                .map(([Net,Layer,LineWidth,StartX,StartY,EndX,EndY],i)=>
                    item({PrimitiveId:"l"+i,Net,Layer,LineWidth,StartX,StartY,EndX,EndY})),
            create:async(n,l,x,y,u,v,w)=>board.tracks.push([n,l,w,x,y,u,v])
        },
        pcb_PrimitiveVia:{
            getAll:async()=>board.vias.map(([Net,X,Y,Diameter,HoleDiameter],i)=>
                item({PrimitiveId:"v"+i,Net,X,Y,Diameter,HoleDiameter,ViaType:0})),
            create:async(n,x,y,h,d)=>board.vias.push([n,x,y,d,h])
        },
        pcb_PrimitivePour:empty,pcb_PrimitiveFill:empty,pcb_PrimitiveArc:empty,
        pcb_PrimitiveRegion:empty,pcb_PrimitivePad:empty,pcb_PrimitivePolyline:empty,
        pcb_Drc:{getCurrentRuleConfiguration:async()=>board.nativeRules,check:async()=>!!board.tracks.length},
        pcb_Document:{
            getRatlines:async()=>({items:board.tracks.length?[]:[1,2,3]}),
            beginCommandGroup:async()=>{log.push("start");return {groupId:"group"};},
            commitCommandGroup:async()=>log.push("commit"),
            rollbackCommandGroup:async()=>log.push("rollback"),
            save:async()=>log.push("save")
        }
    };
    return {eda,log,board};
}
(async()=>{
    let m=mock();
    const data=await run(m.eda,target,"capture",null);
    assert.equal(data.ratlines,3);
    assert.equal(data.drcPassed,false);
    assert.deepEqual(m.log,[]);
    const applied=await run(m.eda,target,"apply",review);
    assert.equal(applied.ratlines,0);
    assert.equal(applied.drcPassed,true);
    assert.deepEqual(m.log,["start","move","commit","save"]);
    await assert.rejects(()=>run(m.eda,target,"apply",review),/回读变化/);
    m=mock(); m.board.project="other";
    await assert.rejects(()=>run(m.eda,target,"apply",review),/切换/);
    assert.deepEqual(m.log,[]);
    m=mock(); m.board.nativeRules.testRule=10;
    await assert.rejects(()=>run(m.eda,target,"apply",review),/nativeRules/);
    assert.deepEqual(m.log,[]);
    m=mock(); m.eda.pcb_Document.getRatlines=async()=>({items:[],total:5});
    await assert.rejects(()=>run(m.eda,target,"apply",review),/分页数量/);
    assert.deepEqual(m.log,[]);
    m=mock(); m.eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId=async()=>[
        item({PrimitiveId:"test",Hole:["ROUND",10],SpecialPad:[]})];
    await assert.rejects(()=>run(m.eda,target,"apply",review),/特殊焊盘/);
    assert.deepEqual(m.log,[]);
    m=mock(); m.eda.pcb_Drc.check=async()=>true;
    await assert.rejects(()=>run(m.eda,target,"apply",review),/DRC/);
    assert.deepEqual(m.log,[]);
    m=mock(); m.eda.pcb_Drc.check=async()=>false;
    await assert.rejects(()=>run(m.eda,target,"apply",review),/DRC/);
    assert.deepEqual(m.log,["start","move","rollback"]);
    m=mock(); m.eda.pcb_PrimitiveVia.create=async()=>true;
    await assert.rejects(()=>run(m.eda,target,"apply",review),/过孔/);
    assert.deepEqual(m.log,["start","move","rollback"]);
    console.log("passed");
})().catch(e=>{console.error(e);process.exitCode=1;});

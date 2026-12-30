// Exercise the actual editor code against an in-memory, package-ordered symbol.
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const root=path.join(__dirname,"../skills/jlc-image-schematic");
const profile=JSON.parse(fs.readFileSync(path.join(root,"assets/tp4056-style.json")));
const code=["catalog","symbol_edit","symbol_copy"].map(f=>
    fs.readFileSync(path.join(root,"scripts",f+".js"),"utf8")).join("\n");
const device={name:profile.name,manufacturerId:profile.name,supplierId:profile.code,
    uuid:"dev",libraryUuid:"public",symbol:{uuid:"sym",libraryUuid:"public"},
    footprint:{name:profile.footprint,uuid:"fp",libraryUuid:"public"}};
const rows=[[{type:"DOCHEAD"},{docType:"SYMBOL",uuid:"sym"}],
            [{type:"PART"},{BBOX:[-70,-30,70,30]}],
            [{type:"RECT"},{dotX1:-70,dotY1:30,dotX2:70,dotY2:-30}]];
const pins=[];
for (const [n,[name]] of Object.entries(profile.pins)) {
    const pinId="p"+n,x=n==="9"?0:n<=4?n*30-75:195-n*30,y=n==="9"?0:n<=4?-50:50;
    pins.push({pinId,pinName:name,pinNumber:n,side:y<0?"bottom":"top",direction:"Undefined",x,y,length:20});
    rows.push([{type:"PIN",id:pinId},{x,y:-y,length:20,pinShape:"NONE",display:true}]);
    for(const [key,value] of [["Pin Number",n],["Pin Name",name],["Pin Type","Undefined"]])
        rows.push([{type:"ATTR"},{parentId:pinId,key,value,valueVisible:key!=="Pin Type"}]);
}
const encode=rs=>rs.map(row=>row.map(v=>JSON.stringify(v)).join("||")).join("|\n");
const snapshot={device,geometry:{uuid:"sym",pins},source:encode(rows)};
let saved,actual,placed,edits=0;
const eda={
    lib_LibrariesList:{getPersonalLibraryUuid:()=>"private"},
    lib_Device:{
        search:()=>[device],copy:(id,lib,target,c,name)=>{
            placed={name,uuid:"newDev",libraryUuid:target,property:device,
                    association:{footprint:{uuid:"fp-copy",libraryUuid:target}}};
            return placed.uuid;
        },
        get:()=>placed,modify:(id,lib,name,cat,ass)=>{
            assert.equal(id,"newDev");
            assert.deepEqual(ass,{symbolUuid:"newSym"});
            placed.association.symbol={uuid:ass.symbolUuid,libraryUuid:lib};
            return true;
        }
    },
    lib_Symbol:{
        getGeometry:id=>id==="sym"?snapshot.geometry:{uuid:id,pins:actual||pins},
        getDocumentSource:id=>id==="sym"?snapshot.source:saved,
        get:()=>({name:"TP4056-42-ESOP8_FUNC_TEST",libraryUuid:"private",uuid:"newSym"}),
        copy:()=>{
            saved=snapshot.source.replace('"uuid":"sym"','"uuid":"newSym"');
            return "newSym";
        },
        openInEditor:()=>"symbol-tab"
    },
    lib_Footprint:{getDocumentSource:()=>'{"type":"PAD"}||{"num":"1","centerX":0,"centerY":30}'},
    dmt_EditorControl:{waitForDocumentReady:()=>true},
    dmt_SelectControl:{getCurrentDocumentInfo:()=>({uuid:"newSym",documentType:2,
        tabId:"symbol-tab",parentLibraryUuid:"private"})},
    sch_PrimitivePin:{getAll:()=>actual.map(p=>({...p,pinType:p.direction,
        rotation:{left:180,right:0,top:90,bottom:270}[p.side]}))},
    sch_Document:{save:()=>true},
    sys_FileManager:{
        getDocumentSource:()=>saved,
        setDocumentSource:src=>{
            const data=src.split("|\n").map(l=>l.split("||").map(v=>JSON.parse(v)));
            assert.equal(data[0][1].uuid,"newSym");
            assert.deepEqual(data[1][1].BBOX,profile.body);
            actual=pins.map(p=>{
                const [,pin]=data.find(([h])=>h.id===p.pinId);
                const attrs=data.filter(([,a])=>a.parentId===p.pinId).map(([,a])=>a);
                assert.deepEqual(attrs.map(a=>a.value),[p.pinNumber,p.pinName,p.direction]);
                const side={0:"left",90:"bottom",180:"right",270:"top"}[pin.rotation];
                if (side==="bottom") assert.equal(attrs[1].align,"CENTER_MIDDLE");
                return {...p,x:pin.x,y:-pin.y,side};
            });
            saved=src;
            ++edits;
            return true;
        }
    }
};
const {reflow,createStyle,catalog}=new Function("eda",code+"\nreturn {reflow,createStyle,catalog}")(eda);
(async()=>{
    const {before,after,types}=reflow(snapshot,profile);
    // A marker on pin 1 must follow the pin. Arbitrary artwork stays blocked.
    const markerRows=structuredClone(rows),markerPins=structuredClone(pins);
    Object.assign(markerPins[0],{x:-90,y:15,side:"left"});
    Object.assign(markerRows.find(([h])=>h.id==="p1")[1],{x:-90,y:-15,rotation:0});
    markerRows.push([{type:"ELLIPSE"},{centerX:-65,centerY:-20,radiusX:1.5,radiusY:-1.5}]);
    const marked={device,geometry:{uuid:"sym",pins:markerPins},source:encode(markerRows)};
    const settings=structuredClone(profile);
    settings.pinOneDot=true;
    settings.pins["1"]=["TEMP","left",5];
    settings.pins["8"][2]=35;
    assert.deepEqual(reflow(marked,settings).after.dot,[-45,15,1.5]);
    const moved=structuredClone(settings);
    moved.pins["1"]=["TEMP","right",20];
    assert.deepEqual(reflow(marked,moved).after.dot,[45,30,1.5]);
    const rightRows=structuredClone(markerRows),rightPins=structuredClone(markerPins);
    Object.assign(rightPins[0],{x:90,side:"right"});
    Object.assign(rightRows.find(([h])=>h.id==="p1")[1],{x:90,rotation:180});
    rightRows.at(-1)[1].centerX=65;
    const right={device,geometry:{uuid:"sym",pins:rightPins},source:encode(rightRows)};
    assert.deepEqual(reflow(right,moved).before.dot,[65,20,1.5]);
    rightRows.at(-1)[1].centerX=-65;
    assert.throws(()=>reflow({...right,source:encode(rightRows)},moved));
    assert.throws(()=>reflow(marked,profile));
    markerRows.at(-1)[1].centerX=15;
    assert.throws(()=>reflow({...marked,source:encode(markerRows)},settings));
    for(const corrupt of [p=>delete p.pins[9],p=>p.pins[7][0]="CHRG",p=>p.pins[3][2]=30,
                           p=>p.footprint="wrong",p=>p.pins[5][2]=51]) {
        const p=structuredClone(profile);
        corrupt(p);
        assert.throws(()=>reflow(snapshot,p),/停止/);
    }
    assert.throws(()=>reflow({...snapshot,source:snapshot.source.replace('"display":true','"display":false')},profile));
    const review={device,profile,target:"private",before,after,types};
    await assert.rejects(createStyle({...review,target:"public"},"TEST"));
    await assert.rejects(createStyle({...review,after:before},"TEST"));
    assert.equal(edits,0);
    const copy=await createStyle(review,"TEST");
    assert.equal(copy.footprintUuid,"fp-copy");
    assert.equal(edits,1);
    assert.equal(snapshot.source,encode(rows));
    assert.deepEqual(copy.pins[3],[0,-95,"bottom","GND","Undefined"]);
    assert.deepEqual(copy.pins[9],[30,-95,"bottom","EP","Undefined"]);
    const instances=[{c:{ref:"U1",symbolCopy:copy},x:0,y:0,rotation:0}];
    const plan={U1:{code:profile.code}};
    await catalog(instances,plan);
    assert.equal(instances[0].device.placementName,copy.deviceName);
    actual[0].x++;
    await assert.rejects(catalog(instances,plan),/引脚已变化/);
    placed.association.footprint.uuid="other";
    await assert.rejects(catalog(instances,plan),/绑定不符/);
    process.stdout.write(JSON.stringify(copy));
})().catch(e=>{console.error(e);process.exitCode=1;});

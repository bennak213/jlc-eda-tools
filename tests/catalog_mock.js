// Test bounded lookups with out-of-order completion and shared symbol IDs.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const code = fs.readFileSync(path.join(__dirname,"../skills/jlc-image-schematic/scripts/catalog.js"),"utf8");
const catalog = new Function("eda",code+"\nreturn catalog;");
const expected = {}, items = [];
for (let i=0;i<20;i++) {
    const ref="R"+i;
    expected[ref]={code:"C"+(i%10)};
    items.push({c:{ref},x:i,y:0,rotation:90,sub:i<10?"A":"B"});
}
let active=0, peak=0;
const calls=new Set();
async function read(key) {
    assert(!calls.has(key),key);
    calls.add(key);
    peak=Math.max(peak,++active);
    await new Promise(resolve=>setTimeout(resolve,key==="C0"?15:1));
    --active;
}
const eda={
    lib_Device:{async search(id) {
        await read(id);
        return [{supplierId:id,name:id,footprint:{name:"R"},libraryUuid:"lib",
                 symbol:{libraryUuid:"lib",uuid:"sym"+(Number(id.slice(1))%5)}}];
    }},
    lib_Symbol:{async getGeometry(uuid,lib,sub) {
        await read(lib+uuid+sub);
        return {pins:[{pinNumber:1,x:10,y:sub==="A"?1:2}]};
    }}
};
(async()=>{
    assert.equal(await catalog(eda)(items,expected),10);
    assert.equal(calls.size,20);
    assert(peak>1 && peak<=4);
    assert.equal(active,0);
    for(const i of items) {
        assert.equal(i.device.name,expected[i.c.ref].code);
        assert.deepEqual(i.libraryPins,[{pinNumber:1,x:i.x-(i.sub==="A"?1:2),y:10}]);
    }
})().catch(e=>{console.error(e);process.exitCode=1;});

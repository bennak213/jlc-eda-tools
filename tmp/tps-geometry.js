const ids=['C54320988','C3018534','C51905202','C48970891','C106051','C77456','C1591','C123518','C7419439','C23196','C22843','C25804','C31850','C23137','C25811','C25803','C15402'];
const out=[];
for(const id of ids){const d=(await eda.lib_Device.search(id,undefined,undefined,undefined,12,1)).find(x=>x.supplierId===id);if(!d)throw Error('missing '+id);const g=await eda.lib_Symbol.getGeometry(d.symbolUuid,d.libraryUuid);out.push({id,name:d.name,description:d.description,footprint:d.footprintName,manufacturer:d.manufacturer,lib:d.libraryUuid,body:g.bodyBBox,pins:g.pins.map(p=>({n:p.pinNumber,name:p.pinName,x:p.x,y:p.y}))})}
return out;

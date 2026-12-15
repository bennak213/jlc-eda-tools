const ids=['C54320988','C3018534','C48970891','C20040375','C3909119','C2175704','C701319','C17184816','C152937','C338128','C47116067','C403264','C1880697','C126297','C162008','C162005','C385913','C4292607','C54431899','C7431080','C51905202','C3349944'];
const result=[];
for(const id of ids){
try{
const m=(await eda.lib_Device.search(id,undefined,undefined,undefined,15,1)).find(x=>x.supplierId===id);
if(m)result.push({id,name:m.name,description:m.description,manufacturer:m.manufacturer,footprint:m.footprintName});
else result.push({id,error:'no exact result'});
}catch(e){result.push({id,error:String(e)})}
}
for(const query of ['52.5k','100kΩ','100nF 50V','10uH 10A']){
try{const r=await eda.lib_Device.search(query,undefined,undefined,undefined,100,1);
result.push({query,matches:r.filter(x=>x.description&&(/52.5kΩ/.test(x.description)||/100kΩ/.test(x.description)||(/100nF/.test(x.description)&&/50V/.test(x.description))||(/10uH/.test(x.description)&&/10A|12A|15A/.test(x.description)))).filter(x=>/R0603|C0603|IND-SMD/.test(x.footprintName||'')).slice(0,9).map(x=>({id:x.supplierId,name:x.name,description:x.description,footprint:x.footprintName}))})}catch(e){result.push({query,error:String(e)})}
}
return result;

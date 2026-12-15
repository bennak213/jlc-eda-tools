const terms=['52K5','0603WAF5232','0603WAF5252','RC0603FR-0752K5L','100kΩ','0603WAF1003','CL10B104KB8NNNC','GRM188R71E104KA01D','47uF 63V','47uF63V','10uH 9A'];
const out=[];
for(const t of terms){try{let r=await eda.lib_Device.search(t,undefined,undefined,undefined,30,1);out.push({term:t,items:r.slice(0,15).map(x=>({id:x.supplierId,name:x.name,description:x.description,footprint:x.footprintName}))})}catch(e){out.push({term:t,error:String(e)})}}
return out;

const terms=['CL32B226KAJNNNE','GRM32ER61E226KE15L','C1210X226K250T','C1210X226K25','HMK316ABJ225ML-TE','GRM31CL8EL225KE07L','C1206X225K101T','0603WAF2202T5E','0603WAF3303T5E','0603WAF2003T5E','0603WAJ0000T5E','0603WAF5102T5E','0603WAF1501T5E','0603B682K500CT','C0805X104K101T','0805B104K101CT','CL21B104KBCNNNC'];
const out=[];
for(const term of terms){try{const r=await eda.lib_Device.search(term,undefined,undefined,undefined,15,1);out.push({term,items:r.filter(x=>x.name===term||x.name.includes(term)).slice(0,5).map(x=>({id:x.supplierId,name:x.name,description:x.description,footprint:x.footprintName}))})}catch(e){out.push({term,error:String(e)})}}
return out;

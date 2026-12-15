const requests = [
  ['PDS760', x=>x.name==='PDS760'],
  ['47uF', x=>/47uF|47µF/i.test(x.description||'') && /63V|80V|100V/.test(x.description||'')],
  ['2.2uF',x=>/2.2uF/i.test(x.description||'')&&/100V/.test(x.description||'')],
  ['100nF',x=>/100nF|0.1uF/i.test(x.description||'')&&/100V/.test(x.description||'')],
  ['22uF',x=>/22uF/i.test(x.description||'')&&/25V|35V/.test(x.description||'')&&/1210/.test(x.footprintName||'')],
  ['6.8nF',x=>/6.8nF/i.test(x.description||'')&&/50V|100V/.test(x.description||'')&&/0603/.test(x.footprintName||'')],
  ['52.3k',x=>/52.3kΩ|52.3k/i.test(x.description||'')&&/0603/.test(x.footprintName||'')],
  ['10k',x=>/10kΩ/.test(x.description||'')&&/0603/.test(x.footprintName||'')],
  ['22k',x=>/22kΩ/.test(x.description||'')&&/0603/.test(x.footprintName||'')],
  ['330k',x=>/330kΩ/.test(x.description||'')&&/0603/.test(x.footprintName||'')],
  ['200k',x=>/200kΩ/.test(x.description||'')&&/0603/.test(x.footprintName||'')],
  ['100k',x=>/100kΩ/.test(x.description||'')&&/0603/.test(x.footprintName||'')],
  ['0Ω',x=>/0Ω|0R/.test(x.description||'')&&/0603/.test(x.footprintName||'')],
  ['10uH',x=>/10uH/i.test(x.description||'')&&/8A|9A|10A|12A|15A/.test(x.description||'')]
];
const result=[];
for(const [query,filter] of requests){
  try{
    const rows=await eda.lib_Device.search(query,undefined,undefined,undefined,100,1);
    result.push({query,total:rows.length,matches:rows.filter(filter).slice(0,8).map(x=>({id:x.supplierId,name:x.name,footprint:x.footprintName,description:x.description}))});
  }catch(e){result.push({query,error:String(e)})}
}
return result;

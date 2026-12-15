const terms = [
  'TPS54560DDAR-JSM', 'PDS760', '10uH 8A', '47uF 63V',
  '2.2uF 100V 1206', '100nF 100V 0603', '100nF 25V 0603',
  '22uF 25V 1210', '6.8nF 50V 0603', '52.3k 0603',
  '10k 0603', '22k 0603', '330k 0603', '200k 0603',
  '100k 0603', '0R 0603'
];
const out = [];
for (const term of terms) {
  try {
    const rows = await eda.lib_Device.search(term,undefined,undefined,undefined,6,1);
    out.push({term,rows:rows.map(x=>({id:x.supplierId,name:x.name,footprint:x.footprintName,description:x.description,manufacturer:x.manufacturer}))});
  } catch(e) { out.push({term,error:String(e)}); }
}
const d=(await eda.lib_Device.search('TPS54560DDAR-JSM'))[0];
out.push({symbol:await eda.lib_Symbol.getGeometry(d.symbolUuid,d.libraryUuid)});
return out;

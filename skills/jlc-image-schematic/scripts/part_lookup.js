// Read only catalog data. Do not access the current project or editor document.
const todo = [...new Set(__CLI__.args.codes)], results = {};
if (todo.length > 120 || todo.some(c => !/^C[1-9][0-9]{0,11}$/.test(c))) throw Error("立创编号无效");
async function worker() {
  while (todo.length) {
    const code = todo.shift();
    try {
      const list = await eda.lib_Device.search(code, undefined, undefined, undefined, 30, 1);
      const exact = list.filter(d => d.supplierId === code && d.name && d.libraryUuid && d.symbol?.uuid);
      if (exact.length !== 1) { results[code] = {error: exact.length ? "多条匹配" : "未匹配"}; continue; }
      const d = exact[0];
      const fields=d.otherProperty || {};
      results[code] = {code, model:d.name, maker:d.manufacturer || fields.Manufacturer,
                       package:d.footprint?.name || fields["Supplier Footprint"],
                       spec:d.description || fields.Description || fields["LCSC Part Name"],
                       categories:d.classification, datasheet:fields.Datasheet};
    } catch { results[code] = {error:"查询失败"}; }
  }
}
await Promise.all([worker(),worker(),worker()]);
return results;

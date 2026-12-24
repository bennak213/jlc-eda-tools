// Only read device catalog entries. All input is data.
const terms = [...new Set(__CLI__.args.terms)], res = Object.create(null);
async function worker() {
    while (terms.length) {
        const t = terms.shift();
        const rows = await eda.lib_Device.search(t,undefined,undefined,undefined,30,1);
        res[t] = {rows:rows.map(d=>({code:d.supplierId,n:d.name,p:d.footprint?.name,
            desc:d.description,brand:d.manufacturer,lib:d.libraryUuid,s:d.symbol?.uuid}))};
    }
}
await Promise.all([worker(),worker(),worker()]);
return {res};

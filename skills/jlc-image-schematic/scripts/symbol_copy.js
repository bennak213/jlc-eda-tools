// Loaded only by symbol_style.py after a version-specific confirmation.
// Never edit the source, an existing variant or an open schematic.
async function createStyle(review,version) {
    const {profile,target}=review;
    const live=await symbolSnapshot(profile);
    const {before,after,types}=reflow(live,profile);
    const same=(x,y)=>x===y || (!!x && !!y && typeof x==="object" && typeof y==="object" &&
          Object.keys(x).length===Object.keys(y).length &&
          Object.keys(x).every(k=>Object.hasOwn(y,k) && same(x[k],y[k])));
    const check=(ok,detail)=>{if (!ok) throw Error("停止创建副本，请先回读 "+detail);};
    const sym=eda.lib_Symbol,dev=eda.lib_Device;
    const d=live.device;
    check(target && target===await eda.lib_LibrariesList.getPersonalLibraryUuid() &&
          target!==d.symbol.libraryUuid && target!==d.libraryUuid && same(d,review.device) &&
          same(before,review.before) && same(after,review.after) && same(types,review.types),"源器件或目标库已变化");
    const deviceName=profile.name+"_FUNC_"+version;
    const symbolUuid=await sym.copy(d.symbol.uuid,d.symbol.libraryUuid,target,[],deviceName);
    check(symbolUuid && symbolUuid!==d.symbol.uuid,"符号复制失败");
    const copy=await sym.get(symbolUuid,target);
    check(copy?.name===deviceName && copy.libraryUuid===target && copy.uuid===symbolUuid,symbolUuid);
    const snapshot=async()=>({
        device:{...d,symbol:{uuid:symbolUuid,libraryUuid:target}},
        geometry:await sym.getGeometry(symbolUuid,target),
        source:await sym.getDocumentSource(symbolUuid,target)
    });
    // In 4.1.128 the library source contains placeholders the live symbol
    // editor does not use. Work from the open copy and guard every write.
    const tabs=eda.dmt_EditorControl,files=eda.sys_FileManager;
    const tab=await sym.openInEditor(symbolUuid,target);
    check(tab && await tabs.waitForDocumentReady(tab,30000),symbolUuid+" 未就绪");
    async function guard() {
        const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
        check(doc?.documentType===2 && doc.uuid===symbolUuid && doc.tabId===tab &&
              doc.parentLibraryUuid===target,"活动符号已变化");
    }
    const open=await snapshot();
    await guard();
    open.source=await files.getDocumentSource();
    const candidate=reflow(open,profile);
    check(same(candidate.before,before) && same(candidate.after,after) && same(candidate.types,types),symbolUuid);
    await guard();
    check(await files.setDocumentSource(candidate.edited),symbolUuid+" 写入失败");
    await guard();
    const pinsNow=await eda.sch_PrimitivePin.getAll();
    check(pinsNow.length===Object.keys(after.pins).length &&
          new Set(pinsNow.map(p=>String(p.pinNumber))).size===pinsNow.length &&
          pinsNow.every(p=>{
              const [x,y,side,name]=after.pins[p.pinNumber] || [];
              return p.x===x && p.y===y && p.pinName===name && p.pinType===types[p.pinNumber] &&
                     p.rotation==={left:180,right:0,top:90,bottom:270}[side];
          }),symbolUuid+" 编辑器脚号或引脚位置不符");
    await guard();
    check(await eda.sch_Document.save(),symbolUuid+" 保存失败");
    const actual=reflow(await snapshot(),profile);
    check(same(actual.before,after) && same(actual.types,types),symbolUuid+" 引脚回读失败");
    const deviceUuid=await dev.copy(d.uuid,d.libraryUuid,target,[],deviceName);
    check(deviceUuid && deviceUuid!==d.uuid,"器件复制失败 "+symbolUuid);
    const fresh=await dev.get(deviceUuid,target);
    check(fresh?.uuid===deviceUuid && fresh.libraryUuid===target && fresh.name===deviceName,deviceUuid);
    // Device.copy can bring its own duplicate footprint. Compare every pad,
    // including shared pad numbers, before keeping that exact association.
    const footprint=fresh.association?.footprint;
    check(footprint?.uuid && footprint.libraryUuid,deviceUuid+" 无封装");
    if (footprint.uuid!==d.footprint.uuid || footprint.libraryUuid!==d.footprint.libraryUuid) {
        async function pads(fp) {
            const src=await eda.lib_Footprint.getDocumentSource(fp.uuid,fp.libraryUuid);
            check(src,"封装无法读取 "+fp.uuid);
            return src.trim().split(/\r?\n/).flatMap(line=>{
                const i=line.indexOf("||");
                return JSON.parse(line.slice(0,i)).type==="PAD" ?
                    [JSON.parse(line.slice(i+2).replace(/\|$/,""))] : [];
            });
        }
        const oldPads=await pads(d.footprint);
        check(oldPads.length && same(oldPads,await pads(footprint)),deviceUuid+" 封装焊盘变化");
    }
    check(await dev.modify(deviceUuid,target,undefined,undefined,{symbolUuid}),deviceUuid+" 绑定失败");
    const pins=Object.fromEntries(Object.entries(after.pins).map(([n,p])=>[n,[...p,types[n]]]));
    const binding={deviceName,deviceUuid,symbolUuid,libraryUuid:target,code:profile.code,
        model:profile.name,footprint:profile.footprint,footprintUuid:footprint.uuid,
        footprintLibraryUuid:footprint.libraryUuid,pins};
    await readCopy(binding,profile.code);
    return binding;
}

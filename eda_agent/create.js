// Appended only after the user's versioned confirmation. Never modify a source document.
async function createPersonal(review,version) {
    const before=await inspect(review.input);
    requirePart(same(before,review.snapshot),"源器件或个人库发生变化，需重新核对");
    const {device:d,target,code,part,geom}=before;
    const name=part+"_REF_"+version;
    const dev=eda.lib_Device, sym=eda.lib_Symbol, fp=eda.lib_Footprint;
    const already=await dev.search(name,target,undefined,undefined,30,1);
    requirePart(!already.some(c=>c.name===name),"个人库中已存在同名器件，请先核对");
    const id=await dev.copy(d.uuid,d.libraryUuid,target,[],name);
    requirePart(id && id!==d.uuid,"器件复制结果不明，请检查个人库");
    const verify=async()=>{
        const copy=await dev.get(id,target);
        requirePart(copy?.uuid===id && copy.libraryUuid===target && copy.name===name &&
            copy.property?.supplierId===code && copy.property.manufacturerId===part,
            "器件副本属性不符 "+id);
        return copy.association;
    };
    const first=await verify();
    // Some versions of Device.copy already copy both children. Reuse these only
    // after checking that they belong to the intended library and match the source.
    async function child(link,original,api) {
        const uuid=(link?.libraryUuid===target && link.uuid && link.uuid!==original.uuid)
            ? link.uuid : await api.copy(original.uuid,original.libraryUuid,target,[],name);
        requirePart(uuid && uuid!==original.uuid,"未成功复制符号或封装 "+id);
        const info=await api.get(uuid,target);
        requirePart(info?.uuid===uuid && info.libraryUuid===target,"副本未归属目标个人库 "+id);
        return {uuid,libraryUuid:target,name:info.name};
    }
    const symbol=await child(first.symbol,before.symbol,sym);
    const footprint=await child(first.footprint,before.footprint,fp);
    const matches=async(s,f)=>same(geom,JSON.parse(JSON.stringify(await geometry(s,f))));
    requirePart(await matches(symbol,footprint),"副本引脚、焊盘或外框变化 "+id);
    if(first.symbol?.uuid!==symbol.uuid || first.footprint?.uuid!==footprint.uuid) {
        requirePart(same(first,await verify()) && target===await eda.lib_LibrariesList.getPersonalLibraryUuid(),
            "副本绑定或目标已改变 "+id);
        requirePart(await dev.modify(id,target,undefined,undefined,
            {symbolUuid:symbol.uuid,footprintUuid:footprint.uuid}),"副本关联失败 "+id);
    }
    const saved=await verify();
    requirePart(saved.symbol?.uuid===symbol.uuid && saved.symbol.libraryUuid===target &&
        saved.footprint?.uuid===footprint.uuid && saved.footprint.libraryUuid===target &&
        await matches(saved.symbol,saved.footprint),"最终回读不符 "+id);
    return {deviceUuid:id,deviceName:name,libraryUuid:target,code,model:part,footprint:before.footprint.name,
        symbolUuid:symbol.uuid,footprintUuid:footprint.uuid,footprintLibraryUuid:target,
        pins:Object.fromEntries(geom.pins.map(p=>[p.number,[p.x,p.y,p.side,p.name,p.direction]]))};
}

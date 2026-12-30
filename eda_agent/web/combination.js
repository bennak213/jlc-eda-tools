"use strict";
// Keep the selection when the search text or active category changes.
function comboError(msg){
 const el=$('#formerror');
 el.textContent=msg;el.hidden=!msg;
 if(msg)el.scrollIntoView({block:'nearest'});
}
async function comboTask(btn,caption,fn,onError=comboError){
 const old=btn.textContent;
 comboError('');
 btn.disabled=$('#submit').disabled=$('#cancel').disabled=$('#close').disabled=true;
 btn.textContent=caption;
 try{await fn()}
 catch(e){onError(e.message)}
 finally{
  btn.textContent=old;
  btn.disabled=$('#submit').disabled=$('#cancel').disabled=$('#close').disabled=false;
 }
}
const comboOption=(id,text)=>`<option value="${safe(id)}">${safe(text)}</option>`;
function comboList(items,usbId,ai){
 return items.map(p=>{
  const alt=parts.filter(a=>moduleIds.has(a.id)&&a.part.split('-')[0]===p.part.split('-')[0]);
  const missing=p.id===usbId?'已选 Type-C 输入框 · 16 脚':ai&&p.refs.length?'AI 生成模块 · 选择下方参考图':alt.length?'无对应模块，已验收料号为 '+alt.map(a=>a.code).join('、'):'无已验收模块';
  return `<div class="chosenPart"><div><b>${safe(p.part)}</b>　<small>${safe(p.code)}</small></div>
   <select aria-label="${safe(p.part)} 模块版本" data-version="${p.id}" ${p.modules.length?'':'disabled'}>
   ${p.modules.map(m=>comboOption(m.sha,m.name+' · v'+m.version)).join('')||comboOption('',missing)}</select>
   <button type="button" data-remove="${p.id}">移除</button></div>`;
 }).join('');
}
function setupDrafts(data){
 const box=$('#aiDrafts');
 if(!data.ai)return {sync(){},read(){return {}}};
 const rows=data.items.filter(p=>p.refs.length);
 box.innerHTML=`<p class="sub">按参考图生成外围和接线，跨框连接以联动图为准。可在上方逐项选择复用已验收版本。缺料时按规格或完整型号在嘉立创器件库检索。</p>
 ${rows.map(p=>`<div class="draftItem" data-draft="${p.id}">
  <div><a class="draftPhoto" target="_blank" rel="noreferrer" title="查看原图"><img alt="${safe(p.part)} 参考图"></a>
   <a class="draftPdf" target="_blank" rel="noreferrer">查看原始资料 ↗</a></div>
  <div><b>${safe(p.part)}</b>　<small>${safe(p.code)}</small>
   <div class="draftInputs">
    <select class="draftFig" aria-label="${safe(p.part)} 参考图">${p.refs.map(r=>comboOption(r.id,'第 '+r.page+' 页 · '+r.title+(r.warning?'（需核对）':''))).join('')}</select>
    <select class="draftEngine" aria-label="${safe(p.part)} 生成方式"></select>
   </div>
   <label class="verifyFig" hidden><input type="checkbox" class="verified"><span></span></label>
   <p class="draftNote sub"></p>
   <div class="draftInputs charge" hidden>
    <select aria-label="充电电流" class="current"><option value="">选择充电电流</option><option value="400">400 mA · RISET 1 kΩ</option><option value="1000">1 A · 不装 RISET</option></select>
    <select aria-label="电池温度检测" class="ntc"><option value="">选择 NTC 接法</option><option value="external">外接 10 kΩ B3380 热敏电阻</option><option value="fixed">固定 10 kΩ 下拉 · 不测温</option></select>
   </div>
   <textarea class="goal" rows="2" maxlength="500" aria-label="${safe(p.part)} 生成要求" placeholder="留空按图中默认接法生成。也可填写输入、输出、负载和可选引脚要求。"></textarea>
   <div class="transfer" hidden>
    <button type="button" class="makeBrief">获取任务说明</button>
    <a class="getPhoto" download="${safe(p.code)}-reference.png">下载参考图</a>
    <textarea class="promptText" hidden readonly rows="4" aria-label="复制任务说明"></textarea>
    <textarea class="replyText" rows="3" maxlength="40000" aria-label="AI 返回的 JSON" placeholder="粘贴其他 AI 返回的完整 JSON 方案"></textarea>
   </div>
  </div></div>`).join('')}
 <div class="hint" id="modelConsent" hidden><label><input type="checkbox" id="aiConsent">同意本次在需要调用模型时，将所选参考图片、该器件型号和编号、引脚名、候选外围料及填写的要求发给 ${safe(data.model)}。服务可能转发给上游模型并产生费用。</label>
 ${data.cache?'<small>不勾选授权时只查方案缓存，未命中会暂停。</small><label class="checkLine"><input id="skipCache" type="checkbox">跳过缓存，重新生成</label>':'<small>方案缓存已关闭</small>'}</div>`;
 const items=[...box.querySelectorAll('.draftItem')];
 const sync=()=>{
  items.forEach(el=>{
   const paired=$('#comboMode').value==='pd'&&[data.pd.usb,data.pd.chip].includes(+el.dataset.draft);
   el.hidden=paired||!!box.parentElement.querySelector('[data-version="'+el.dataset.draft+'"]').value;
  });
  box.hidden=!['ai','pd'].includes($('#comboMode').value)||items.every(el=>el.hidden);
  $('#modelConsent').hidden=!items.some(el=>!el.hidden&&el.querySelector('.draftEngine').value==='vision');
  $('#aiConsent').checked=false;
 };
 const readItem=(el,i)=>{
  const get=cls=>el.querySelector('.'+cls).value;
  const engine=get('draftEngine'),r=rows[i].refs.find(f=>f.id===+get('draftFig'));
  if(r.warning&&!el.querySelector('.verified').checked)throw Error('请先核对 '+rows[i].part+' 的参考图适用性');
  if(!el.querySelector('.charge').hidden&&(!get('current')||!get('ntc')))throw Error('请明确选择充电电流和 NTC 接法');
  return {figure:r.id,token:r.token,checked:r.warning?r.token:'',engine,goal:get('goal').trim(),current:get('current'),ntc:get('ntc')};
 };
 items.forEach((el,i)=>{
  const p=rows[i],q=cls=>el.querySelector('.'+cls),fig=q('draftFig'),engine=q('draftEngine');
  const ref=()=>p.refs.find(r=>r.id===+fig.value);
  const clear=()=>{q('promptText').hidden=true;q('promptText').value=q('replyText').value='';sync()};
  engine.onchange=()=>{
   const local=engine.value==='local',paste=engine.value==='paste';
   q('draftNote').textContent=local?ref().preset:paste?
    (data.model?'':'未配置视觉模型。')+'请选择嘉立创窗口获取真实引脚，把任务说明和参考图一起交给支持图片的 AI，再将结果粘贴到下方。软件不会自动发送资料。':
    '请核对参考图。模型将读取电路并按真实引脚生成方案，关键条件不明时会暂停。';
   q('charge').hidden=!local||p.code!=='C19191089';
   q('goal').hidden=local;q('transfer').hidden=!paste;
   sync();
  };
  fig.onchange=()=>{
   const r=ref();
   q('draftPhoto').href=q('getPhoto').href=el.querySelector('img').src='/api/figure/'+r.id;
   q('draftPdf').href='/api/pdf/'+r.ref+'#page='+r.page;
   q('verifyFig').hidden=!r.warning;q('verified').checked=false;
   q('verifyFig').querySelector('span').textContent=r.warning+'。我已核对图中接法适用于 '+p.part+'。';
   engine.innerHTML=(r.preset?comboOption('local',p.code==='C2840392'?'本地预设 · 5 V 纯供电':'本地预设 · 不调用模型'):'')+
    (data.model?comboOption('vision','视觉模型 · 按图生成'):'')+comboOption('paste','其他 AI · 回填方案');
   clear();engine.onchange();
  };
  q('verified').onchange=sync;
  q('goal').oninput=clear;
  q('makeBrief').onclick=e=>comboTask(e.currentTarget,'正在读取引脚…',async()=>{
   const session=$('#comboSession').value;
   if(!session||$('#comboSession').disabled)throw Error('请先选择嘉立创窗口');
   const draft=readItem(el,i);
   el.inert=true;
   try{
    const brief=await api('combo/brief',{id:p.id,session,draft});
    q('promptText').value=brief.prompt;q('promptText').hidden=false;
   }finally{el.inert=false}
   q('promptText').focus();q('promptText').select();
  });
  fig.onchange();
 });
 return {sync,read(onlyIds){
  const drafts={};
  items.forEach((el,i)=>{
   if(el.hidden||(onlyIds&&!onlyIds.includes(rows[i].id)))return;
   const draft=readItem(el,i);
   if(draft.engine==='paste'){
    draft.answer=el.querySelector('.replyText').value.trim();
    if(!draft.answer){
     const local=el.querySelector('.draftEngine option[value="local"]');
     const hint=local?'可改选「'+local.textContent+'」直接预览。':'先点「获取任务说明」，将说明和参考图交给支持图片的 AI，再粘贴返回的 JSON。';
     throw Error(rows[i].part+' 选用了「其他 AI · 回填方案」，尚未填写结果。'+hint);
    }
   }
   drafts[rows[i].id]=draft;
  });
  if(!Object.keys(drafts).length&&$('#comboMode').value!=='pd')throw Error('请在上方至少选择一个 AI 生成模块');
  const refresh=!!$('#skipCache')?.checked;
  const cacheOnly=Object.values(drafts).some(d=>d.engine==='vision')&&!$('#aiConsent').checked;
  if(cacheOnly&&(!data.cache||refresh))throw Error('请核对本次使用的模型及发送内容');
  return {drafts,consent:$('#aiConsent').checked?data.model:'',refresh,cacheOnly};
 }};
}
async function openCombo(){
 const ids=[...picked];
 if(!ids.length){dlg.close();return}
 const data=await api('combo/options',{ids});
 const full=data.items.every(p=>p.modules.length);
 popup('同页放置 · '+ids.length+' 个器件',`
  <div id="setup">
  ${data.modelError?'<p class="hint">视觉模型不可用。'+safe(data.modelError)+'。可在「API 与缓存设置」修改。</p>':''}
  ${comboList(data.items,data.usbId,data.ai)}
  <label class="field">放置方式<select id="comboMode">
   ${data.pd?comboOption('pd','组合模块 · Type-C + CH224A 快充取电'):''}
   ${data.powerPair?comboOption('power','组合供电 · TP4056 + TPS63070RNMR，共用电池和地'):''}
   ${full?comboOption('modules','完整模块 · 默认各框独立，可在联动图连接'):''}
   ${data.ai?comboOption('ai','AI 生成模块 · 按参考图选料、布局及布线'):''}
   ${comboOption('symbols','仅放器件 · 分框摆放，不连线')}</select></label>
  <section id="flowBoard" hidden></section>
  <div id="aiDrafts" hidden></div>
  <div id="powerSetting" class="hint">
   <label><input type="checkbox" id="withTypeC" checked ${data.usbId?'disabled':''}>${data.usbId?'使用已选的':'增加'} 16 脚 Type-C 纯供电输入框 · 5 V</label>
   <p>单节 4.2 V 电池，约 400 mA 充电，红绿双灯，TEMP 接地。稳压目标 5 V / 1 A，常开、轻载节能，PG 引出。</p>
   <p>输入与输出分网。电池直接带载会影响充满判断，请使用带保护的电池。</p>
  </div>
  <p id="symbolHint" class="hint">放置嘉立创原始器件，引脚留空。要生成模块，请先为缺图的器件框选参考电路，或从本次清单移除这些器件。</p>
  <div class="comboTarget">
   <label class="field">嘉立创窗口<select id="comboSession" disabled><option>正在读取窗口…</option></select></label>
   <label class="field" id="prefixBox">网名前缀<input id="comboPrefix" maxlength="5" value="${data.powerPair?'P2':'M'}"></label>
  </div>
  <p class="sub">预检需要打开空白原理图页。<span id="aiTip">仅预览草稿会读取器件库，按空白 A4 排版，不绑定图页。</span>核对后再写入。</p>
  <div class="comboActions"><button type="button" id="aiSketch" disabled>仅预览草稿</button>
   <button type="button" id="comboPreview" class="primary" disabled>预检并预览</button></div>
  </div><div id="reviewCombo" hidden></div>`,null,null,true);
 const setup=$('#setup'),mode=$('#comboMode'),sessions=$('#comboSession'),preview=$('#comboPreview');
 const selects=[...setup.querySelectorAll('[data-version]')];
 const draftOptions=setupDrafts(data);
 const flow=createFlow(data,mode,selects,draftOptions);
 for(const s of selects)s.onchange=()=>{draftOptions.sync();flow.reset()};
 for(const el of setup.querySelectorAll('.draftEngine,.draftFig'))el.addEventListener('change',flow.reset);
 for(const btn of setup.querySelectorAll('[data-remove]')){
  btn.onclick=()=>{picked.delete(+btn.dataset.remove);updateSelection();openCombo().catch(e=>comboError(e.message))};
 }
 mode.onchange=()=>{
  const power=mode.value==='power',loose=mode.value==='symbols';
  const automatic=['ai','pd'].includes(mode.value);
  $('#aiDrafts').hidden=!automatic;
  $('#aiTip').hidden=$('#aiSketch').hidden=loose;
  preview.textContent=automatic?'生成并预检目标页':'预检并预览';
  if($('#aiConsent'))$('#aiConsent').checked=false;
  $('#powerSetting').hidden=!power;$('#symbolHint').hidden=!loose;$('#prefixBox').hidden=loose;
  selects.forEach((s,i)=>{
   const p=data.items[i],prev=s.value;
   if(mode.value==='pd'&&[data.pd.chip,data.pd.usb].includes(p.id))s.innerHTML=comboOption('','已联动 · Type-C + CH224A');
   else if(power&&p.id===data.usbId)s.innerHTML=comboOption('','已选 Type-C 输入框 · 16 脚');
   else if(p.modules.length||p.refs.length){
    s.innerHTML=p.modules.map(m=>comboOption(m.sha,m.name+' · v'+m.version)).join('')+
     (automatic&&p.refs.length?comboOption('','AI 生成模块 · 选择下方参考图'):'');
    if(power)s.value=p.modules.find(m=>Object.hasOwn(data.preset,m.sha)).sha;
    else if(prev&&p.modules.some(m=>m.sha===prev))s.value=prev;
    if(loose&&!p.modules.length)s.innerHTML=comboOption('','仅放器件');
   }
   s.disabled=power||loose||s.options.length<2;
  });
  if(mode.value==='ai'&&selects.every(s=>s.value))selects[data.items.findIndex(p=>p.refs.length)].value='';
  draftOptions.sync();
  flow.reset();
 };
 mode.onchange();
 const generate=(btn,sketch)=>comboTask(btn,sketch?'生成草稿…':'核对图页和库器件…',async()=>{
  const selection={ids,sketch,mode:mode.value,versions:selects.map(s=>s.value),session:sessions.value,
    prefix:$('#comboPrefix').value.trim(),typec:mode.value==='power'&&$('#withTypeC').checked};
  Object.assign(selection,flow.read());
  if(['ai','pd'].includes(mode.value))Object.assign(selection,draftOptions.read());
  setup.inert=true;
  try{
   const review=await api('combo/preview',selection);
   if($('#skipCache'))$('#skipCache').checked=false;
   flow.accept(review);showCombination(review);
  }
  finally{setup.inert=false;if($('#aiConsent'))$('#aiConsent').checked=false}
 });
 preview.onclick=()=>generate(preview,false);
 $('#aiSketch').onclick=e=>generate(e.currentTarget,true);
 const available=await api('combo/sessions',{});
 sessions.innerHTML=(available.length===1?'':comboOption('',available.length?'请选择窗口':'未连接嘉立创，请打开工程后重试'))+
  available.map(s=>comboOption(s.id,s.name+' · '+s.id.slice(0,8))).join('');
 const sessionChanged=()=>{preview.disabled=$('#aiSketch').disabled=!sessions.value};
 sessions.onchange=()=>{sessionChanged();draftOptions.sync();flow.reset()};
 sessions.disabled=!available.length;sessionChanged();
}
function showCombination(r){
 const d=r.dest,review=$('#reviewCombo');
 const target=r.sketch?'方案草稿 · A4 横向':[d.projectName,d.board,d.schematic,d.pageName].map(safe).join(' / ');
 $('#setup').hidden=true;review.hidden=false;
 review.innerHTML=`<div class="comboSummary"><b>${target}</b><span>${r.frames} 个框 · ${r.parts} 件 · 耗时 ${r.elapsed} 秒</span></div>
  <small>${r.sketch?'未绑定工程，不可写入。返回设置可编辑联动并预检空白目标页。':'图页 '+safe(d.page)+'　版本 '+safe(r.version)}</small>
  <p class="sub" id="callStats">模型调用 ${r.generation.calls} 次 · 复用缓存 ${r.generation.hits} 次</p>
  <div class="comboCanvas"><img id="comboImage" alt="组合图核对预览，点击放大"></div>
  ${r.warnings.length?'<div class="hint">'+r.warnings.map(safe).join('<br>')+'</div>':''}
  <details open><summary>方案与接线</summary>
   ${r.decisions.filter(x=>!x.startsWith('位号映射')).map(x=>'<p>'+safe(x)+'</p>').join('')}</details>
  <details><summary>器件清单、命名网络及资料来源</summary>
   <table><thead><tr><th>位号</th><th>立创编号</th><th>规格</th><th>装配</th></tr></thead>
   <tbody>${r.bom.map(row=>'<tr><td>'+row.map(safe).join('</td><td>')+'</td></tr>').join('')}</tbody></table>
   ${Object.entries(r.nets).map(([n,ps])=>'<p><b>'+safe(n)+'</b>　'+ps.map(safe).join(' · ')+'</p>').join('')}
   <p>NC　${r.nc.map(safe).join(' · ')||'无'}</p>
   ${r.sources.map(s=>'<p>'+safe(s)+'</p>').join('')}</details>
  ${r.sketch?'<div class="comboActions"><button type="button" id="comboBack">返回设置</button></div>':`<div id="comboApprove">
   <label class="field">核对图页和接线后，请输入 <b>${safe(r.action)}</b>
   <input id="comboReply" autocomplete="off" spellcheck="false" placeholder="手动输入本版确认口令"></label>
   <div class="comboActions"><button type="button" id="comboBack">修改方案</button>
   <button type="button" class="primary" id="comboDraw" disabled>一键放置并保存</button></div></div>`}`;
 const img=$('#comboImage'),reply=$('#comboReply'),draw=$('#comboDraw'),back=$('#comboBack');
 img.src=r.image;img.onclick=()=>img.classList.toggle('zoomed');
 dlg.scrollTop=0;
 back.onclick=()=>{comboError('');review.hidden=true;review.replaceChildren();$('#setup').hidden=false;dlg.scrollTop=0};
 if(r.sketch)return;
 reply.oninput=()=>{draw.disabled=reply.value.trim()!==r.action};
 draw.onclick=()=>comboTask(draw,'正在放置和回读…',async()=>{
  reply.disabled=back.disabled=true;
  const res=await api('combo/draw',{ticket:r.ticket,reply:reply.value.trim()});
  img.src=res.image;
  $('#heading').textContent='已保存 · '+d.pageName;
  $('#comboApprove').remove();
  review.insertAdjacentHTML('afterbegin',`<div class="hint">已回读 ${res.parts} 件，耗时 ${res.elapsed} 秒，本页 DRC 记录 ${res.warnings} 条。<br>${safe(res.folder)}</div>`);
  picked.clear();updateSelection();dlg.scrollTop=0;
 }).finally(()=>{draw.disabled=true;back.disabled=false});
}
$('#combine').onclick=()=>run('核对已选器件和模块版本',async()=>{
 try{await openCombo()}catch(e){if(!dlg.open)throw e;comboError(e.message)}
});

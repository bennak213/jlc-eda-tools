"use strict";
const $=s=>document.querySelector(s);
const safe=v=>String(v??'').replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]));
const icons={
 chip:"M5 5H19V19H5ZM9 9H15V15H9ZM9 2V5M15 2V5M9 19V22M15 19V22M2 9H5M2 15H5M19 9H22M19 15H22",
 plus:"M12 4V20M4 12H20",search:"M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0M15 15l6 6",
 file:"M5 2H14L19 7V22H5ZM14 2V8H19M9 12H15M9 16H15",
 edit:"M14 5L19 10M4 16L17 3L21 7L8 20L3 21Z",down:"M12 3V16M6 10L12 16L18 10M3 16V21H21V16",
 stack:"M2 7L12 2L22 7L12 12ZM2 12L12 17L22 12M2 17L12 22L22 17",
 close:"M5 5L19 19M5 19L19 5",full:"M3 9V3H9M15 3H21V9M3 15V21H9M21 15V21H15",
 globe:"M22 12a10 10 0 1 1-20 0a10 10 0 1 1 20 0M2 12H22M12 2C6 8 6 16 12 22C18 16 18 8 12 2Z",
 crop:"M6 2V18H22M2 6H18V22",tick:"M22 12a10 10 0 1 1-20 0a10 10 0 1 1 20 0M7 12l3 3 7-7",
 minus:"M4 12H20",back:"M20 12H4M11 5L4 12L11 19",
 checklist:"M3 6L5 8L9 4M12 6H21M3 13L5 15L9 11M12 13H21M4 20H8M12 20H21"
};
const icon=k=>`<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><path d="${icons[k]}"/></svg>`;
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));
const key=$('[name=local-key]').content;
let parts=[],vendors={},item=null,current=null,tab='figures',zoom=1,timer,latest=0;
const dlg=$('#modal'),panel=$('#panel');
function toast(text){
 clearTimeout(timer);$('#toast').textContent=text;$('#toast').hidden=false;
 timer=setTimeout(()=>$('#toast').hidden=true,4700);
}
async function run(msg,fn){
 $('#busy').hidden=false;$('#progress').textContent=msg;
 try{return await fn()}catch(e){toast(e.message)}
 finally{$('#busy').hidden=true}
}
async function api(route,data){
 const file=data instanceof File;
 const res=await fetch('/api/'+route,data===undefined?{}:{method:'POST',headers:{'X-Local-Key':key,
  'Content-Type':file?'application/pdf':'application/json'},body:file?data:JSON.stringify(data)});
 const obj=await res.json();
 if(!res.ok)throw Error(obj.error||"操作失败");
 return obj;
}
function popup(title,content,ok,handler,wide=false){
 $('#heading').textContent=title;$('#content').innerHTML=content;$('#formerror').hidden=true;
 dlg.classList.toggle('wide',wide);$('#submit').hidden=!ok;$('#submit').textContent=ok||'';
 $('#cancel').textContent=ok?'取消':'关闭';$('#submit').disabled=false;
 $('#form').onsubmit=async e=>{
    e.preventDefault();if(!handler||$('#submit').disabled)return;
    const q=Object.fromEntries(new FormData(e.target));$('#submit').disabled=true;$('#submit').textContent='处理中…';
    $('#formerror').hidden=true;
    $('#close').disabled=$('#cancel').disabled=true;
    try{await handler(q);dlg.close()}catch(error){$('#formerror').textContent=error.message;$('#formerror').hidden=false}
    finally{$('#close').disabled=$('#cancel').disabled=$('#submit').disabled=false;$('#submit').textContent=ok||''}
 };
 if(!dlg.open)dlg.showModal();
}
$('#close').onclick=$('#cancel').onclick=()=>dlg.close();
dlg.oncancel=e=>{if($('#submit').disabled)e.preventDefault()};
function fields(label,name,value='',attr=''){
 return `<label class="field">${safe(label)}<input autocomplete="off" name="${name}" value="${safe(value)}" ${attr}></label>`;
}
const groupIcons={
 all:'M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z',
 dcdc:'M13 2L4 14H11L10 22L20 9H13Z',
 ldo:'M2 12H7M17 12H22M7 6H17V18H7ZM10 9H14M12 18V22',
 battery:'M3 6H19V18H3ZM22 10V14M8 12H14M11 9V15',
 mcu:icons.chip,interface:'M8 3V8M16 3V8M5 8H19V12A7 7 0 0 1 5 12ZM12 19V22',
 communication:'M3 7H21L17 3M21 17H3L7 21M21 7L17 11M3 17L7 13',
 analog:'M3 10H6M3 15H6M6 3V21L19 12ZM19 12H22M9 10H12M10.5 8.5V11.5M9 14H12',
 driver:'M5 6L17 12L5 18ZM17 5V19M2 12H5M17 12H22',
 sensor:'M4 4Q-2 12 4 20M20 4Q26 12 20 20M8 7Q4 12 8 17M16 7Q20 12 16 17M15 12A3 3 0 1 1 9 12A3 3 0 1 1 15 12',
  other:'M3 6H10L12 8H21V20H3Z'
};
for(const [id,path] of Object.entries(groupIcons))icons[id]=path;
let categories={},group='all';
const picked=new Set();
let moduleIds=new Set(),usbIds=new Set(),aiIds=new Set();
const hasDraft=p=>aiIds.has(p.id);
let selectionGroup=null;
function updateSelection(){
 $('#pickedCount').textContent=picked.size;
 // Update only the checkboxes in view to preserve the sidebar scroll position.
 for(const input of document.querySelectorAll('#parts [data-pick]')){
  input.checked=picked.has(+input.dataset.pick);
 }
 if(!$('#selectionPage').hidden)renderSelection();
}
function renderSelection(){
 const byId=new Map(parts.map(p=>[p.id,p]));
 const rows=[...picked].map(id=>byId.get(id)).filter(Boolean);
 const n=rows.length,ready=rows.filter(p=>moduleIds.has(p.id)).length;
 const missing=rows.filter(p=>!p.code).length;
 const generating=rows.filter(hasDraft).length;
 $('#selectionStats').textContent=n?['已选 '+n+' 个器件',ready?ready+' 个完整模块':'',generating?generating+' 个可用 AI 生成':''].filter(Boolean).join(' · '):'';
 $('#combine').disabled=!n||!!missing||n>64;
 $('#openFlow').hidden=n<2||!!missing||n>64;
 $('#unpick').disabled=!n;
 $('#nothingPicked').hidden=!!n;
 $('#pickedTable').hidden=$('#selectionHint').hidden=!n;
 $('#selectionHint').textContent=n>64?'一次最多放置 64 个器件，请减少选择。':
  missing?'有 '+missing+' 个器件缺少立创编号。点击型号进入资料页，补齐编号后即可放置。':
  rows.filter(p=>hasDraft(p)&&!moduleIds.has(p.id)).length>12?'一次最多生成 12 个 AI 草稿，请分批勾选。也可选择「仅放器件」。':
  rows.some(p=>!hasDraft(p)&&!moduleIds.has(p.id)&&!usbIds.has(p.id))?'有器件缺少参考图。点击型号从手册框选应用电路，或移除该条目后继续生成。':
  rows.some(p=>p.code==='C2840392')&&rows.some(p=>p.code==='C42459160')?'打开「联动图」核对 Type-C + CH224A 快充组合，选择请求电压和 PG 接法。':
  rows.some(p=>usbIds.has(p.id))?'16 脚 Type-C 座可按图生成，也可与 C16581、C109322 一起勾选，作为组合供电的输入框。':
  generating&&rows.every(p=>hasDraft(p)||moduleIds.has(p.id))?'点「同页放置」选择参考图和参数。AI 生成的外围和接线先供核对，可在联动图中连接不同模块。':
  '点击型号查看资料。选择「同页放置」后可配置模块和预览接线，核对确认后才会写入原理图。';
 $('#pickedRows').innerHTML=rows.map(p=>{
  const status=!p.code?'待补编号':moduleIds.has(p.id)?'完整模块':usbIds.has(p.id)?'供电接口':hasDraft(p)?'AI 生成模块':'仅放器件';
  return `<tr>
   <td><div class="partInfo"><span class="chip">${icon(Object.hasOwn(groupIcons,p.category)?p.category:'chip')}</span>
    <div><button class="openPart" data-detail="${p.id}">${safe(p.part)}</button>
    <small>${safe(vendors[p.vendor]||p.vendor||'厂商未填写')}</small></div></div></td>
   <td data-label="立创编号"><code>${safe(p.code||'未填写')}</code></td>
   <td data-label="封装">${safe(p.package||p.supplier_package||'—')}</td>
   <td data-label="板块">${safe(groupLabel(p.category))}</td>
   <td data-label="可用方式"><span class="tag ${!p.code?'incomplete':moduleIds.has(p.id)||usbIds.has(p.id)?'available':hasDraft(p)?'aiTag':''}">${status}</span>${p.code&&hasDraft(p)&&status!=='AI 生成模块'?' <span class="tag aiTag">AI 生成模块</span>':''}</td>
   <td><button class="ghost removePicked" data-unpick="${p.id}" aria-label="移除 ${safe(p.part)} ${safe(p.code)}">移除</button></td>
  </tr>`;
 }).join('');
}
function selectionPage(){
 const open=location.hash==='#picked';
 $('#libraryPage').hidden=open;
 $('#selectionPage').hidden=!open;
 $('#showPicked').setAttribute('aria-current',open?'page':'false');
 if(open)renderSelection();
 else if(selectionGroup!==null){selectionGroup=null;list()}
 window.scrollTo(0,0);
}
window.addEventListener('hashchange',selectionPage);
$('#showPicked').onclick=()=>{location.hash='picked'};
$('#backToLibrary').onclick=()=>{location.hash='library'};
$('#findParts').onclick=()=>{$('#filter').focus();$('#filter').select()};
$('#pickedRows').onclick=e=>{
 const remove=e.target.closest('[data-unpick]'),detail=e.target.closest('[data-detail]');
 if(remove){picked.delete(+remove.dataset.unpick);updateSelection()}
 if(detail)openPart(+detail.dataset.detail,null);
};
$('#parts').onchange=e=>{
 const id=Number(e.target.dataset.pick);
 if(!id)return;
 if(e.target.checked)picked.add(id);else picked.delete(id);
 updateSelection();
};
$('#unpick').onclick=()=>{picked.clear();updateSelection()};
const groupLabel=k=>categories[k]||'全部元件';
function partButton(p){
 return `<div class="pickrow"><input type="checkbox" data-pick="${p.id}" aria-label="选择 ${safe(p.part)} ${safe(p.code)}" ${picked.has(p.id)?'checked':''}>
 <button class="part ${p.id===item?.id?'active':''}" data-part="${p.id}" title="${safe(p.part)}">
 <span class="chip">${icon('chip')}</span><span><b>${safe(p.part)}</b><small>${safe(p.code||p.vendor||'待补料号')}${moduleIds.has(p.id)?' · <strong>模块</strong>':''}${hasDraft(p)?' · <strong class="aiMark">AI</strong>':''} · ${p.count} 张选图${p.placed?' · 已入个人库':''}</small></span></button></div>`;
}
function searchKey(value){
 return value.toUpperCase().replace(/通讯/g,'通信').replace(/(?:USB[-_ ]*)?TYPE[-_ ]?C|USB[-_ ]C(?=[-_ (0-9]|$)/g,'TYPEC');
}
function list(){
 const filter=searchKey($('#filter').value.trim());
 const container=$('#parts');
 if(filter){
  const hits=parts.filter(p=>searchKey([p.model,p.part,p.code,p.vendor,p.package,p.supplier_package,p.specs,vendors[p.vendor],
      p.category,groupLabel(p.category)].join(' ')).includes(filter));
  $('#count').textContent=hits.length+' 个匹配';
  hits.sort((a,b)=>Number(moduleIds.has(b.id))-Number(moduleIds.has(a.id)));
  container.innerHTML=hits.map(partButton).join('')||'<p class="sub">暂无匹配元件</p>';
  return;
 }
 $('#count').textContent=parts.length+' 个元件';
 container.innerHTML=['all',...Object.keys(categories)].map(k=>{
  const members=k==='all'?parts:parts.filter(p=>p.category===k);
  const open=k===(selectionGroup??group);
  return `<div class="section ${open?'chosen':''}">
   <button class="group" data-group="${k}" aria-expanded="${open}">
    ${icon(k)}<span>${safe(groupLabel(k))}</span><small>${members.length}</small>
   </button>${open&&members.length?' <div class="members">'+members.map(partButton).join('')+'</div>':''}</div>`;
 }).join('');
}
$('#filter').oninput=list;
function openPart(id,section){
 $('#filter').value='';
 run('读取资料',async()=>{
  await load(id,false,null,section);
  if(!$('#selectionPage').hidden)location.hash='library';
 });
}
$('#parts').onclick=e=>{
 const btn=e.target.closest('[data-part]'),section=e.target.closest('[data-group]');
 if(section){
  const k=section.dataset.group;
  if(!$('#selectionPage').hidden){selectionGroup=k;list();return}
  const id=k==='all'||item?.category===k?item?.id:null;
  run('读取板块',()=>load(id,false,null,k));
 }else if(btn){
  openPart(+btn.dataset.part,$('#filter').value.trim()?null:selectionGroup??group);
 }
};
async function load(pid=null,stay=false,fid=null,section=group){
 const token=++latest;
 const r=await api('list');
 if(token!==latest)return;
 parts=r.parts;vendors=r.vendors;categories=r.categories;
 moduleIds=new Set(r.moduleIds);
 usbIds=new Set(r.usbIds);
 aiIds=new Set(r.aiIds);
 const id=pid||parts.find(p=>section==='all'||p.category===section)?.id;
 const p=id?await api('part/'+id):null;
 if(token!==latest)return;
 group=p&&section!=='all'?p.category:(section||'all');
 item=p;list();$('#empty').hidden=!!p;$('article').hidden=!p;
 for(const id of picked)if(!parts.some(row=>row.id===id))picked.delete(id);
 updateSelection();
 $('#all').disabled=!parts.length;
 $('#edit').disabled=$('#export').disabled=!p;
 $('#groupName').textContent=groupLabel(p?.category||group);
 $('#divider').hidden=!p;
 $('#crumb').textContent=p?.part||'';
 if(!p){
  current=null;panel.replaceChildren();
  $('#emptyIcon').innerHTML=icon(group);
  $('#emptyTitle').textContent=group==='all'?'从一个芯片型号开始':groupLabel(group);
  $('#emptyInfo').textContent=group==='all'?'查找原厂手册，截取参考电路，整理你的元件库。':'这个板块还没有元件。可以填入厂商型号，或用立创编号联网识别。';
  $('#first').textContent=group==='all'?'添加第一个元件':'在此板块新增元件';
  return;
 }
 if(!stay)tab='figures';
 current=p.figures.find(f=>f.id===(fid||(stay?current?.id:null)))||p.figures[0];zoom=1;
 $('#notices').hidden=true;
 $('#title').textContent=p.part;
 $('#meta').textContent=[vendors[p.vendor]||p.vendor,p.package||(p.supplier_package?'商城封装 '+p.supplier_package:''),p.model!==p.part?'基础型号 '+p.model:''].filter(Boolean).join('　·　');
 $('#keyparams').textContent=p.specs?'关键参数 · '+p.specs:'';$('#keyparams').hidden=!p.specs;
 $('#code').hidden=!p.code;$('#code').textContent=p.code;
 $('#fc').textContent=p.figures.length;$('#dc').textContent=p.docs.length;
 switchTab(tab);
}
function switchTab(which){
 tab=which;
 document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab));
 if(tab==='figures')figures();else if(tab==='docs')docs();else personal();
}
$('nav').onclick=e=>{const btn=e.target.closest('[data-tab]');if(btn)switchTab(btn.dataset.tab)};
function count(){return item.figures.filter(f=>f.selected).length}
function figName(f){
 const eng=f.title;
 if(/typical application for adjustable version/i.test(eng))return '可调输出版本典型应用';
 if(/typical application for fixed voltage/i.test(eng))return '固定输出版本典型应用';
 if(/typical application using VSEL/i.test(eng))return 'VSEL 电压选择应用';
 if(/figure [\d.-]+\s*schematic$/i.test(eng))return '评估板原理图';
 return eng;
}
const source=d=>/^https:\/\//i.test(d.source)?`<a href="${safe(d.source)}" target="_blank" rel="noreferrer">资料来源 ↗</a>`:'本地资料';
function figures(){
 const f=current;
 if(!f){panel.innerHTML='<div class="box nada"><h2>还没有参考原理图</h2><p>可自动检索原厂资料，或导入本地 PDF 后手动截取。</p><button class="primary" id="find">查找参考图</button></div>';
 $('#find').onclick=()=>searchDialog();return}
 const d=item.docs.find(a=>a.id===f.ref);
 panel.innerHTML=`<div class="grid"><div>
 <div class="paper"><div class="toolbar"><div class="row"><b>${safe(d.kind)}</b>　PDF 第 ${f.page} 页</div>
 <div class="row"><button class="ghost" id="minus" title="缩小">${icon('minus')}</button><button class="ghost" id="fit">100%</button><button class="ghost" id="plus" title="放大">${icon('plus')}</button><button class="ghost" id="full" title="查看大图">${icon('full')}</button></div></div>
 <div class="canvas"><img alt="参考原理图" id="shot" src="/api/figure/${f.id}"></div>
 <div class="caption"><h3>${safe(f.title)}</h3>
 ${f.variant?'<p class="warning">图中检测到其他型号 '+safe(f.variant)+'，请核实适用性后再勾选。</p>':''}
 <div class="foot"><label><input id="selected" type="checkbox" ${f.selected?'checked':''}>纳入汇总</label><div class="row">
 <button class="ghost" id="crop">${icon('crop')}手动截取</button>
 <a download="schematic-p${f.page}.png" href="/api/figure/${f.id}">下载 PNG</a></div></div>
 </div></div>
 <div class="legend"><div class="foot"><strong>${safe(d.board||item.model)} · ${safe(d.revision||'版本待核对')}</strong><div class="row">
 <a target="_blank" href="/api/pdf/${d.id}#page=${f.page}">打开手册</a>${source(d)}</div></div>
 ${d.exact?'':'<div>按基础型号匹配，完整订货后缀待核实。</div>'}</div>
 </div><div><div class="cardtitle"><h3>候选图</h3><small>已选 ${count()} / ${item.figures.length} 张</small></div>
 <div class="list">${item.figures.map(a=>`<div role="button" tabindex="0" class="thumb ${a.id===f.id?'active':''}" data-fig="${a.id}">
 <img alt="" src="/api/figure/${a.id}"><div><small>${safe(item.docs.find(d=>d.id===a.ref).kind)}　P.${a.page}</small>
 <h4>${safe(figName(a))}</h4>${a.variant?'<small class="warning">其他型号 · '+safe(a.variant)+'</small>':''}</div>${a.selected?'<i class="tick">'+icon('tick')+'</i>':''}</div>`).join('')}</div>
 <p class="sub" style="margin-top:16px">请对照页码核实图中参数和引脚。汇总仅包含已勾选的图片。</p></div></div>`;
 document.querySelectorAll('.thumb').forEach(el=>{
  el.onclick=()=>{current=item.figures.find(a=>a.id===+el.dataset.fig);zoom=1;figures()};
  el.onkeydown=e=>{if(e.key==='Enter')el.click()}
 });
 $('#selected').onchange=e=>run('保存选图',async()=>{
    await api('select',{id:item.id,figure:f.id,selected:e.target.checked});await load(item.id,true)
 });
 $('#crop').onclick=()=>crop(d,f.page);
 function scale(value){zoom=Math.min(4,Math.max(.5,value));$('#shot').style.width=(zoom*100)+'%';$('#shot').style.maxHeight=zoom>1?'none':'100%';$('#fit').textContent=Math.round(100*zoom)+'%'}
 $('#plus').onclick=()=>scale(zoom+.25);$('#minus').onclick=()=>scale(zoom-.25);$('#fit').onclick=()=>scale(1);
 $('#full').onclick=$('#shot').onclick=()=>popup('第 '+f.page+' 页 · '+figName(f),`<img class="panelpic" src="/api/figure/${f.id}" alt="原图">`,null,null,true);
}
function docs(){
 panel.innerHTML=`<div class="box"><div class="cardtitle"><h3>元件资料</h3><span class="tag">本地保存</span></div>
 <p><strong>关键参数</strong>　${safe(item.specs||'未填写')}</p>
 <p>厂商型号　${safe(item.part)}　　立创编号　${safe(item.code||'未填写')}</p>
 <p>嘉立创封装　${safe(item.package||'待核对')}　　商城封装　${safe(item.supplier_package||'未查询')}</p><p>${safe(item.note||'可在编辑资料中记录电路用途、设计参数和注意事项。')}</p></div>`+
 item.docs.map(d=>`<div class="doc"><div class="cardtitle"><h3>${safe(d.board||item.model)} · ${safe(d.kind)}</h3>
 <span class="tag">${safe(d.revision)}　${d.pages} 页</span></div>
 <p>${d.exact?'资料含当前型号':'基础型号关联，需核实订货后缀'}　·　${source(d)}</p>
 <div class="docdetails"><a class="action" href="/api/pdf/${d.id}" target="_blank">查看手册</a>
 <button data-page="${d.id}">${icon('crop')}选页截取</button>
 ${Object.entries({pins:'引脚定义',electrical:'电气特性',settings:'设置参数',bom:'物料清单'}).map(([k,v])=>d.sections[k]?.length?`<a class="action" target="_blank" href="/api/pdf/${d.id}#page=${d.sections[k][0]}">${v} · P.${d.sections[k][0]}</a>`:'').join('')}</div></div>`).join('');
 panel.querySelectorAll('[data-page]').forEach(b=>b.onclick=()=>crop(item.docs.find(d=>d.id===+b.dataset.page),1))
}
function crop(d,start){
 let box=null,origin=null;
 popup('截取原理图',`<div class="row"><button type="button" id="prev">上一页</button><input class="sheetnum" aria-label="PDF 页码" type="number" min="1" max="${d.pages}" value="${start}" id="page"> / ${d.pages}
 <button type="button" id="next">下一页</button><small>在手册原页上拖动框选区域</small></div>
 <div class="cropbox"><div id="sheet"><img id="pageimg" alt="PDF 页面"><div id="selection" hidden></div></div></div>
 ${fields('图题','title','','placeholder="选填，用于汇总报告"')}`,'保存截图',async q=>{
   if(!box)throw Error('请先在原页上框选电路区域');
   const r=await api('crop',{id:item.id,ref:d.id,page:+$('#page').value,box,title:q.title});
   tab='figures';await load(item.id,true,r.id);
 },true);
 const sheet=$('#sheet'),pic=$('#pageimg'),sel=$('#selection'),page=$('#page');
 function change(n){page.value=Math.max(1,Math.min(n,d.pages));box=origin=null;sel.hidden=true;pic.src=`/api/page/${d.id}/${page.value}`}
 page.onchange=()=>change(+page.value);$('#prev').onclick=()=>change(+page.value-1);$('#next').onclick=()=>change(+page.value+1);change(start);
 function xy(e){const r=pic.getBoundingClientRect();return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height].map(n=>Math.min(1,Math.max(n,0)))}
 sheet.onpointerdown=e=>{if(pic.complete&&pic.naturalWidth){origin=xy(e);box=null;sel.hidden=true;sheet.setPointerCapture(e.pointerId)}};
 sheet.onpointermove=e=>{if(!origin)return;const [x,y]=xy(e),[a,b]=origin;
  box=[Math.min(a,x),Math.min(b,y),Math.max(a,x),Math.max(b,y)];sel.hidden=false;
  Object.assign(sel.style,{left:box[0]*100+'%',top:box[1]*100+'%',width:Math.abs(x-a)*100+'%',height:Math.abs(y-b)*100+'%'})
 };
 sheet.onpointerup=e=>{sheet.onpointermove(e);origin=null};
}

function editor(edit=false,preset=''){
 const p=edit?item:{};
 let lookup,identified,manual=!!preset;
 popup(edit?'编辑元件资料':'新增元件',`
 <div class="row identify">${fields('立创编号','code',p.code,'placeholder="例如 C181692" pattern="[Cc][1-9][0-9]*"')}
 ${edit?'':'<button type="button" id="identify">按编号联网识别</button>'}</div>
 ${fields('完整厂商型号','part',p.part,'required placeholder="例如 TPS63070RNMR" '+(edit?'readonly':''))}
 <div class="two">${fields('基础型号（检索手册）','model',p.model,'required placeholder="TPS63070" '+(edit?'readonly':''))}
 <label class="field">厂商<input name="vendor" list="brands" placeholder="TI" value="${safe(p.vendor)}">
 <datalist id="brands">${Object.keys(vendors).map(k=>`<option value="${k}">${safe(vendors[k])}</option>`).join('')}</datalist></label></div>
 <div class="two morefields"><label class="field">元件板块<select name="category">
 ${edit?'':'<option value="">按型号自动分类</option>'}
 ${Object.entries(categories).map(([k,v])=>`<option value="${k}" ${k===(p.category||preset)?'selected':''}>${safe(v)}</option>`).join('')}
 </select></label>
 ${fields('嘉立创封装全名','package',p.package,'placeholder="选填，需与库封装一致"')}</div>
 <label class="field">关键参数<textarea name="specs" rows="2" maxlength="1000" placeholder="例：输入 4.5–28V，输出 5V / 3A，开关频率 150kHz">${safe(p.specs)}</textarea></label>
 <label class="field">设计备注<textarea name="note" rows="2" maxlength="3000" placeholder="用途、电源条件或参考图说明">${safe(p.note)}</textarea></label>
 ${edit?'':'<label class="pick"><input name="online" type="checkbox" checked> 本地无资料时按型号或立创编号联网查手册</label><div class="hint" id="match">可直接填写型号，或输入立创编号后点击联网识别。请核对基础型号和封装。</div>'}
 `,edit?'保存资料':'加入元件库',async q=>{
  if(!edit){
   await lookup();
   q=Object.fromEntries(new FormData($('#form')));
   if(identified && q.code.trim().toUpperCase()===identified.code && q.part.trim().toUpperCase()===identified.part)
    q.supplierPackage=identified.supplierPackage;
  }
  const r=await api(edit?'edit':'add',{...q,id:p.id});
  const pid=edit?p.id:r.id;
  $('#filter').value='';
  if(q.online){
   $('#submit').textContent='正在检索并截取…';
   await searchNow(pid,{refresh:false});
  }else await load(pid,edit);
  if(!$('#selectionPage').hidden)location.hash='library';
 });
 if(!edit){
  const form=$('#form').elements;
  form.category.onchange=()=>{manual=!!form.category.value};
  function suggestCategory(r){
   if(!manual)form.category.value=r.category==='other'?'':r.category;
  }
  let last='',requested='',pending;
  form.part.oninput=()=>{
     if(!manual)form.category.value='';
     if(!form.model.value||form.model.value===last)form.model.value=form.part.value.trim();
     last=form.part.value.trim()
  };
  const input=form.part;
  form.code.onkeydown=e=>{
   if(e.key==='Enter'&&!input.value){e.preventDefault();$('#identify').click()}
  };
  $('#identify').onclick=async e=>{
   const button=e.currentTarget,code=form.code.value.trim().toUpperCase();
   button.disabled=$('#submit').disabled=true;
   $('#match').textContent='正在按立创编号查询商城…';
   try{
    const r=await api('identify',{code});
    if(!input.isConnected||form.code.value.trim().toUpperCase()!==code)return;
    for(const k of ['part','model','vendor','code','package']){
     form[k].value=r[k]||'';form[k].dataset.suggest=form[k].value;
    }
    suggestCategory(r);
    identified=r;requested=last=r.part;pending=null;
    $('#match').textContent=[r.maker,r.supplierPackage,r.datasheet?'商城有手册':'商城手册待补充',
     '请核对基础型号。商城封装描述仅供参考。'].filter(Boolean).join(' · ');
   }catch(err){if(input.isConnected)$('#match').textContent=err.message}
   finally{if(input.isConnected)button.disabled=$('#submit').disabled=false}
  };
  lookup=async()=>{
    const value=input.value.trim();if(!value)return;
    if(requested!==value){
     requested=value;
     pending=api('lookup',{model:value}).then(r=>{
      if(!dlg.open||!input.isConnected||input.value.trim()!==value)return;
      suggestCategory(r);
      for(const k of ['model','vendor','code','package']){
       if(!form[k].value||form[k].value===last||form[k].dataset.suggest===form[k].value){
        form[k].value=r[k]||'';form[k].dataset.suggest=form[k].value;
       }
      }
      if(r.part && r.part!==value.toUpperCase() && form.code.value===r.code){
       input.value=r.part;last=r.part;requested=r.part;
      }
      $('#match').textContent='命中 '+r.approved+' 个验收版本，'+r.local+' 份本地资料。请核对基础型号、厂商及封装。';
     }).catch(e=>{requested='';throw e})
    }
    return pending
  };
  input.onchange=()=>lookup().catch(e=>{if(input.isConnected)$('#match').textContent=e.message});
 }
}
$('#add').onclick=()=>editor();
$('#first').onclick=()=>editor(false,group==='all'?'':group);
$('#edit').onclick=()=>editor(true);
function kinds(product){
 return `<label class="field">资料类型<select name="kind"><option value="datasheet">数据手册</option><option value="evm">评估板手册</option><option value="design">参考设计</option>${product?'<option value="product">厂商产品页</option>':''}</select></label>`
}
async function searchNow(pid,q){
 let note='';
 try{
  const r=await api('search',{...q,id:pid});
  if(r.cached)note='已复用本地手册。可点击「联网找图」检索其他资料。';
  else {
   note='已处理 '+r.ids.length+' 份有效资料。';
   if(r.errors.length)note+=' '+r.errors.length+' 项未收录。'+r.errors.map(x=>x.error).join(' / ').slice(0,280)
  }
 }catch(e){note=e.message}
 await load(pid);
 $('#notices').textContent=note;$('#notices').hidden=false;
}
function searchDialog(){
 const v=item.vendor;
 popup('联网查找参考原理图',`<h3>${safe(item.model)}　${safe(v)}</h3>
 <p class="sub">按基础型号访问厂商页面。若未取得有效资料且填写了立创编号，会再查商城手册。</p>
 ${item.code?'<label class="pick"><input type="checkbox" name="supplier">直接查立创商城手册（按立创编号）</label>':''}
 ${fields('指定网址（可选）','url','','type="url" placeholder="https://…/datasheet.pdf"')}
 ${kinds(true)}
 <p class="sub">留空时按型号检索，填写链接时按所选资料类型处理。若厂商没有可用的自动检索入口，可从下方搜索并填写链接。</p>
 <div class="docdetails">${[0,1,2,5].map((i,k)=>`<a class="action" target="_blank" rel="noreferrer" href="https://www.bing.com/search?q=${encodeURIComponent(item.queries[i])}">${['手册','典型应用','评估板','中文原理图'][k]} ↗</a>`).join('')}</div>`,'检索并截图',q=>searchNow(item.id,{...q,refresh:true}));
 const supplier=$('input[name=supplier]');
 if(supplier)supplier.onchange=()=>{$('[name=url]').disabled=$('[name=kind]').disabled=supplier.checked};
}
$('#search').onclick=searchDialog;
$('#import').onclick=()=>popup('导入原厂手册',`<label class="field">选择 PDF 文件<input type="file" accept="application/pdf" name="pdf" required></label>
 ${kinds(false)}<p>将检查型号、定位候选页并截取原图。单个 PDF 最大 48 MiB。</p>`,'导入并截图',async q=>{
 if(q.pdf.size>48*1024*1024)throw Error('文件过大');
 await api('import?id='+item.id+'&kind='+q.kind,q.pdf);await load(item.id)
});
function exportDialog(all){
 const scopes={};
 if(item){
  scopes.part={name:item.part,query:String(item.id),rows:[item]};
  scopes.group={name:groupLabel(item.category),query:'0?category='+item.category,rows:parts.filter(p=>p.category===item.category)};
 }
 scopes.all={name:'全部元件',query:'0',rows:parts};
 popup('导出原理图汇总',`<label class="field">导出范围<select id="scope">
  ${Object.entries(scopes).map(([key,v])=>`<option value="${key}">${safe((key==='group'?'板块 · ':'')+v.name)}</option>`).join('')}
 </select></label><p id="scopeInfo"></p><div class="docdetails">
 <a id="htmlLink" class="action primary" download>可打印 HTML</a>
 <a id="zipLink" class="action" download>ZIP · 汇总 + PNG + CSV</a></div>`);
 const scope=$('#scope');
 scope.value=all?'all':'part';
 scope.onchange=()=>{
  const {rows,query}=scopes[scope.value];
  $('#scopeInfo').textContent=rows.length+' 个元件 · '+rows.reduce((s,p)=>s+p.count,0)+' 张选图，含关键参数、板块、封装、来源、页码及备注。';
  $('#htmlLink').href='/api/summary/'+query;
  $('#zipLink').href='/api/archive/'+query;
 };
 scope.onchange();
}
$('#export').onclick=()=>exportDialog(false);$('#all').onclick=()=>exportDialog(true);
function drawGeometry(c,pad){
 const b=pad?c.extent:c.body;
 const x=Number(b.minX),y=-Number(b.maxY),w=Number(b.maxX)-x,h=-Number(b.minY)-y;
 const gap=pad?10:36;
 let svg=`<svg class="drawing" viewBox="${x-gap} ${y-gap} ${w+2*gap} ${h+2*gap}" xmlns="http://www.w3.org/2000/svg">`;
 if(pad){
  for(const p of c.pads){
   const a=+p.width,b=+p.height;
   svg+=`<g transform="translate(${+p.x},${-p.y})"><rect x="${-a/2}" y="${-b/2}" width="${a}" height="${b}" transform="rotate(${-p.rotation||0})" rx="${p.shape==='ROUND'?a/2:.6}" fill="#157f75"/>
   <text text-anchor="middle" y="1.7" fill="white" font-size="5">${safe(p.padNumber)}</text></g>`
  }
 }else{
  svg+=`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="white" stroke="#963b24"/>`;
  for(const p of c.pins){
   const a=+p.x,b=-p.y;
   const u=Math.min(x+w,Math.max(a,x)),v=Math.min(y+h,Math.max(b,y));
   const sign=p.side==='right'?-1:p.side==='left'?1:0;
   const shift=p.side==='top'?8:p.side==='bottom'?-5:2;
   svg+=`<path d="M${a} ${b}L${u} ${v}" stroke="#963b24"/><text x="${u+sign*3}" y="${v+shift}" font-size="5.5" text-anchor="${sign>0?'start':sign<0?'end':'middle'}">${safe(p.name)}</text><text x="${a-sign*4}" y="${b-1}" font-size="5" fill="#08766e" text-anchor="middle">${safe(p.number)}</text>`
  }
 }
 return svg+'</svg>';
}
async function personal(){
 const pid=item.id;
 panel.innerHTML=`<div class="box"><div class="cardtitle"><h3>嘉立创专业版 · 个人器件</h3><button id="connect">${icon('chip')}读取嘉立创会话</button></div>
 <p>按完整型号与立创编号从现有器件库匹配原件。先只读预览符号、封装和焊盘，确认后在个人库创建独立副本。</p>
 <div id="sessions"></div></div><div id="review"></div>`;
 $('#connect').onclick=()=>run('正在检查客户端',async()=>{
  const sessions=await api('sessions',{});
  if(!sessions.length)throw Error('没有活动会话，请先打开嘉立创专业版');
  $('#sessions').innerHTML=`<div class="row"><select id="session" aria-label="嘉立创会话">${sessions.map((s,i)=>`<option value="${safe(s)}">会话 ${i+1} · ${safe(s)}</option>`).join('')}</select><button class="primary" id="inspect">只读预览</button></div>`;
  $('#inspect').onclick=()=>run('正在读取原件和封装几何',async()=>{
   const data=await api('inspect',{id:pid,session:$('#session').value});
   showReview(data);
  })
 });
 if(item.copies.length){
  try{
   const data=await api('copy/'+pid+'/'+item.copies[0].id);
   if(item?.id===pid&&tab==='personal')showReview(data)
  }catch(e){toast(e.message)}
 }
}
function showReview(c){
 const copies=c.state==='created',pending=c.state==='review';
 const pinRows=c.pins.map(p=>`<tr><td>${safe(p.number)}</td><td>${safe(p.name)}</td><td>${safe(p.direction)}</td><td>${c.pads.filter(t=>t.padNumber===p.number).length}</td></tr>`).join('');
 $('#review').innerHTML=`<div class="box"><div class="cardtitle"><h3>${safe(c.name)}</h3><span class="pill">${copies?'已创建':pending?'待本人核对':c.state==='stale'?'请重新预览':'请回读个人库'}</span></div>
 <p>${safe(c.maker)}　${safe(c.code)}　${safe(c.package)}</p>
 <div class="two"><div><strong>符号 · ${c.pins.length} 个引脚</strong>${drawGeometry(c,false)}</div>
 <div><strong>封装 · ${c.pads.length} 个焊盘</strong>${drawGeometry(c,true)}</div></div>
 <div class="sub">几何预览仅显示引脚和简化焊盘。复制时保留原图形。客户端 ${safe(c.build)} · 目标库 ${safe(c.target)}</div>
 <div class="scroll"><table><tr><th>编号</th><th>脚名</th><th>电气类型</th><th>同号焊盘</th></tr>${pinRows}</table></div>
 ${copies?`<a class="action" download href="/api/binding/${item.id}/${c.id}">导出器件绑定</a>`:
 pending?`<div class="hint">只会新增此版本的个人库器件及配套符号、封装。原库和工程保持不变。核对完成后，请手动输入 <strong>${safe(c.action)}</strong>。</div>
 <div class="row" style="margin-top:13px"><input autocomplete="off" id="reply" placeholder="输入本版完整确认语"><button class="primary" disabled id="create">创建个人器件</button></div>`:
 '<p>请核查客户端中的同名器件和子项，避免重复创建。</p>'}
 </div>`;
 if(pending){
   $('#reply').oninput=e=>$('#create').disabled=e.target.value!==c.action;
   $('#create').onclick=()=>run('创建并回读个人库器件，请勿重复操作',async()=>{
    const reply=$('#reply').value,pid=item.id;
    $('#create').disabled=true;
    try{const bound=await api('create',{id:pid,copy:c.id,reply});showReview(bound);toast('器件已创建并回读核对')}
    finally{await load(pid,true)}
   })
 }
}
selectionPage();
load().catch(e=>toast(e.message));

"use strict";
$('#aiSettings').onclick=()=>run('读取本地设置',async()=>{
 const saved=await api('ai/settings',{});
 const params=()=>({
  source:$('#aiSource').value,kind:$('#aiKind').value,model:$('#aiModel').value.trim(),base:$('#aiBase').value.trim(),
  key:$('#aiKey').value,keep:$('#keepKey').checked,cache:$('#useCache').checked
 });
 popup('API 与缓存设置',`<section id="modelSettings">
  <label class="field">模型来源<select id="aiSource">
   <option value="manual">手动配置</option><option value="env">使用环境变量</option><option value="off">关闭在线模型</option>
  </select></label>
  <div id="manualSettings">
   <label class="field">接口协议<select id="aiKind">
    <option value="chat">OpenAI 兼容 · Chat Completions</option><option value="messages">Anthropic 兼容 · Messages</option>
   </select></label>
   <label class="field">API 地址<input id="aiBase" autocomplete="off" placeholder="https://服务域名/v1" value="${safe(saved.base)}"></label>
   <label class="field">视觉模型名称<input id="aiModel" autocomplete="off" placeholder="填入服务商提供的模型标识" value="${safe(saved.model)}"></label>
   <label class="field">API Key<input id="aiKey" type="password" autocomplete="new-password" placeholder="${saved.hasKey&&saved.source==='manual'?'已保存，留空保留原密钥':'本地服务无需密钥时可留空'}"></label>
   <label class="checkLine" id="keepLine" hidden><input type="checkbox" id="keepKey">保留已保存的密钥</label>
   <small>密钥使用 Windows 当前账户加密保存。更换服务地址或协议时请重新输入。</small>
  </div>
  <div id="aiEnv" class="hint" hidden></div>
  <div class="testLine"><button id="testModel" type="button">测试连接</button>
   <span role="status" id="testStatus">仅发送一张测试色块，服务商可能计费。</span></div>
  <section class="cacheOptions">
   <div><b>本地方案缓存</b><small id="cacheTotal">${saved.count} 条</small></div>
   <label class="checkLine"><input id="useCache" type="checkbox" ${saved.cache?'checked':''}>复用相同图源、要求和模型的已校验方案</label>
   <div><small>最多保存 500 份。复用时再次核对器件与引脚。</small><button class="ghost" type="button" id="clearAiCache">清空缓存</button></div>
  </section>
 </section>`,'保存设置',async()=>{
  await api('ai/save',params());toast('设置已保存，下次生成生效');
 });
 const source=$('#aiSource'),test=$('#testModel'),status=$('#testStatus');
 source.value=saved.source==='env'&&!saved.model?'manual':saved.source;
 $('#aiKind').value=saved.kind;
 $('#keepLine').hidden=!(saved.source==='manual'&&saved.hasKey);
 $('#keepKey').checked=!$('#keepLine').hidden;
 const reset=()=>{
   status.className='';status.textContent='仅发送测试色块，服务商可能计费。';
   $('#manualSettings').hidden=source.value!=='manual';
   $('#aiEnv').hidden=source.value==='manual';
   test.parentElement.hidden=source.value==='off';
   $('#aiEnv').textContent=source.value==='off'?'保留本地预设和其他 AI 回填。保存后清除当前手动配置。':
    (saved.source==='env'&&saved.model?saved.model+' · '+saved.base:'读取 EDA_AI_BASE_URL、EDA_AI_MODEL 和 EDA_AI_KEY。保存后替代手动配置。');
 };
 source.onchange=reset;$('#manualSettings').oninput=reset;reset();
 const busy=async fn=>{
  $('#formerror').hidden=true;
  test.disabled=$('#submit').disabled=$('#cancel').disabled=$('#close').disabled=true;
  $('#manualSettings').inert=source.disabled=true;
  try{await fn()}catch(e){status.className='bad';status.textContent=e.message}
  finally{test.disabled=$('#submit').disabled=$('#cancel').disabled=$('#close').disabled=false;$('#manualSettings').inert=source.disabled=false}
 };
 test.onclick=()=>busy(async()=>{
  status.className='';status.textContent='正在验证图片识别…';
  const res=await api('ai/test',params());
  status.className='pass';status.textContent='视觉连接正常 · '+res.elapsed+' 秒';
 });
 const clear=$('#clearAiCache');
 clear.disabled=!saved.count;
 clear.onclick=async()=>{
  if(!clear.dataset.ready){clear.dataset.ready='yes';clear.textContent='确认清空？';return}
  clear.disabled=true;
  try{const info=await api('ai/clear',{});$('#cacheTotal').textContent=info.count+' 条';clear.textContent='已清空'}
  catch(e){toast(e.message);clear.disabled=false}
 };
 dlg.addEventListener('close',()=>{const field=$('#aiKey');if(field)field.value=''}, {once:true});
});

$('#openFlow').onclick=()=>run('读取联动图',async()=>{
 await openCombo();
 const flow=$('#flowBoard');
 if(flow&&!flow.hidden)flow.scrollIntoView({block:'nearest'});
});

function createFlow(data,mode,selects,draftOptions){
 const root=$('#flowBoard');
 if(data.items.length<2)return {reset(){},accept(){},read(){return {links:[]}}};
 let nodes=data.items;
 const byId=id=>nodes.find(p=>p.id===id);
 const itemIndex=id=>nodes.findIndex(p=>p.id===id);
 const pd=data.pd;
 const pos=new Map(),known=new Map();
 let links=[],pending=null;
 const autoMode=pd?'pd':data.powerPair?'power':'';
 const info=(id,title)=>'<option value="'+safe(id)+'">'+safe(title)+'</option>';
 const label=id=>byId(id)?.part||'';
 const isPD=id=>mode.value==='pd'&&[pd.chip,pd.usb].includes(id);
 const typeC=nodes.find(p=>p.code==='C2840392');
 const extraUsb={id:-1,part:'TYPEC-304YSSW-ACP16',code:'C2840392'};
 const draftEl=id=>root.parentElement.querySelector('[data-draft="'+id+'"]');
 root.innerHTML=`<div class="flowHead"><div><b>模块联动图</b><span class="tag" id="flowBadge"></span></div>
  <div><button type="button" id="suggestLinks" hidden>应用供电建议</button>
  <button type="button" class="ghost" id="resetNodes">整理节点</button>
  <button type="button" id="autoPair" hidden>恢复组合</button>
  <button type="button" id="breakPair" hidden>拆分组合</button></div></div>
  <div id="flowScroll"><div id="flowScene"><svg id="edges" aria-hidden="true"></svg><div id="nodes"></div></div></div>
  <div id="pdPanel" hidden>
    <label>请求电压<select id="pdVoltage"><option value="">选择电压</option>${Object.entries(pd?.gears||{}).map(([v,r])=>info(v,v+' V · '+r)).join('')}</select></label>
    <label>PG 引脚<select id="pdPg"><option value="nc">标 NC</option><option value="expose">引出 PG</option></select></label>
    <div><b id="pdSet"></b><p>按 CH224A 手册第 9 页 6.1.1 连接 CC 和 D±，不重复放置 5.1 kΩ 下拉。<a rel="noreferrer" target="_blank" href="/api/figure/${pd?.figure||0}">核对原图 ↗</a></p></div>
  </div>
  <div id="wireList"></div>
  <div class="portPanel" id="portPanel" hidden>
   <div><select id="fromNode" aria-label="起点模块"></select><select id="fromPin" aria-label="源端口"></select></div>
   <span>→</span><div><select id="toNode" aria-label="终点模块"></select><select id="toPin" aria-label="目标端口"></select></div>
   <label class="checkLine"><input id="sameGround" type="checkbox">共地</label>
   <button id="linkPorts" type="button">添加连线</button>
   <button id="loadPorts" type="button" class="primary" hidden>获取端口</button>
  </div>
  <div id="portStatus" hidden><span role="status"></span><button type="button" class="ghost" hidden></button></div>
  <div id="flowHelp" class="sub"></div>`;
 const voltage=$('#pdVoltage'),pg=$('#pdPg'),source=$('#fromNode'),dest=$('#toNode');
 const srcPin=$('#fromPin'),dstPin=$('#toPin'),share=$('#sameGround');
 const scene=$('#flowScene');
 const ports=p=>{
  if(isPD(p.id))return p.id===pd.chip?['PD_VBUS','GND',...(pg.value==='expose'?['PG']:[])]:[];
  const selected=selects[itemIndex(p.id)].value;
  if(selected)return p.modules.find(m=>m.sha===selected)?.ports||[];
  if(known.has(p.id))return known.get(p.id);
  const el=draftEl(p.id);
  if(el?.querySelector('.draftEngine').value!=='local')return [];
  return p.presetPorts.filter(n=>n!=='NTC'||el.querySelector('.ntc').value==='external');
 };
 const setMode=name=>{mode.value=name;mode.onchange()};
 $('#breakPair').onclick=()=>setMode(nodes.every(p=>p.modules.length)?'modules':'ai');
 $('#autoPair').onclick=()=>setMode(autoMode);
 function fixed(){
  if(mode.value==='pd')return [{a:pd.usb,b:pd.chip,text:'CC1 / CC2 · D±'}];
  if(mode.value==='power'){
   const ch=nodes.find(p=>p.code==='C16581'),cn=nodes.find(p=>p.code==='C109322');
   const usb=typeC||nodes.find(p=>p.id===extraUsb.id);
   return [...(usb?[{a:usb.id,b:ch.id,text:'5 V · GND'}]:[]),{a:ch.id,b:cn.id,text:'BAT · GND'}];
  }
  return [];
 }
 const type=p=>isPD(p.id)?p.id===pd.usb?'Type-C 受电':'PD 协商 · '+(voltage.value?voltage.value+' V':'待选电压'):
  mode.value==='power'?(p.code==='C109322'?'升降压 · 5 V':p.code==='C16581'?'充电 · 400 mA':'Type-C 5 V'):
  selects[itemIndex(p.id)].value?'完整模块':(p.refs.length?'AI 生成模块':'仅放器件');
 const w=206,h=78;
 function suggestions(){
  if(mode.value!=='ai'||links.length)return [];
  const preset=code=>nodes.find(p=>p.code===code&&!selects[itemIndex(p.id)].value&&
   root.parentElement.querySelector('[data-draft="'+p.id+'"] .draftEngine')?.value==='local');
  const usb=preset('C2840392'),ldo=preset('C347222'),mcu=preset('C701342');
  const edges=[];
  if(usb&&ldo)edges.push({from:usb.id,to:ldo.id,out:'IN5V',in:'VIN',ground:true});
  if(ldo&&mcu)edges.push({from:ldo.id,to:mcu.id,out:'3V3',in:'3V3',ground:true});
  return edges;
 }
 const suggest=$('#suggestLinks');
 suggest.onclick=()=>{links=suggestions();arrange();showLinks();comboError('')};
 function paint(){
  const dataEdges=[...fixed(),...links.map(l=>({a:l.from,b:l.to,text:l.out+' → '+l.in}))];
  const paths=[];
  const used=new Set();
  for(const edge of dataEdges){
   const a=pos.get(edge.a),b=pos.get(edge.b),k=edge.a+'-'+edge.b;
   if(!a||!b||used.has(k))continue;
   used.add(k);
   const right=b.x>=a.x;
   const x=a.x+(right?w:0),y=a.y+h/2,xx=b.x+(right?0:w),yy=b.y+h/2;
   const d=Math.max(45,Math.abs(xx-x)*.45)*(right?1:-1);
   const path='M'+x+' '+y+' C'+(x+d)+' '+y+' '+(xx-d)+' '+yy+' '+xx+' '+yy;
   paths.push('<path d="'+path+'" marker-end="url(#fa)"/>');
   if(Math.abs(xx-x)>72&&Math.abs(yy-y)<60)paths.push('<text x="'+((x+xx)/2)+'" y="'+((y+yy)/2-9)+'">'+safe(edge.text.slice(0,17))+'</text>');
  }
  $('#edges').innerHTML='<defs><marker id="fa" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><polygon points="0 0 6 3 0 6" fill="#138578"/></marker></defs>'+paths.join('');
 }
 function arrange(){
  const order=[...new Set([...fixed().flatMap(e=>[e.a,e.b]),...links.flatMap(e=>[e.from,e.to]),...nodes.map(p=>p.id)])];
  const cols=Math.min(3,order.length),width=Math.max(root.clientWidth-8,cols*(w+124)-46);
  const rows=Math.ceil(order.length/cols);
  scene.style.width=width+'px';scene.style.height=rows*120+18+'px';
  const inset=cols===2?Math.min(120,(width-2*w-142)/2):28;
  const gap=(width-2*inset-w)/(cols-1);
  order.forEach((id,i)=>pos.set(id,{x:inset+i%cols*gap,y:28+Math.floor(i/cols)*120}));
  renderNodes();
 }
 function renderNodes(){
  $('#nodes').innerHTML=nodes.map(p=>{
   const {x,y}=pos.get(p.id);
   return `<button class="moduleNode${isPD(p.id)||mode.value==='power'?' joined':''}" data-node="${p.id}" type="button" style="left:${x}px;top:${y}px">
    <small>${safe(type(p))}</small><b title="${safe(p.part)}">${safe(p.part)}</b><code>${safe(p.code)}</code></button>`;
  }).join('');
  for(const node of root.querySelectorAll('.moduleNode')){
   const id=+node.dataset.node;
   let moved=false;
   node.onpointerdown=e=>{
    const orig=pos.get(id),sx=e.clientX,sy=e.clientY;
    moved=false;node.setPointerCapture(e.pointerId);
    node.onpointermove=ev=>{
     const dx=ev.clientX-sx,dy=ev.clientY-sy;
     if(Math.abs(dx)+Math.abs(dy)<4&&!moved)return;
     moved=true;
     const x=Math.max(10,Math.min(scene.clientWidth-w-10,orig.x+dx));
     const y=Math.max(4,Math.min(scene.clientHeight-h-4,orig.y+dy));
     pos.set(id,{x,y});node.style.left=x+'px';node.style.top=y+'px';paint();
    };
    node.onlostpointercapture=()=>{node.onpointermove=null};
   };
   node.onclick=e=>{
    if(moved&&e.detail)return;
    if($('#portPanel').hidden||id===pd?.usb&&mode.value==='pd')return;
    if(!pending||pending===id){
     source.value=String(id);pending=id;
     root.querySelectorAll('.moduleNode').forEach(el=>el.classList.toggle('origin',el===node));
     if(dest.value===source.value)dest.value=[...dest.options].find(o=>o.value!==source.value).value;
    }else{
     dest.value=String(id);pending=null;root.querySelectorAll('.moduleNode').forEach(el=>el.classList.remove('origin'));
    }
    updatePins();
   };
  }
  paint();
 }
 const load=$('#loadPorts'),status=$('#portStatus'),jump=status.querySelector('button');
 function notice(message='',action='',target=null,error=false){
  status.hidden=!message;status.classList.toggle('bad',error);
  status.querySelector('span').textContent=message;
  jump.hidden=!target;jump.textContent=action;
  jump.onclick=()=>{target.scrollIntoView({block:'center'});target.focus({preventScroll:true})};
 }
 const endpoints=()=>[...new Set([+source.value,+dest.value])].map(byId).filter(Boolean);
 const waiting=()=>endpoints().filter(p=>!ports(p).length&&!known.has(p.id)&&
  !isPD(p.id)&&!selects[itemIndex(p.id)].value);
 function updatePins(){
  if($('#portPanel').hidden){notice();return}
  const fill=(select,p,preferred)=>{
   const list=ports(p),prev=select.dataset.ownerId===String(p.id)?select.value:'';
   const pending=waiting().includes(p);
   select.dataset.ownerId=p.id;
   select.innerHTML=list.map(n=>info(n,n)).join('')||info('',pending?'待获取':'无外部端口');
   select.disabled=!list.length;
   if(list.length)select.value=list.includes(prev)?prev:preferred.find(n=>list.includes(n))||list[0];
  };
  fill(srcPin,byId(+source.value),['VOUT','IN5V','3V3','PD_VBUS']);
  fill(dstPin,byId(+dest.value),['VIN','T630_VIN','5V','3V3']);
  const missing=waiting(),empty=endpoints().filter(p=>!ports(p).length&&!missing.includes(p));
  load.hidden=!missing.length||!!empty.length;
  $('#linkPorts').hidden=!load.hidden;
  $('#linkPorts').disabled=!srcPin.value||!dstPin.value||source.value===dest.value;
  if(empty.length)notice(empty.map(p=>p.part).join('、')+' 没有可连接的外部网名，请更换模块版本或调整生成要求。');
  else if(missing.length){
   const online=missing.some(p=>draftEl(p.id).querySelector('.draftEngine').value==='vision');
   const help=!online?'请先回填方案。':$('#aiConsent').checked?'已授权本次按需调用模型。':
    data.cache&&!$('#skipCache')?.checked?'未授权时只查缓存。':'调用模型前需要授权。';
   notice(missing.map(p=>p.part).join('、')+' 缺少端口。只处理缺少端口的模块，不写图页。'+help,
          '查看生成设置',draftEl(missing[0].id).querySelector('.draftFig'));
  }else notice();
 }
 function accept(review){
  for(const [id,nets] of Object.entries(review.ports||{}))known.set(+id,nets);
  updatePins();
 }
 load.onclick=()=>comboTask(load,'获取中…',async()=>{
  const session=$('#comboSession'),missing=waiting(),ids=missing.map(p=>p.id);
  if(!ids.length)return;
  if(session.disabled||!session.value){
   notice('请先打开嘉立创专业版并选择窗口。无需打开空白图页。','查看窗口',session,true);return;
  }
  for(const p of missing){
   const el=draftEl(p.id),verify=el.querySelector('.verified'),answer=el.querySelector('.replyText');
   if(!el.querySelector('.verifyFig').hidden&&!verify.checked){
    notice('请先核对 '+p.part+' 的参考图和引脚，再获取端口。','前往核对',verify,true);return;
   }
   if(el.querySelector('.draftEngine').value==='paste'&&!answer.value.trim()){
    notice(p.part+' 需要回填逐脚方案。也可在生成方式中改选已配置的视觉模型。','前往回填',answer,true);return;
   }
  }
  const selection=draftOptions.read(ids);
  const setup=$('#setup');
  setup.inert=true;
  try{
   const res=await api('combo/ports',{ids,session:session.value,...selection});
   if($('#skipCache'))$('#skipCache').checked=false;
   accept(res);
   if(ids.every(id=>known.get(id)?.length)){
    notice(missing.map(p=>p.part+' 已获取 '+known.get(p.id).length+' 个端口').join('，')+
     '。模型调用 '+res.generation.calls+' 次，缓存命中 '+res.generation.hits+' 次。请选择端口并添加连线。');
   }
  }finally{setup.inert=false;$('#aiConsent').checked=false}
 },message=>{
  const consent=/授权|本次使用的模型/.test(message);
  const el=draftEl(waiting()[0]?.id);
  notice(message,consent?'查看授权':'查看生成设置',consent?$('#aiConsent'):el?.querySelector('.draftFig'),true);
 });
 function showLinks(){
  const recommended=suggestions();
  suggest.hidden=!recommended.length;
  suggest.title=recommended.map(l=>label(l.from)+' → '+label(l.to)+' · 共地').join('，');
  const modeLabel=mode.value==='pd'?'已识别 · PD 取电':mode.value==='power'?'已识别 · 组合供电':'';
  $('#flowBadge').textContent=[modeLabel,links.length?links.length+' 条跨框连线':''].filter(Boolean).join(' · ')||'独立分框';
  if(!$('#portPanel').hidden){
   $('#flowHelp').textContent=(recommended.length?'建议连接 '+suggest.title+'。':'')+
    '依次点击起点和终点，选择端口后添加连线。端口待获取时，点击「获取端口」。拖动只调整视图，切换方案会清除手动连线。';
  }
  $('#wireList').innerHTML=links.map((l,i)=>`<div><span>${safe(label(l.from))} <b>${safe(l.out)}</b> → ${safe(label(l.to))} <b>${safe(l.in)}</b>${l.ground?' · 共地':''}</span><button type="button" data-unlink="${i}" class="ghost">断开</button></div>`).join('');
  $('#wireList').querySelectorAll('button').forEach(btn=>btn.onclick=()=>{links.splice(+btn.dataset.unlink,1);showLinks()});
  paint();
 }
 $('#linkPorts').onclick=()=>{
  const edge={from:+source.value,to:+dest.value,out:srcPin.value,in:dstPin.value,ground:share.checked};
  if(links.some(l=>l.to===edge.to&&l.in===edge.in))return comboError('该目标端口已连接，请先断开');
  const ground=pin=>/(^|_)(GND|AGND|DGND|PGND|VSS)$/i.test(pin);
  if(ground(edge.out)!==ground(edge.in))return comboError('地网只能连接地网');
  if(['IN5V','5V','PD_VBUS'].includes(edge.out)&&['3V3','3V3_IN','VCC_3V3'].includes(edge.in))
   return comboError('不能直接接入 3.3 V 网络，请先增加合适的稳压模块');
  links.push(edge);comboError('');notice();showLinks();
 };
 source.onchange=dest.onchange=updatePins;
 $('#resetNodes').onclick=arrange;
 function setVoltage(){
  $('#pdSet').textContent=voltage.value?'CFG1 下拉 '+pd.gears[voltage.value]:'请选择适配器支持的档位';
  if(pos.size)renderNodes();
 }
 voltage.onchange=setVoltage;
 pg.onchange=()=>{links=links.filter(l=>!(l.from===pd.chip&&l.out==='PG'||l.to===pd.chip&&l.in==='PG'));showLinks();updatePins()};
 function reset(){
  nodes=mode.value==='power'&&!typeC&&$('#withTypeC').checked?[...data.items,extraUsb]:data.items;
  links=[];pending=null;known.clear();pos.clear();
  root.hidden=mode.value==='symbols';
  if(root.hidden)return;
  const joined=['power','pd'].includes(mode.value);
  $('#pdPanel').hidden=mode.value!=='pd';
  $('#breakPair').hidden=!joined;$('#autoPair').hidden=joined||!autoMode;
  const available=nodes.filter(p=>mode.value!=='pd'||p.id!==pd.usb);
  source.innerHTML=dest.innerHTML=available.map(p=>info(p.id,p.part)).join('');
  if(available.length>1)dest.selectedIndex=1;
  $('#portPanel').hidden=mode.value==='power'||available.length<2;
  $('#flowHelp').textContent='拖动节点调整视图。组合接线会随参数更新，拆分后各框独立。';
  setVoltage();arrange();updatePins();showLinks();
 }
 $('#withTypeC').onchange=reset;
 $('#aiConsent')?.addEventListener('change',updatePins);
 $('#skipCache')?.addEventListener('change',updatePins);
 for(const el of root.parentElement.querySelectorAll('.draftItem')){
  el.addEventListener('input',e=>{
   if(!e.target.matches('.goal,.replyText,.verified,.current,.ntc'))return;
   const id=Number(el.dataset.draft);
   if(!known.has(id)&&!e.target.matches('.ntc,.current')){updatePins();return}
   known.delete(id);
   const count=links.length;
   links=links.filter(l=>l.from!==id&&l.to!==id);
   updatePins();showLinks();
   if(links.length!==count)notice('生成参数已改变，已断开 '+label(id)+' 的旧连线，请重新核对端口。');
  });
 }
 return {reset,accept,read(){
  if(mode.value==='pd'){
   if(!voltage.value)throw Error('请先选择 PD 请求电压');
   return {pd:{voltage:voltage.value,pg:pg.value==='expose',token:pd.token},links};
  }
  return {links:mode.value==='symbols'?[]:links};
 }};
}

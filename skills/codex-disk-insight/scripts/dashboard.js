const content=document.querySelector('#content');
const statusLine=document.querySelector('#status');
const back=document.querySelector('#back'), scanButton=document.querySelector('#scan');
const escapeHtml=value=>String(value).replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
function icon(name) {
  return '<svg class="lucide" aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">'+icons[name].body+'</svg>';
}
function size(bytes) {
  const units=['B','K','M','G','T'];
  let index=0;
  while(bytes>=1024 && index<units.length-1){ bytes/=1024; index++; }
  return (index?bytes.toFixed(1):bytes)+' '+units[index];
}
async function api(action,body,options={}) {
  const response=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Insight':'1'},body:JSON.stringify(body),...options});
  const result=await response.json();
  if(!response.ok) throw new Error(result.message);
  return result;
}
const previewParams=new URLSearchParams(location.search);
const initialView=previewParams.get('view')==='map'?'map':'list';
let mapTrail=location.hash && initialView==='map'?previewParams.getAll('dir'):[];
let mapOffset=0, mapRequest=0, nextMapLocation=null;
let detailPane=null;
let overview, category='', offset=0, request=0, chatFilter='all', fileView=initialView, homeView=initialView;
const current=()=>overview?.projects.find(project=>encodeURIComponent(project.id)===location.hash.slice(1));
const projectTip=document.createElement('div');
projectTip.className='category-tip';
projectTip.setAttribute('role','tooltip');
document.body.append(projectTip);
function showCategoryTip(event){
  const row=event.target.closest('.project-row');
  if(!row&&!event.target.matches('.category-help'))return;
  if(row&&event.target.closest('.stop-process'))return hideCategoryTip();
  const tip=row?projectTip:event.target.nextElementSibling;
  if(row)tip.textContent=row.querySelector('.project-item').getAttribute('aria-description');
  const rect=(row||event.target).getBoundingClientRect();
  const x=event.clientX??rect.left+rect.width/2, y=event.clientY??rect.bottom;
  tip.classList.add('visible');
  const place=(p,length,limit)=>Math.max(10,Math.min(limit-length-10,
    p+14+length<=limit-10?p+14:p-length-14));
  tip.style.left=place(x,tip.offsetWidth,document.documentElement.clientWidth)+'px';
  tip.style.top=place(y,tip.offsetHeight,innerHeight)+'px';
}
function hideCategoryTip(){
  projectTip.classList.remove("visible");
  content.querySelector('.category-tip.visible')?.classList.remove('visible');
}
for(const type of ['pointerover','pointermove','focusin'])content.addEventListener(type,showCategoryTip);
for(const type of ['pointerout','focusout'])content.addEventListener(type,e=>{
  if(e.target.closest('.project-row,.category-help'))hideCategoryTip();
});
window.addEventListener('resize',hideCategoryTip);
window.addEventListener('scroll',hideCategoryTip,true);
window.addEventListener('blur',hideCategoryTip);
window.addEventListener('hashchange',hideCategoryTip);
document.addEventListener('keydown',e=>{if(e.key==='Escape')hideCategoryTip();});
let activity={},checking=false;
function usageLabel(reason){
  if(!reason)return '';
  const stop=reason.startsWith('程序占用：')?'<button type="button" class="stop-process" aria-label="结束进程" title="结束进程">'+icon('close')+'</button>':'';
  return '正在使用 · '+escapeHtml(reason)+stop;
}
content.addEventListener('click',async event=>{
  const button=event.target.closest('.stop-process');
  if(!button)return;
  event.preventDefault();
  event.stopImmediatePropagation();
  const id=button.closest('[data-usage]').dataset.usage;
  if(!activity[id]?.startsWith('程序占用：'))return refreshUsage();
  const name=activity[id].slice('程序占用：'.length);
  button.disabled=true;
  try{
    const target=await api('project-process',{id,name});
    if(window.confirm('结束进程 '+target.name+'（PID '+target.pid+'）？\n'+target.path+'\n\n将强制结束此进程，未保存的内容可能丢失。')){
      const result=await api('project-process',{id,name,target,confirm:true});
      if(result.stopped){
        pendingRefresh.add(id);
        refreshStoppedProject();
      }
    }
  }catch(error){window.alert(error.message);}
  finally{button.disabled=false;refreshUsage();}
},true);
function usageFlag(id){
  return '<span class="usage-flag" data-usage="'+escapeHtml(id)+'">'+usageLabel(activity[id])+'</span>';
}
async function refreshUsage(){
  if(checking||!overview||document.hidden||batchDialog.open||moving)return;
  checking=true;
  try{
    activity=await api('project-activity',{});
    content.querySelectorAll('[data-usage]').forEach(el=>{
      const reason=activity[el.dataset.usage]||'';
      if(el.dataset.reason!==reason){el.innerHTML=usageLabel(reason);el.dataset.reason=reason||'';}
    });
  }catch{content.querySelectorAll('[data-usage]').forEach(el=>{delete el.dataset.reason;el.textContent='占用状态未知'});}
  finally{checking=false;}
}
setInterval(refreshUsage,10000);
document.addEventListener('visibilitychange',refreshUsage);
const picked=new Set();
const batchDialog=document.querySelector('#batchDialog');
const batchConfirm=document.querySelector('#batchConfirm'),batchCancel=document.querySelector('#batchCancel');
const batchTitle=document.querySelector('#batchTitle'),batchNote=document.querySelector('#batchNote'),batchItems=batchDialog.querySelector('ul');
let batchAction=null, moving=false, previewVersion=0;
let activePreview=null;
function cancelPreview(){
  const current=activePreview;
  activePreview=null;
  if(!current)return;
  current.controller.abort();
  api('project-batch',{action:'cancel-preview',previewId:current.id},{keepalive:true})
    .catch(()=>{statusLine.textContent='未收到取消确认，后台可能仍在检查。';});
}
function requestPreview(payload){
  const controller=new AbortController();
  const id=crypto.randomUUID();
  activePreview={controller,id};
  return api('project-batch',{...payload,previewId:id},{signal:controller.signal});
}
window.addEventListener('pagehide',cancelPreview);
function beginPreview(title,items,note=''){
  cancelPreview();
  const version=++previewVersion;
  openBatch(title,note+'正在核对移入范围…',items,null);
  batchCancel.textContent='取消';
  batchConfirm.hidden=false;
  batchConfirm.textContent='检查中…';
  return version;
}
function previewActive(version){return batchDialog.open && version===previewVersion;}
batchCancel.onclick=()=>batchDialog.close();
batchDialog.oncancel=e=>{if(moving)e.preventDefault();};
batchDialog.onclose=()=>{
  if(batchDialog.open)return;
  cancelPreview();
  const version=++previewVersion;
  batchAction=null;
  // Cancel work immediately, but keep the contents in place through the exit transition.
  Promise.allSettled(batchDialog.getAnimations().map(a=>a.finished)).then(()=>{
    if(!batchDialog.open&&version===previewVersion)batchItems.replaceChildren();
  });
};
function openBatch(title,note,items,action,label){
  batchDialog.classList.remove('file-review','has-risk');
  batchTitle.after(batchNote);
  batchItems.scrollTop=0;
  batchTitle.textContent=title;
  batchNote.textContent=note;
  batchItems.innerHTML=items;
  batchAction=action;
  batchConfirm.hidden=!action;
  batchConfirm.disabled=!action;
  batchConfirm.textContent=label||'确认';
  batchCancel.textContent=action?'取消':'关闭';
  if(!batchDialog.open) batchDialog.showModal();
}
function closeSettings(focus=false){
  const toggle=content.querySelector('#quickToggle[aria-expanded=true]');
  if(!toggle)return;
  toggle.setAttribute('aria-expanded','false');
  if(focus)toggle.focus();
}
document.addEventListener('pointerdown',e=>{if(!e.target.closest('.quick-menu'))closeSettings();});
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeSettings(true);});
const vault=document.querySelector('#vault'),rows=vault.querySelector('#vaultRows');
const vaultTools=vault.querySelector('.vault-tools'),vaultFoot=vault.querySelector('footer'),vaultTitle=vault.querySelector('h2');
const vaultSelect=vault.querySelector('#vaultSelect'),vaultAll=vault.querySelector('#vaultAll'),restorePicked=vault.querySelector('#restorePicked');
const vaultSelection=new Set();
const pageSelect=vault.querySelector('#vaultPageSelect');
let kind='',records=[],vaultVersion=0,previewRecord=null,scrollBefore=0;
function vaultSize(r){return r.total==null?'容量未知':(r.folders?'约 ':'')+size(r.total);}
function drawVault(){
  pageSelect.hidden=true;
  const types=[...new Set(['','整个项目','项目文件','聊天文件','独立聊天',...records.map(r=>r.kind),kind])];
  const filtered=k=>records.filter(r=>!k||r.kind===k);
  vaultTools.querySelector('nav').innerHTML=types.map(k=>'<button class="chip" aria-pressed="'+(kind===k)+'" data-kind-filter="'+escapeHtml(k)+'">'+escapeHtml(k||'全部')+' '+filtered(k).length+'</button>').join('');
  const visible=filtered(kind);
  rows.innerHTML=visible.map(r=>{
    const units=[r.folders?r.folders+' 个目录':'',r.count>r.folders?(r.count-r.folders)+' 个文件':''].filter(Boolean).join(' · ');
    return '<div class="vault-row"><input type="checkbox" data-vault-pick="'+escapeHtml(r.token)+'" aria-label="选择 '+escapeHtml(r.title)+'" '+(vaultSelection.has(r.token)?'checked':'')+'><div><strong>'+escapeHtml(r.title)+'</strong><small>'+escapeHtml(r.time)+' · '+units+'</small></div><b>'+vaultSize(r)+'</b><button class="button" data-recover="'+escapeHtml(r.token)+'">查看</button><button class="button" data-restore="'+escapeHtml(r.token)+'" title="恢复这条记录的全部内容">恢复</button><button class="button danger" data-delete-record="'+escapeHtml(r.token)+'" title="将这条记录的全部内容移到 Windows 回收站">移到回收站</button></div>';
  }).join('')||'<div class="empty">'+(kind?'没有匹配的记录':'恢复区为空')+'</div>';
  vaultSelect.hidden=!visible.length;
  syncRestore();
  rows.scrollTop=0;
  const unknown=visible.filter(r=>r.total==null).length;
  vaultFoot.textContent='当前 '+visible.length+' 批 · '+(unknown?'已知 ':'')+(visible.some(r=>r.folders&&r.total!=null)?'约 ':'')+size(visible.reduce((n,r)=>n+(r.total||0),0))+(unknown?' · '+unknown+' 批容量未知':'')+'　恢复区和 Windows 回收站中的文件仍占用磁盘空间。';
}
async function fetchVault(){
  const version=++vaultVersion;
  try{
    const result=await api('project-recovery',{});
    if(version!==vaultVersion)return;
    records=result;drawVault();
  }catch(e){if(version===vaultVersion)rows.textContent=e.message;}
}
function recoveryList(){
  pageSelect.hidden=true;vaultSelection.clear();vaultSelect.hidden=true;previewRecord=null;kind='';records=[];
  vaultTools.hidden=false;vaultTitle.innerHTML=icon('archive-restore')+'恢复区';
  rows.textContent='正在读取…';vaultFoot.replaceChildren();vaultTools.querySelector('nav').replaceChildren();
  if(!vault.open)vault.showModal();fetchVault();
}
vault.querySelector('#vaultClose').innerHTML=icon('close');
vault.querySelector('#vaultClose').onclick=()=>vault.close();
vault.onclose=()=>{vaultVersion++;};
function syncRestore(){
  const boxes=[...rows.querySelectorAll('[data-vault-pick]')];
  const n=vaultSelection.size;
  vaultAll.checked=n>0&&n===boxes.length;
  vaultAll.indeterminate=n>0&&n<boxes.length;
  restorePicked.hidden=!n;
  if(n)restorePicked.textContent='批量恢复（'+n+'）';
  vaultSelect.querySelector('small').textContent=moving?'正在处理…':overview.running?'扫描结束后可恢复或移到回收站':'';
  restorePicked.disabled=moving||overview.running;
  const del=vaultFoot.querySelector('#deletePicked');
  if(del)del.disabled=moving||overview.running||!rows.querySelector('[data-delete-index]:checked');
  rows.querySelectorAll('[data-restore],[data-delete-record]').forEach(b=>b.disabled=moving||overview.running);
}
vault.onchange=e=>{
  const target=e.target;
  if(target!==vaultAll&&!target.hasAttribute('data-vault-pick'))return;
  if(target===vaultAll)rows.querySelectorAll('[data-vault-pick]').forEach(box=>box.checked=target.checked);
  vaultSelection.clear();
  rows.querySelectorAll('[data-vault-pick]:checked').forEach(box=>vaultSelection.add(box.dataset.vaultPick));
  syncRestore();
};
async function previewPaths(r,start){
  const version=++vaultVersion;
  vaultSelect.hidden=vaultTools.hidden=true;vaultTitle.textContent='原路径 · '+r.title;
  pageSelect.hidden=true;
  rows.textContent='正在读取…';
  vaultFoot.innerHTML='<div class="delete-tools"><button class="button" data-return>返回列表</button></div>';
  try{
    const result=await api('project-recovery',{token:r.token,offset:start});
    if(version!==vaultVersion)return;
    rows.innerHTML=result.paths.map((path,i)=>{
      const bytes=result.sizes[i];
      if(bytes===null)return '<div class="vault-path">'+escapeHtml(path)+'</div>';
      return '<label class="vault-path"><input type="checkbox" data-delete-index="'+(start+i)+'"><span>'+
        escapeHtml(path)+'</span><small>'+size(bytes)+'</small></label>';
    }).join('');
    rows.scrollTop=0;
    const pages=Math.ceil(result.count/50);
    if(pages>1)vaultFoot.insertAdjacentHTML('beforeend','<nav><button class="button" data-start="'+(start-50)+'" '+(start?'':'disabled')+'>上一页</button>第 '+(start/50+1)+' / '+pages+' 页<button class="button" data-start="'+(start+50)+'" '+(start+50>=result.count?'disabled':'')+'>下一页</button></nav>');
    vaultFoot.insertAdjacentHTML('beforeend','<span>共 '+result.count+' 个路径 · '+vaultSize(r)+'</span>');
    if(result.sizes.some(n=>n!==null)){
      pageSelect.hidden=false;
      vaultFoot.querySelector('.delete-tools').insertAdjacentHTML('beforeend',
        '<button class="button danger" id="deletePicked" disabled>移到回收站</button>');
      const all=pageSelect.querySelector('input'),del=vaultFoot.querySelector('#deletePicked');
      const boxes=[...rows.querySelectorAll('[data-delete-index]')];
      const selected=()=>boxes.filter(el=>el.checked).map(el=>Number(el.dataset.deleteIndex));
      function syncDelete(){
        const n=selected().length;
        all.checked=n===boxes.length;
        all.indeterminate=n>0&&!all.checked;
        del.disabled=!n||moving||overview.running;
        del.textContent=n?'移到回收站（'+n+'）':'移到回收站';
      }
      syncDelete();
      all.onchange=()=>{boxes.forEach(el=>el.checked=all.checked);syncDelete();};
      boxes.forEach(el=>el.onchange=syncDelete);
      del.onclick=()=>previewVaultDelete(r.token,selected());
    }
    syncRestore();
  }catch(e){if(version===vaultVersion)rows.textContent=e.message;}
}
async function previewVaultDelete(token,indices){
  if(moving||indices?.length===0)return;
  const version=beginPreview('移到 Windows 回收站','');
  try{
    const plan=await requestPreview({action:indices===null?'preview-delete-record':'preview-delete',token,indices});
    if(!previewActive(version))return;
    // A running older service can serve the new dashboard while still deleting permanently.
    if(plan.recycleBin!==true)throw new Error('当前服务不支持移到回收站。请重启空间透视服务后刷新页面。');
    const folders=plan.files.filter(f=>f.folder).length;
    const total=plan.files.reduce((sum,f)=>sum+f.size,0);
    const units=[folders?folders+' 个目录':'',plan.files.length>folders?(plan.files.length-folders)+' 个文件':''].filter(Boolean).join('、');
    openBatch(indices===null?'将整条记录移到回收站？':'将所选文件移到回收站？',
      '恢复区中的 '+units+'（共 '+size(total)+'）将移到 Windows 回收站，仍占用磁盘空间。'+(folders?'包括目录中的全部内容。':'')+
      '原位置的同名文件不受影响。\n从回收站还原会放回暂存目录。若要恢复到原路径，请返回恢复区列表选择「恢复」。',
      plan.files.map(f=>'<li>'+escapeHtml(f.path)+'<small>'+(f.folder?'目录内含 '+f.count+' 个文件 · ':'')+size(f.size)+'</small></li>').join(''),
      {action:'delete-files',ticket:plan.ticket,files:plan.files},'确认移到回收站');
    batchCancel.focus();
  }catch(e){if(previewActive(version))openBatch('无法移到回收站',e.message,'',null);}
}
async function deleteVaultFiles({files,...action}){
  if(moving)return;
  activePreview=null;
  moving=batchConfirm.disabled=batchCancel.disabled=true;
  batchConfirm.textContent='正在移到回收站…';
  try{
    const result=await api('project-batch',{...action,confirmed:true});
    const failed=new Set(result.failed.map(f=>f.path));
    const errors=result.failed.map(f=>'<li><strong class="risk-note">移入失败</strong> '+escapeHtml(f.path)+'<small>'+escapeHtml(f.message)+'</small></li>');
    const moved=files.filter(f=>!failed.has(f.path)).map(f=>'<li>原路径　'+escapeHtml(f.path)+'<small>Windows 还原位置　'+escapeHtml(f.binPath)+'</small></li>');
    const title=result.deleted?'已将 '+result.deleted+' 项移到 Windows 回收站':'未能移到回收站';
    const note=[errors.length&&errors.length+' 项移入失败，请核对恢复区。',
      result.deleted&&'可从回收站将文件或目录拖到所需位置。选择「还原」会放回下方的暂存目录，Windows 可能提示你重新创建该目录。'].filter(Boolean).join('\n');
    openBatch(title,note,errors.concat(moved).join(''),null);
  }catch(e){openBatch('请核对恢复区和回收站',e.message,'',null);}
  finally{
    moving=batchCancel.disabled=false;
    batchCancel.focus();
    pageSelect.hidden=true;vaultSelection.clear();previewRecord=null;vaultTools.hidden=false;
    vaultTitle.innerHTML=icon('archive-restore')+'恢复区';
    vaultFoot.replaceChildren();rows.textContent='正在读取…';
    await fetchVault();
  }
}
vault.onclick=e=>{
  const b=e.target.closest('button');if(!b)return;
  if(b.hasAttribute('data-kind-filter')){if(kind!==b.dataset.kindFilter)vaultSelection.clear();kind=b.dataset.kindFilter;drawVault();}
  if(b.dataset.deleteRecord)return previewVaultDelete(b.dataset.deleteRecord,null);
  if(b.dataset.recover){
    
    previewRecord=records.find(r=>r.token===b.dataset.recover);
    scrollBefore=rows.scrollTop;previewPaths(previewRecord,0);
  }
  if(b.hasAttribute('data-start'))previewPaths(previewRecord,Number(b.dataset.start));
  if(b.hasAttribute('data-return')){
    vaultVersion++;vaultTools.hidden=false;vaultTitle.innerHTML=icon('archive-restore')+'恢复区';
    drawVault();rows.scrollTop=scrollBefore;
  }
  if((b===restorePicked||b.dataset.restore)&&!moving&&!overview.running){
    const tokens=b===restorePicked?[...vaultSelection]:[b.dataset.restore];
    if(tokens.length)runBatch({action:'restore',tokens});
  }
};
content.addEventListener('click',async event=>{
  const toggle=content.querySelector('#quickToggle');
  if(event.target.closest('#quickToggle')){
    toggle.setAttribute('aria-expanded',String(toggle.getAttribute('aria-expanded')!=='true'));
    return;
  }
  if(event.target.closest('#recoveryList')){
    closeSettings(true);
    return recoveryList();
  }
  if(event.target.id!=='batchDelete') return;
  const items=overview.projects.filter(p=>picked.has(p.id));
  if(!items.length) return;
  const projects=items.filter(p=>!p.chatOnly).length;
  const summary=[projects?projects+' 个项目':'',items.some(p=>p.chatOnly)?'独立聊天引用文件':''].filter(Boolean).join(' · ');
  const rows=items.map(p=>'<li class="review-file project-review">'+icon(p.chatOnly?'files':'folder')+
    '<strong>'+escapeHtml(p.name)+'</strong><b>'+size(p.size)+'</b>'+
    p.roots.map(root=>'<small>'+escapeHtml(root)+'</small>').join('')+'</li>').join('');
  const title='移入恢复区';
  const version=beginPreview(title,rows,'');
  styleReview(title,summary,false);
  try{
    const plan=await requestPreview({action:'preview',ids:items.map(p=>p.id)});
    if(!previewActive(version))return;
    const attached=plan.moves.filter(m=>m.size!==null&&!m.optional);
    const warnings=new Set(plan.overlaps.map(name=>'目录重叠，移动可能影响 '+name));
    if(plan.incomplete.length)warnings.add(plan.incomplete.join('、')+' 扫描不完整，可能遗漏文件或引用');
    for(const p of items)if(activity[p.id])warnings.add(p.name+' 正在使用，移动可能失败。'+activity[p.id]);
    const action={action:'remove',token:plan.token,selected:[]};
    const requiredRows=[],optionalRows=[];
    plan.moves.forEach((m,i)=>{
      if(m.size===null)return;
      const name=m.src.split(/[\\/]/).pop();
      const prefix=m.optional?'<input type="checkbox" data-extra="'+i+'">':icon('files');
      const body=prefix+'<span>'+escapeHtml(name)+'</span><b>'+size(m.size)+'</b><small>'+
        escapeHtml(m.src.slice(0,-name.length))+'</small>';
      if(m.optional)optionalRows.push('<label>'+body+'<small class="risk-note">'+escapeHtml(m.optional)+'</small></label>');
      else requiredRows.push('<div>'+body+'</div>');
    });
    const group=(label,list,expanded)=>list.length?'<li class="review-extras"><details '+(expanded?'open':'')+
      '><summary>'+label+'<b>'+list.length+'</b></summary>'+list.join('')+'</details></li>':'';
    const note=[projects?'将移入整个项目目录，包括未统计的内容。':'',plan.kept?'已跳过 '+plan.kept+' 个受保护的文件。':''].join('');
    openBatch(title,note,reviewWarnings(warnings)+rows+group('一并移入的外部文件',requiredRows,false)+
      group('共享文件 · 勾选后移入',optionalRows,true),action,'确认移入');
    styleReview(title,summary,warnings.size);
    function syncExtras(){
      action.selected=[...batchItems.querySelectorAll('[data-extra]:checked')].map(el=>Number(el.dataset.extra));
      const count=attached.length+action.selected.length;
      action.summary=[projects?projects+' 个项目':'',count?count+' 个外部文件':''].filter(Boolean).join('、');
      batchConfirm.disabled=!projects&&!count;
      batchTitle.querySelector('.review-meta').textContent=summary+' · '+count+' 个外部文件';
      batchConfirm.textContent=warnings.size?'了解风险，继续移入':'确认移入';
    }
    batchItems.querySelectorAll('[data-extra]').forEach(el=>el.onchange=syncExtras);
    syncExtras();
  }catch(e){if(previewActive(version))openBatch('暂时无法移除',e.message,rows,null);}
});
vault.oncancel=e=>{if(moving)e.preventDefault();};
batchConfirm.onclick=()=>batchAction?.action==='delete-files'?deleteVaultFiles(batchAction):runBatch(batchAction);
let noticeTimer;
function showMoveNotice(summary,restored=false){
  const notice=document.getElementById('moveNotice');
  clearTimeout(noticeTimer);
  notice.textContent=restored?summary:'操作完成 · '+summary+'已移入恢复区';
  noticeTimer=setTimeout(()=>{notice.textContent='';},4500);
}
function riskRows(plan,ids,extra=[]){
  const warnings=[...extra];
  if(plan.incomplete?.length)warnings.push('扫描不完整，可能遗漏文件或引用：'+plan.incomplete.join('、'));
  for(const id of ids)if(activity[id])warnings.push('正在使用，移动可能失败：'+activity[id]);
  return warnings.map(text=>'<li class="risk-note">'+escapeHtml(text)+'</li>').join('');
}
async function runBatch(action){
  if(!action||moving)return;
  activePreview=null;
  moving=batchConfirm.disabled=batchCancel.disabled=true;
  if(action.action==='restore'){
    vault.inert=true;
    syncRestore();
  }
  batchConfirm.textContent=action.action==='remove'?'正在移入恢复区…':'恢复中…';
  try{
    const {summary,...payload}=action;
    batchItems.querySelectorAll('[data-extra]').forEach(el=>el.disabled=true);
    const result=await api('project-batch',{...payload,confirmed:true});
    if(result.reconfirm){
      const changes=result.changes.map(m=>'<li>'+escapeHtml(m.src)+'<small class="risk-note">'+
        (m.size===null?'目录已修改，将移入当前目录及其全部内容':'文件已修改，最新大小 '+size(m.size))+'</small></li>').join('');
      const choices=result.optional.map(m=>'<li><label><input type="checkbox" data-extra="'+m.index+'"> 同时移入 · '+
        size(m.size)+'<small>'+escapeHtml(m.src)+'</small></label></li>').join('');
      const retry={action:'remove',token:result.token};
      openBatch('移入范围需要重新确认','尚未移动文件。请核对以下变化。'+(choices?'新增共享文件默认保留。':''),
        riskRows({},[],result.notices)+changes+choices,retry,'重新确认移入');
      const updateRetry=()=>{
        retry.selected=[...batchItems.querySelectorAll('[data-extra]:checked')].map(el=>Number(el.dataset.extra));
        const count=result.count-result.optional.length+retry.selected.length;
        retry.summary=count+' 个路径';
        batchConfirm.disabled=!count;
        batchConfirm.textContent='重新确认移入（'+count+' 个路径）';
      };
      batchItems.querySelectorAll('[data-extra]').forEach(el=>el.onchange=updateRetry);
      updateRetry();
      batchItems.scrollTop=0;
      return;
    }
    vault.close();
    picked.clear();
    if(current()){offset=0;lastDetail=null;content.replaceChildren();}
    batchDialog.close();
    if(action.action==='remove')showMoveNotice(summary);
    else if(result.failed.length){
      openBatch('恢复结果','已恢复 '+result.restored+' 条，失败 '+result.failed.length+' 条。未恢复的记录仍保留在恢复区。',
        result.failed.map(f=>'<li><strong>'+escapeHtml(f.title)+'</strong><small style="white-space:pre-line">'+escapeHtml(f.message)+'</small></li>').join(''),null);
    }else showMoveNotice('恢复成功 · 已将 '+result.restored+' 条记录恢复到原位置',true);
    if(current())scanningId=current().id;
    await scan();
  }catch(e){vault.close();openBatch('操作未完成',e.message,'',null);await scan();}
  finally{vault.inert=false;moving=batchCancel.disabled=vault.querySelector('#vaultClose').disabled=false;}
};
function syncSelection(){
  const checks=[...content.querySelectorAll('[data-pick]')];
  const all=content.querySelector('#pickAll');
  if(!all) return;
  content.querySelector('.batch-actions').hidden=homeView!=='list';
  for(const box of checks) box.checked=picked.has(box.dataset.pick);
  const n=checks.filter(box=>box.checked).length;
  all.disabled=!checks.length;
  all.checked=n>0 && n===checks.length;
  all.indeterminate=n>0 && n<checks.length;
  const del=content.querySelector('#batchDelete');
  del.hidden=!n;
  del.disabled=overview.running;
  const recover=content.querySelector('#recoveryList');
  recover.setAttribute('aria-label','恢复区'+(overview.recoveryCount?'（'+overview.recoveryCount+'）':''));

  if(n)del.textContent='移入恢复区（'+n+'）';
}
content.addEventListener('change',({target})=>{
  if(target.id==='pickAll'){
    for(const box of content.querySelectorAll('[data-pick]')){
      if(target.checked) picked.add(box.dataset.pick); else picked.delete(box.dataset.pick);
    }
  }else if(target.hasAttribute('data-pick')){
    if(target.checked) picked.add(target.dataset.pick); else picked.delete(target.dataset.pick);
  }else return;
  syncSelection();
});
function list() {
  const projects=overview.projects.slice();
  hideCategoryTip();
  const listNode=content.querySelector('.project-list');
  content.querySelectorAll('[data-home-view]').forEach(button=>button.setAttribute('aria-pressed',button.dataset.homeView===homeView));
  disposeTreemap();
  if(homeView==='map'){
    listNode.innerHTML=treemapMarkup();
    syncSelection();
    const items=projects.map(project=>({
      name:project.name,value:project.size,projectId:project.id,
      children:mapNodes(project.preview || [],[],project.id)
    }));
    mountTreemap(items,item=>{
      fileView='map';
      nextMapLocation={id:item.projectId,trail:item.path?item.target.slice(0,-1):item.target || [],file:item.path?item:null};
      location.hash=encodeURIComponent(item.projectId);
    });
    return;
  }
  listNode.innerHTML=projects.map(project=>
    '<div class="panel project-row"><label class="batch-check"><input type="checkbox" data-pick="'+escapeHtml(project.id)+'" aria-label="选择 '+escapeHtml(project.name)+'"></label>'+
    '<a class="project-item" aria-description="'+(project.ready?(project.logs||0).toLocaleString()+' 条聊天 · '+project.count.toLocaleString()+' 个文件':'等待扫描')+'" href="#'+encodeURIComponent(project.id)+'"><span class="tool-icon">'+icon('folder')+
    '</span><span><strong>'+escapeHtml(project.name)+usageFlag(project.id)+'</strong><small>'+escapeHtml(project.roots.join(' · '))+
    '</small>'+(project.skipped?'<small>统计不完整 · 跳过 '+project.skipped+' 项</small>':'')+(project.ready?'':'<small>'+(project.cached?'上次扫描':'等待扫描')+'</small>')+'</span><b class="project-size">'+(project.ready||project.cached?size(project.size):'—')+
    '</b>'+icon('next')+'</a></div>').join('') || '<p class="empty">没有匹配的本地项目。</p>';
  syncSelection();
}
let lastDetail;
async function render(quiet=false) {
  const version=++request;
  if(!overview) return;
  const project=current();
  if(!quiet){lastDetail=null;if(project)disposeTreemap();}
  document.querySelector('.hero').hidden=!project;
  toolbar.hidden=Boolean(project);
  back.hidden=!project;
  statusLine.textContent='';
  if(project){
    const names=project.roots.map(root=>root.split(/[\\/]/).filter(Boolean).pop());
    back.innerHTML=icon('back')+' '+escapeHtml(names.join(' · ') || project.name);
  }
  if(!project){
    if(content.querySelector('.project-list')){list();return;}
    content.innerHTML='<div class="batch-tools"><div class="batch-actions"><label class="batch-check"><input type="checkbox" id="pickAll">全选</label><button class="button danger" id="batchDelete" hidden>移入恢复区</button></div>'+viewButtons('home-view')+'</div><div class="project-list" aria-label="项目列表" role="region" tabindex="0"></div>'+
      '<div class="quick-menu"><button id="quickToggle" title="设置" aria-label="设置" aria-expanded="false" aria-controls="recoveryList">'+icon('settings')+'</button>'+
      '<button id="recoveryList">'+icon('archive-restore')+'</button></div>';
    list();
    return;
  }
  if(!project.ready || project.error){
    content.replaceChildren(); statusLine.textContent=project.error || '此项目正在等待扫描。'; return;
  }
  if(!quiet)statusLine.textContent='正在读取文件明细…';
  try{
    const result=await api('project-files',{id:project.id,offset,category});
    if(version!==request) return;
    statusLine.textContent='';
    const signature=JSON.stringify([project.id,project.roots,project.size,project.count,project.unreadLogs,project.skipped,result]);
    if(quiet && fileView==='list' && lastDetail===signature && content.querySelector('.project-info time')){
      content.querySelector('.project-info time').innerHTML=icon('clock-3')+'上次扫描 '+escapeHtml(project.time);
      return;
    }
    lastDetail=signature;
    if(quiet)disposeTreemap();
    const options=['','媒体','库','缓存','其他'].map(name=>[name,name?name+' · '+size(result.groups[name]?.size||0):'全部']);
    content.innerHTML='<section class="panel project-meta" aria-label="项目概览"><div class="project-metrics">'+
      '<span><b>'+size(project.size)+'</b>占用空间</span>'+
      (project.skipped?'<span>跳过 '+project.skipped+' 项</span>':'')+
      (project.unreadLogs?'<span>'+project.unreadLogs+' 条无法读取</span>':'')+
      '</div><div class="project-info">'+(project.roots.length?'<span>'+icon('folder')+escapeHtml(project.roots.join(' · '))+'</span>':'')+
      usageFlag(project.id)+'<time>'+icon('clock-3')+'上次扫描 '+escapeHtml(project.time)+'</time></div></section>'+
      '<section class="panel" id="detail-body"><div class="detail-tabs" aria-label="项目内容" role="tablist"><button role="tab" aria-selected="true" id="tab-files" aria-controls="pane-files"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z" />  <path d="M14 2v5a1 1 0 0 0 1 1h5" />  <path d="M10 9H8" />  <path d="M16 13H8" />  <path d="M16 17H8" /></svg> 文件 <em>'+project.count.toLocaleString()+'</em></button><button role="tab" aria-selected="false" id="tab-chats" aria-controls="pane-chats"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect width="20" height="5" x="2" y="3" rx="1" />  <path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8" />  <path d="M10 12h4" /></svg> 聊天 <em>'+project.logs+'</em></button></div><div role="tabpanel" id="pane-files" aria-labelledby="tab-files"><div class="category-bar"><div class="file-filters">'+options.map(([value,label])=>
      '<button class="chip" data-category="'+value+'" aria-pressed="'+(value===category)+'">'+label+'</button>').join('')+
      '<button class="category-help" aria-label="分类说明" aria-describedby="category-tip">?</button>'+
      '<div role="tooltip" class="category-tip" id="category-tip">全部包含所有已统计的文件。<br>媒体文件包括图片、音频和动态影像等。<br>库包括项目依赖、程序库和模型文件。<br>缓存包括缓存目录中的文件和剪辑代理。<br>其他包括源码、文档、Git 历史及未识别的文件。<br>同一文件优先按缓存目录、库目录分类，再看扩展名。</div></div>'+
      viewButtons('view',fileView)+'</div>'+
      (!result.count?'<p class="empty">此分类暂无文件</p>':fileView==='map'?treemapMarkup():'<div class="table-wrap file-scroll" tabindex="0"><table><thead><tr><th><input type="checkbox" data-check-page aria-label="全选本页可选文件" title="全选本页可选文件"></th><th><button class="button danger" data-remove-files hidden>移入恢复区</button><button class="button danger" hidden data-remove-all="'+result.count+'" title="移除当前列表所有页的文件">全部移入恢复区</button></th><th>来源</th><th>大小</th><th>操作</th></tr></thead><tbody>'+
      result.files.map(file=>'<tr><td>'+fileCheckbox(file)+'</td><td class="project-file"><strong>'+escapeHtml(file.name)+'</strong><span class="path">'+escapeHtml(file.path)+
      '</span></td><td>'+escapeHtml(file.source)+'</td><td>'+size(file.size)+'</td><td><button class="button open-folder" data-path="'+escapeHtml(file.path)+
      '">打开目录</button></td></tr>').join('')+'</tbody></table></div>'+filePager(offset,result.count))+'</div></section>';

    content.querySelectorAll(".file-scroll").forEach(updateFileChecks);
    renderChats(project, result.chats || []);
    const tabs=[...content.querySelectorAll('.detail-tabs button')];
    let mapStarted=false;
    function selectPane(id){
      detailPane=id;
      for(const tab of tabs){
        const active=tab.getAttribute('aria-controls')===id;
        tab.setAttribute('aria-selected',active);
        tab.tabIndex=active?0:-1;
        document.getElementById(tab.getAttribute('aria-controls')).hidden=!active;
      }
      if(id==='pane-files' && result.count && fileView==='map'){
        if(!mapStarted){mapStarted=true;loadDirectoryMap(project);}
        else chart?.resize();
      }
    }
    for(const tab of tabs){
      tab.onclick=()=>selectPane(tab.getAttribute('aria-controls'));
      tab.onkeydown=e=>{
        if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
        e.preventDefault();
        const next=e.key==='Home'?tabs[0]:e.key==='End'?tabs[1]:tabs.find(t=>t!==tab);
        next.click();
        next.focus();
      };
    }
    selectPane(detailPane || (project.chatOnly?'pane-chats':'pane-files'));
  }catch(error){if(version===request) statusLine.textContent=error.message;}
}
function viewButtons(attribute,selected='list'){
  return '<div class="file-filters" aria-label="占用视图">'+
    [['list','列表'],['map','矩形树图']].map(([value,label])=>'<button class="chip view-switch" title="'+label+'" aria-label="'+label+'" data-'+attribute+'="'+value+
    '" aria-pressed="'+(selected===value)+'">'+icon(value==='list'?'list':'overview')+'</button>').join('')+'</div>';
}
function treemapMarkup(){
  return '<nav class="file-filters treemap-path" aria-label="目录路径" hidden></nav><div class="treemap" aria-label="容量占比矩形树图"></div>'+'<div class="hint map-status" role="status"></div>';
}
let chart, chartObserver;
function disposeTreemap(){
  chartObserver?.disconnect();
  chart?.dispose();
  chartObserver=chart=undefined;
}
// Each top-level branch owns a palette. Descendants vary in tone within that family.
const branchColors=[
  ['#0a756c','#60f6cf'], ['#175389','#79bcff'], ['#5345a8','#b7aaff'],
  ['#14617c','#65e0f5'], ['#245d72','#92e0ce'], ['#364695','#8ca8ff']
];
function mapNodes(items,trail,projectId){
  return items.map(item=>{
    const target=item.remainder?trail:[...trail,item.name];
    return {...item,projectId,target,children:item.children && mapNodes(item.children,target,projectId)};
  });
}
// Select the higher contrast label for each interpolated tile.
function tileInk(fill) {
  const linear = echarts.color.parse(fill).slice(0, 3).map(value => {
    const c = value / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  const luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
  return luminance > 0.179 ? '#000' : '#fff';
}

function mountTreemap(items,select){
  const host=content.querySelector('.treemap');
  const mapStatus=content.querySelector('.map-status');
  const data=items.filter(item=>item.value>0);
  const total=data.reduce((sum,item)=>sum+item.value,0);
  if(!total || !window.echarts){
    host.hidden=true;
    mapStatus.textContent=total?'矩形树图组件加载失败，请切换到列表。':'暂无可绘制的文件占用。';
    return;
  }
  const instance=chart=echarts.init(host);
  const measure=document.createElement('canvas').getContext('2d');
  measure.font='100px Arial, "Microsoft YaHei", sans-serif';
  const textWidths=new Map();
  function widthAtUnitSize(name){
    if(!textWidths.has(name)) textWidths.set(name,measure.measureText(name).width/100);
    return textWidths.get(name);
  }
  function styledNodes(){
    const area=host.clientWidth*host.clientHeight;
    function colorNode(item,palette,depth,index){
      const hasChildren=Boolean(item.children?.length);
      const fraction=item.value/total;
      const side=Math.sqrt(fraction*area);
      const tone=depth===0?0.44:0.16+((index*3+depth*2)%9)*0.09;
      const fill=echarts.color.lerp(tone,palette);
      const ink=tileInk(fill);
      const font=Math.max(9,Math.min(hasChildren?45:64,side*(hasChildren?0.081:0.19),side*1.22/Math.max(1,widthAtUnitSize(item.name))));
      const band=Math.ceil(font*1.48);
      return {...item,
        itemStyle:{color:fill,borderColor:hasChildren?fill:echarts.color.lerp(0.76,palette),
          borderWidth:hasChildren?(depth===0?3:1.2):0.55,gapWidth:depth===0?2:1},
        label:{show:side>16,color:ink,fontSize:font},
        upperLabel:{show:hasChildren && side>42,height:band,color:ink,fontSize:font},
        children:item.children?.map((child,i)=>colorNode(child,palette,depth+1,i))
      };
    }
    return data.map((item,i)=>colorNode(item,branchColors[i%branchColors.length],0,i));
  }
  instance.setOption({
    animation:false,
    backgroundColor:'#070e12',
    textStyle:{fontFamily:'Arial, "Microsoft YaHei", sans-serif'},
    tooltip:{renderMode:'html',confine:true,transitionDuration:0,backgroundColor:'#0e191e',borderColor:'#43686b',padding:[8,11],
      textStyle:{color:'#ecfaf9',fontSize:13},extraCssText:'max-width:calc(100% - 8px);white-space:normal;pointer-events:none',
      formatter:params=>{
        const item=params.data;
        if(!item?.name) return '';
        const path=item.path || item.target?.join(' / ') || item.name;
        return '<div class="map-tip"><strong>'+escapeHtml(item.name)+'</strong><span class="map-tip-metrics">'+
          size(item.value)+' · 占比 '+(item.value/total*100).toFixed(1)+'%</span>'+
          (path!==item.name?'<span class="map-tip-path">'+escapeHtml(path)+'</span>':'')+'</div>';
      }},
    series:[{type:'treemap',data:styledNodes(),animation:false,roam:false,nodeClick:false,breadcrumb:{show:false},childrenVisibleMin:64,
      left:0,right:0,top:0,bottom:0,visibleMin:1,sort:'desc',
      label:{position:'inside',padding:1,overflow:'truncate',formatter:'{b}'},
      upperLabel:{position:'insideTopLeft',align:'left',verticalAlign:'top',padding:[1,4],distance:2,overflow:'truncate',formatter:'{b}'},
      levels:[{upperLabel:{show:false},itemStyle:{borderColor:'#070e12',borderWidth:3,gapWidth:6}}],
      emphasis:{upperLabel:{position:'insideTopLeft',align:'left',verticalAlign:'top'},itemStyle:{strokeColor:'#60f6cf',strokeWidth:1}}
    }]
  });
  instance.on('click',params=>{if(params.data?.name) select(params.data);});
  let lastWidth=host.clientWidth,lastHeight=host.clientHeight;
  chartObserver=new ResizeObserver(()=>{
    if(instance.isDisposed() || (host.clientWidth===lastWidth && host.clientHeight===lastHeight)) return;
    lastWidth=host.clientWidth;
    lastHeight=host.clientHeight;
    instance.resize();
    instance.setOption({series:[{data:styledNodes()}]});
  });
  chartObserver.observe(host);
}
async function loadDirectoryMap(project){
  const version=++mapRequest;
  const trail=[...mapTrail];
  const panel=content.querySelector('.treemap-path');
  const host=content.querySelector('.treemap');
  const mapStatus=content.querySelector('.map-status');
  disposeTreemap();
  panel.hidden=false;
  panel.replaceChildren();
  mapStatus.textContent='正在读取目录占用…';
  host.hidden=true;
  function button(container,text,action,active=false){
    const element=document.createElement('button');
    element.type='button';
    element.className='chip';
    element.textContent=text;
    element.disabled=active;
    element.onclick=action;
    container.append(element);
  }
  function navigate(parts,start=0){
    mapTrail=parts;
    mapOffset=start;
    loadDirectoryMap(project);
  }
  if(trail.length) ['项目根目录',...trail].forEach((name,index)=>{
    button(panel,name,()=>navigate(trail.slice(0,index)),index===trail.length);
  });
  try{
    const result=await api('project-treemap',{id:project.id,trail,category,offset:mapOffset});
    if(version!==mapRequest || !panel.isConnected) return;
    const nodes=mapNodes(result.items,trail,project.id);
    if(result.rest) nodes.push({name:'其余条目',value:result.rest,remainder:true});
    host.hidden=false;
    mapStatus.replaceChildren();
    function select(item){
      if(item.directory || (item.remainder && item.target)) navigate(item.target);
      else if(item.remainder) navigate(trail,mapOffset+24<result.count?mapOffset+24:0);
      else if(item.path){
        panel.querySelector('.selected-file')?.remove();
        const selection=document.createElement('div');
        selection.className='selected-file';
        const info=document.createElement('span');
        info.textContent=item.path+' · '+size(item.value);
        selection.append(info);
        button(selection,'打开所在目录',()=>api('project-open',{id:project.id,path:item.path}).catch(error=>{
          statusLine.textContent=error.message;
        }));
        panel.append(selection);
      }
    }
    mountTreemap(nodes,select);
    if(nextMapLocation?.id===project.id){
      if(nextMapLocation.file) select(nextMapLocation.file);
      nextMapLocation=null;
    }
    if(mapOffset) button(panel,'上一组',()=>navigate(trail,mapOffset-24));
    if(mapOffset+24<result.count) button(panel,'下一组',()=>navigate(trail,mapOffset+24));
  }catch(error){
    if(version===mapRequest && panel.isConnected) mapStatus.textContent=error.message;
  }
}
function filePager(start,count,chat=false){
  const step=50, page=Math.floor(start/step)+1, pages=Math.ceil(count/step);
  const nav=(delta,label,disabled)=>'<button class="button" '+(chat?'data-chat-page':'data-page')+'="'+
    (chat?start+delta:delta)+'" '+(disabled?'disabled':'')+'>'+label+'</button>';
  return '<nav class="file-pager" aria-label="文件分页"><div aria-live="polite"><span>第 <b>'+page.toLocaleString()+
    '</b> 页</span><span>每页 '+step+' 条</span><span>共 '+pages.toLocaleString()+' 页</span></div><div>'+
    nav(-step,'上一页',page<=1)+nav(step,'下一页',page>=pages)+'</div></nav>';
}
function fileCheckbox(file){
  const protectedFile=/^[a-z]:[\\/](?:Windows|Program Files(?: \(x86\))?|ProgramData|WindowsApps|Boot|EFI|Recovery)[\\/]/i.test(file.path);
  return '<input type="checkbox" data-file-pick="'+escapeHtml(file.path)+'" data-bytes="'+file.size+'" aria-label="选择 '+escapeHtml(file.name)+'"'+
    (protectedFile?' disabled title="受保护文件"':'')+'>';
}
function updateFileChecks(box){
  const rows=[...box.querySelectorAll('[data-file-pick]:enabled')];
  const selected=rows.filter(el=>el.checked);
  const all=box.querySelector('[data-check-page]');
  all.disabled=!rows.length;
  all.checked=rows.length>0 && rows.length===selected.length;
  all.indeterminate=!!selected.length && !all.checked;
  const del=box.querySelector('[data-remove-files]');
  del.hidden=!selected.length;
  box.querySelector('[data-remove-all]').hidden=!selected.length;
  if(selected.length)del.textContent='移入恢复区（'+selected.length+' · '+size(selected.reduce((sum,el)=>sum+Number(el.dataset.bytes),0))+'）';
}
content.addEventListener('change',e=>{
  const box=e.target.closest('.file-scroll');
  if(!box)return;
  if(e.target.hasAttribute('data-check-page')){
    for(const el of box.querySelectorAll('[data-file-pick]:enabled'))el.checked=e.target.checked;
  }
  updateFileChecks(box);
});
content.addEventListener('click',async e=>{
  const del=e.target.closest('[data-remove-files],[data-remove-all]');
  if(!del)return;
  const box=del.closest('.file-scroll');
  const paths=[...box.querySelectorAll('[data-file-pick]:checked')].map(el=>el.dataset.filePick);
  const bulk=del.hasAttribute('data-remove-all');
  if(!bulk&&!paths.length)return;
  const chat=box.closest('.chat-row')?.dataset.chat;
  const scope=chat?'本条聊天引用的文件':category?'「'+category+'」分类':'当前项目文件列表';
  const project=current();
  const selected=[...box.querySelectorAll('[data-file-pick]:checked')];
  const countHint=bulk?Number(del.dataset.removeAll):paths.length;
  const summary=bulk?'':(' · '+size(selected.reduce((sum,el)=>sum+Number(el.dataset.bytes),0)));
  const entries=bulk?'':selected.map(el=>'<li>'+escapeHtml(el.dataset.filePick)+' · '+size(Number(el.dataset.bytes))+'</li>').join('');
  const version=beginPreview((bulk?'全部移入恢复区':'移入恢复区')+' · '+countHint.toLocaleString()+' 个文件'+summary,entries,bulk?scope+'，包含所有分页。':'');
  try{
    const plan=await requestPreview({action:bulk?'preview-all-files':'preview-files',id:project.id,paths,chat,
      category:chat?'':category,count:Number(del.dataset.removeAll)});
    if(!previewActive(version))return;
    showFileReview(plan,project,bulk,scope);
  }catch(error){if(previewActive(version))openBatch('暂时无法移除',error.message,entries,null);}
});
function showFileReview(plan,project,bulk,scope){
  const {moves}=plan;
  const risky=plan.risky??moves.filter(f=>f.warning).length;
  const count=plan.count??moves.length;
  const total=plan.total??moves.reduce((sum,f)=>sum+f.size,0);
  const summary=count.toLocaleString()+' 个文件 · '+size(total);
  const warnings=new Set(plan.risks||moves.map(f=>f.warning).filter(Boolean));
  if(plan.incomplete?.length)warnings.add('“'+plan.incomplete.join('、')+'”扫描不完整，可能遗漏文件或引用。');
  if(activity[project.id])warnings.add('项目正在使用，移动可能失败。'+activity[project.id]);
  const alert=reviewWarnings(warnings,risky);
  const listed=[...moves,...(plan.resized||[]).filter(m=>!moves.some(f=>f.src===m.src))];
  const files=listed.map(f=>{
    const name=f.src.split(/[\\/]/).pop();
    return '<li class="review-file">'+icon('files')+'<strong>'+escapeHtml(name)+'</strong><b>'+size(f.size)+
      '</b><small>'+escapeHtml(f.src.slice(0,-name.length))+'</small>'+
      (count>1&&f.warning?'<small class="risk-note">'+escapeHtml(f.warning)+'</small>':'')+'</li>';
  }).join('');
  const note=(bulk?scope+'，包含所有分页。':'')+(listed.length<count?'此处展示 '+listed.length+' 个文件。':'');
  const title=bulk?'全部移入恢复区':'移入恢复区';
  openBatch(title,note,alert+files,{action:'remove',token:plan.token,summary},
    risky?(bulk?'了解风险，全部移入':'了解风险，继续移入'):(bulk?'确认全部移入':'确认移入'));
  styleReview(title,summary,warnings.size);
}
function reviewWarnings(warnings,risky=0){
  return warnings.size?'<li class="review-warning"><details open><summary><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 4.2 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4m0 4h.01"/></svg><strong>'+
    (risky?risky+' 个文件存在风险':'移入前请注意')+'</strong></summary><div>'+
    [...warnings].map(text=>'<div>'+escapeHtml(text.replace('版本库内部文件，移除可能损坏仓库，导致历史版本无法读取','这是版本库的内部文件。移入后可能损坏仓库，导致历史版本无法读取').replace(/。+$/,'')+'。')+'</div>').join('')+'</div></details></li>':'';
}
function styleReview(title,summary,hasRisk){
  const help='移入后，原路径将不可用。聊天记录会保留，文件仍占用磁盘空间，可从恢复区还原。';
  batchDialog.classList.add('file-review');
  batchDialog.classList.toggle('has-risk',!!hasRisk);
  batchTitle.innerHTML='<span class="review-mark">'+icon('archive-restore')+'</span><span>'+title+
    '<button type="button" class="review-help" aria-label="移入说明" aria-describedby="reviewTip">?</button>'+
    '<span role="tooltip" id="reviewTip">'+help+'</span><small class="review-meta">'+summary+'</small></span><button class="review-close" aria-label="关闭">'+icon('close')+'</button>';
  batchTitle.querySelector('.review-close').onclick=()=>{if(!moving)batchDialog.close();};
  batchItems.after(batchNote);
  batchDialog.scrollTop=0;
}
function renderChats(project, chats) {

  const panel=document.createElement('section');
  panel.className='chat-panel';
  panel.id='pane-chats';
  panel.setAttribute('role','tabpanel');
  panel.setAttribute('aria-labelledby','tab-chats');
  panel.innerHTML='<div class="file-filters" aria-label="按归档状态筛选">'+[['all','全部'],['active','未归档'],['archived','已归档 '+project.archivedLogs]].map(([value,label])=>
      '<button class="chip" data-chat-filter="'+value+'">'+label+'</button>').join('')+'</div><div class="chat-list"></div>';
  const list=panel.querySelector('.chat-list');
  const sorted=[...chats].sort((a,b)=>b.size-a.size);
  function showChats(){
    panel.querySelectorAll('[data-chat-filter]').forEach(button=>button.setAttribute('aria-pressed',button.dataset.chatFilter===chatFilter));
    const visible=sorted.filter(chat=>chatFilter==='all' || chat.archived===(chatFilter==='archived'));
    list.innerHTML=visible.map(chat=>'<details class="chat-row" data-chat="'+escapeHtml(chat.id)+'"><summary><strong>'+escapeHtml(chat.title)+
      '</strong><span class="hint">'+(chat.archived?'已归档':'未归档')+' · '+(chat.messages?'引用 '+chat.count+' 个文件 · '+size(chat.size):'消息无法读取')+
      '</span></summary><div class="chat-files"></div></details>').join('') || '<p class="hint">这个筛选条件下没有聊天。</p>';
  }
  panel.addEventListener('click',event=>{
    const filter=event.target.closest('[data-chat-filter]');
    if(filter){chatFilter=filter.dataset.chatFilter;showChats();}
    const page=event.target.closest('[data-chat-page]');
    if(page) loadChatFiles(project.id,page.closest('.chat-row'),Number(page.dataset.chatPage));
  });
  list.addEventListener('toggle',event=>{
    const row=event.target;
    if(row.open && row.matches('.chat-row') && !row.querySelector('.chat-files').hasChildNodes()) loadChatFiles(project.id,row,0);
  },true);
  showChats();
  content.querySelector('#detail-body').append(panel);
}
async function loadChatFiles(projectId,row,start){
  const section=row.querySelector('.chat-files');
  section.textContent='正在读取引用文件…';
  try{
    const result=await api('chat-files',{id:projectId,chat:row.dataset.chat,offset:start});
    if(!result.count){section.textContent='未找到可计入的引用文件。';return;}
    section.innerHTML='<div class="table-wrap file-scroll" tabindex="0"><table><thead><tr><th><input type="checkbox" data-check-page aria-label="全选本页可选文件" title="全选本页可选文件"></th><th><button class="button danger" data-remove-files hidden>移入恢复区</button><button class="button danger" hidden data-remove-all="'+result.count+'" title="移除当前列表所有页的文件">全部移入恢复区</button></th><th>类型</th><th>大小</th><th>操作</th></tr></thead><tbody>'+
      result.files.map(file=>'<tr><td>'+fileCheckbox(file)+'</td><td class="project-file"><strong>'+escapeHtml(file.name)+'</strong><span class="path">'+escapeHtml(file.path)+
      '</span></td><td>'+escapeHtml(file.category)+'</td><td>'+size(file.size)+'</td><td><button class="button" data-path="'+escapeHtml(file.path)+
      '">打开目录</button></td></tr>').join('')+'</tbody></table></div>'+
      (result.count>50?filePager(start,result.count,true):'');
    updateFileChecks(section.querySelector('.file-scroll'));
  }catch(error){
    section.innerHTML='<span class="hint">'+escapeHtml(error.message)+'</span> <button class="button" data-chat-page="'+start+'">重试</button>';
  }
}
const usageHelp=document.querySelector('#usageHelp'),usageTip=document.querySelector('#usageTip');
function showUsageTip(){
  if(usageHelp.hidden)return;
  const rect=usageHelp.getBoundingClientRect();
  usageTip.hidden=false;
  const width=usageTip.offsetWidth;
  usageTip.style.left=Math.max(12,Math.min(innerWidth-width-12,rect.left+(rect.width-width)/2))+'px';
  usageTip.style.top=(rect.bottom+9)+'px';
}
function hideUsageTip(){usageTip.hidden=true;}
usageHelp.onmouseenter=usageHelp.onfocus=showUsageTip;
usageHelp.onmouseleave=usageHelp.onblur=hideUsageTip;
usageHelp.onkeydown=e=>{if(e.key==='Escape')hideUsageTip();};
usageHelp.onclick=showUsageTip;
window.addEventListener('resize',hideUsageTip);
window.addEventListener('scroll',hideUsageTip,true);
const toolbar=document.querySelector('#toolbar'), homeScan=document.querySelector('#homeScan');
const progressBar=toolbar.querySelector('.scan-progress');
function updateToolbar(){
  document.body.classList.toggle('readonly',!!overview.warning);
  const compat=document.getElementById('compat');
  const skipped=overview.projects.reduce((n,p)=>n+(p.skipped||0),0);
  const unread=overview.projects.reduce((n,p)=>n+(p.unreadLogs||0),0);
  const notices=[overview.warning,
    overview.invalidRecords && ('有 '+overview.invalidRecords+' 份恢复清单异常，暂停移入。请备份并检查恢复区，有效记录仍可查看。')];
  const details=[
    skipped && ('统计不完整，跳过 '+skipped+' 个文件或目录'),
    unread && ('有 '+unread+' 条聊天无法读取，引用检查可能不完整')];
  usageTip.textContent=details.filter(Boolean).join(' · ');
  usageHelp.hidden=!usageTip.textContent;
  if(usageHelp.hidden||toolbar.hidden)hideUsageTip();
  else if(!usageTip.hidden)showUsageTip();
  compat.textContent=notices.filter(Boolean).join(' · ');
  compat.hidden=!compat.textContent;
  const job=overview.progress;
  const busy=overview.running;
  document.querySelector('#projectCount').textContent=overview.projects.filter(p=>!p.chatOnly).length;
  document.querySelector('#projectSize').textContent=busy&&!overview.snapshot?'—':size(overview.total);
  document.querySelector('#totalLabel').textContent=overview.snapshot?'上次去重后占用':'去重后占用';
  if(homeScan.getAttribute('aria-busy')!==String(busy)){
    homeScan.setAttribute('aria-busy',String(busy));
    homeScan.innerHTML=icon(busy?'loader-circle':'refresh-cw')+(busy?'扫描中':'扫描全部项目');
  }
  progressBar.hidden=!busy;
  const percent=Math.min(100,100*job.done/(job.count||1));
  progressBar.style.setProperty('--done',percent+'%');
  progressBar.setAttribute('aria-valuenow',Math.round(percent));
  document.querySelector('#jobStatus').textContent=busy?
    (job.current?'正在扫描 '+job.current:'准备扫描')+' · 已完成 '+job.done+' / '+job.count+' 项':
    (skipped||unread?'扫描结束 · 统计不完整':'扫描完成')+(job.failed?' · '+job.failed+' 项失败':'');
  document.querySelector('#elapsed').textContent=(busy?'已用 ':'本次用时 ')+job.seconds+' 秒';
}
document.querySelector('#clockIcon').innerHTML=icon('clock-3');
homeScan.onclick=()=>scan(undefined,true);
const fullScan=document.querySelector('#fullScan');
fullScan.onclick=()=>scan(undefined,true,true);
let polling,finishTimer,scanningId;
const pendingRefresh=new Set();
let scansInFlight=0;
function refreshStoppedProject(){
  if(scansInFlight || !pendingRefresh.size || (overview?.running && polling))return;
  const id=pendingRefresh.values().next().value;
  pendingRefresh.delete(id);
  scan(id,true,true);
}
function showScan(percent){
  clearTimeout(finishTimer);
  scanButton.setAttribute('aria-busy',String(percent!=null && percent<100));
  scanButton.style.setProperty('--scanned',(percent||0)+'%');
  scanButton.textContent=percent==null?'优先扫描当前项目':percent===100?'已完成 100%':'扫描中 '+percent+'%';
  if(percent===100)finishTimer=setTimeout(()=>showScan(null),900);
}
async function scan(id,refresh=false,full=false) {
  scansInFlight++;
  fullScan.disabled=homeScan.disabled=scanButton.disabled=true;
  clearTimeout(polling);polling=null;
  try{
    const previous=current();
    if(refresh && id){scanningId=id;if(previous?.id===id)showScan(0);}
    overview=await api('projects',{id,refresh,full});
    if(vault.open)syncRestore();
    updateToolbar();
    const project=current();
    const local=scanningId && scanningId===project?.id;
    if(local)showScan(overview.running?overview.progress.percent:overview.progress.failed?null:100);
    if(!project || !previous?.ready || !content.querySelector('.project-meta'))await render();
    else if((local && !overview.running) || (!local && previous.time!==project.time))await render(true);
    if(!overview.running)refreshUsage();
    if(overview.running) polling=setTimeout(()=>scan(),scanningId?150:1800);
    else scanningId=null;
  }catch(error){scanningId=null;showScan(null);statusLine.textContent=error.message;}
  finally{
    scansInFlight--;
    fullScan.disabled=homeScan.disabled=scanButton.disabled=Boolean(overview?.running && polling);
    refreshStoppedProject();
  }
}
content.addEventListener('click',async event=>{
  const button=event.target.closest('button');
  if(!button) return;
  if('homeView' in button.dataset){picked.clear();homeView=button.dataset.homeView;list();return;}
  const project=current();
  if(!project) return;
  if('view' in button.dataset){fileView=button.dataset.view;render();}
  if('category' in button.dataset){category=button.dataset.category;offset=0;mapTrail=[];mapOffset=0;render();}
  if('page' in button.dataset){offset+=Number(button.dataset.page);render(true);}
  if('path' in button.dataset){
    try{await api('project-open',{id:project.id,path:button.dataset.path});}
    catch(error){statusLine.textContent=error.message;}
  }
});
window.addEventListener('hashchange',()=>{showScan(null);detailPane=null;picked.clear();offset=0;category='';chatFilter='all';mapTrail=nextMapLocation?.id===current()?.id ? (nextMapLocation?.trail || []) : [];mapOffset=0;render();});
scanButton.onclick=()=>scan(current()?.id,true);
setInterval(()=>fetch('/heartbeat',{method:'POST',headers:{'X-Insight':'1'}}).catch(()=>{}),60000);
scan(location.hash.slice(1)||undefined);

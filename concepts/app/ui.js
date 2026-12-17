const $=s=>document.querySelector(s),all=s=>[...document.querySelectorAll(s)]
const mode=document.body.className, dark=mode==='prism',bold=mode==='blocks',air=mode==='tide',reduced=matchMedia('(prefers-reduced-motion:reduce)').matches
const paths={
 home:'M3 3h7v9H3zM14 3h7v5h-7zM3 16h7v5H3zM14 12h7v9h-7z',
 folder:'M3 5q0-1 2-1h5l3 3h7q1 0 1 2v9q0 2-2 2H5q-2 0-2-2ZM3 10h18',
 chat:'M5 4h14q2 0 2 2v10q0 2-2 2h-9l-6 3V6q0-2 1-2M8 9h9m-9 4h6',
 vault:'M4 8h16v12H4zM3 4h18v4H3zM9 12h6',
 scan:'M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6M4 14a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
 search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6',
 list:'M4 6h1m4 0h12M4 12h1m4 0h12M4 18h1m4 0h12',
 sort:'M3 6h11M3 12h8M3 18h5M18 5v14l-4-4m4 4 4-4',
 go:'m9 6 6 6-6 6',x:'M6 6l12 12M18 6 6 18',
 play:'M3 5h18v14H3zM10 9l5 3-5 3Z',sound:'M3 10v4m5-9v14m4-11v8m4-14v20m5-13v6',
 image:'M3 3h18v18H3zM3 18l6-6 4 4 3-4 5 6M15 8h.5',
 code:'m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16',
 db:'M3 6a9 3 0 1 0 18 0 9 3 0 1 0-18 0v12a9 3 0 0 0 18 0V6M3 12a9 3 0 0 0 18 0',
 doc:'M5 3h10l4 5v13H5zM9 12h6m-6 4h4',
 shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5ZM8 11l3 3 5-5',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
 check:'m4 12 5 5L20 6', info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-9v.5',
 back:'M20 12H4m6-6-6 6 6 6'
}
const icon=(key,n=18)=>'<svg aria-hidden="true" width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="'+paths[key]+'"/></svg>'
const colors=dark?['#55efca','#66acff','#b19aff','#ffc57d','#f58faa','#76d8e6']:bold?['#ff774e','#c7b6ff','#dfed7c','#90caff','#ffc654','#ffbbcc']:['#3869fc','#9163ea','#12a998','#ed8260','#499ada','#dd69ad']
const projects=[
 ['城市漫游 · 纪录片','CityWalk',51.6,18,2864,'play','雨夜街景.mov','剪辑城市雨夜片段'],
 ['产品发布媒体文件','LaunchFilm',28.4,12,1478,'sound','发布会配乐.wav','修改片头音乐'],
 ['本地模型实验','LocalModels',18.2,9,382,'db','模型笔记.md','比较模型参数'],
 ['品牌视觉系统','StudioBrand',14.6,24,950,'image','主视觉.png','调整海报配色'],
 ['电商数据看板','Commerce',9.2,16,1836,'code','数据面板.tsx','更新销售图表'],
 ['旅行手册','TravelNotes',6,7,432,'doc','路线手册.pdf','整理行程地图']
].map(([name,folder,size,chats,count,type,file,topic],i)=>({name,folder,size,chats,count,type,file,topic,i,c:colors[i]}))
const sum=(arr,key)=>arr.reduce((s,p)=>s+p[key],0)
let active=projects.slice(),vault=[],view=bold?'map':'list',order=-1,selected=new Set(),busy=false
const brand='<div class="brand"><svg viewBox="0 0 36 36" width="35" height="35"><rect width="36" height="36" rx="10" fill="var(--accent)"/><path stroke="var(--on)" stroke-width="2.5" fill="none" d="M8 9h20v18H8zM20 9v18m0-10h8"/></svg><span>空间透视<small>Codex Disk Insight</small></span></div>'
const nav='<nav><button class="current" data-act="home">'+icon('home')+'空间总览</button><button data-act="chats">'+icon('chat')+'聊天引用</button><button data-act="vault">'+icon('vault')+'恢复区<span id="badge"></span></button></nav>'
const help='<button data-act="info" class="help" aria-label="使用说明">'+icon('info',20)+'</button>'
const status='<div class="state"><i></i>本机模式</div>'
const actions='<div class="actions"><button data-act="full" class="sub">'+icon('shield')+'完整核验</button><button class="primary" data-act="scan">'+icon('scan')+'扫描全部</button></div>'
const scan='<div class="scanstate" aria-live="polite">'+icon('clock',15)+'<span id="status">上次扫描 14:32　·　用时 3.6 秒</span></div>'
const demo='<a class="demo" href="index.html">设计预览　/　切换方案 ↗</a>'
const star='<svg width="45" height="45" viewBox="0 0 100 100" class="star"><path stroke="#fc643c" stroke-width="15" d="M50 1v98M1 50h98M15 15l70 70M85 15 15 85"/></svg>'
const title='<div class="title"><div><h1>'+(bold?'项目空间'+star:'空间总览')+'</h1>'+scan+'</div>'+actions+'</div>'
const stats='<div class="metrics"></div>'
const tools='<div class="tools"><h2 id="heading">项目占用</h2><div class="flex"><label class="search">'+icon('search',16)+'<input placeholder="搜索项目" aria-label="搜索项目" type="search"></label><button data-act="sort" title="按容量升序" aria-label="按容量升序">'+icon('sort')+'</button><div class="switch"><button data-act="list" aria-label="列表">'+icon('list')+'</button><button data-act="map" aria-label="树图">'+icon('home')+'</button></div></div></div>'
const browse='<section class="browse panel">'+tools+'<div id="results"></div><div id="batch"></div></section>'
const extras='<aside class="extras"></aside>'
const header=dark?'<header>'+brand+'<div class="kicker">工作区</div>'+nav+'<div class="sideend">'+status+'<button data-act="info">'+icon('info')+'使用说明</button>'+demo+'</div></header>':'<header><div class="wrap">'+brand+nav+'<div class="flex">'+status+help+'</div></div></header>'
const banner=dark?'<section class="hero panel">'+stats+'<div class="graphic">'+art+'</div></section>':bold?stats:'<section class="hero"><canvas id="waves"></canvas>'+stats+'</section>'
$('#app').innerHTML=header+'<main class="wrap">'+title+'<div class="progress"></div>'+banner+'<div class="layout">'+browse+extras+'</div><footer><span>v0.0.2　·　示例数据，操作仅影响本页</span>'+demo+'</footer></main>'
renderArt()
const unit=n=>'<strong>'+n.toFixed(1)+' <small>GB</small></strong>'
const metrics=()=>{const values=[['去重后占用',unit(sum(active,'size'))],['项目',active.length],['文件',sum(active,'count').toLocaleString('en-US')],['聊天',sum(active,'chats')]]
$('.metrics').innerHTML=values.map(([label,v],i)=>'<div><span>'+label+'</span>'+(i?'<strong>'+v+'</strong>':v)+'</div>').join('')}
const glyph=p=>'<i class="glyph" style="--c:'+p.c+'">'+icon(p.type,20)+'</i>'
const projectLabel=p=>'<span class="pname"><b>'+p.name+'</b><small>D:&#92;Projects&#92;'+p.folder+'</small></span>'
function rows(arr,mini=false){
 return arr.map(p=>'<div class="row '+(mini?'mini':'')+'" style="--c:'+p.c+'">'+(mini?'':'<input aria-label="选择'+p.name+'" type="checkbox" data-select="'+p.i+'" '+(selected.has(p.i)?'checked':'')+'>')+'<button data-open="'+p.i+'">'+glyph(p)+projectLabel(p)+(mini?'':'<span class="chats">'+p.chats+' 条</span><span class="bar"><i style="width:'+p.size/51.6*100+'%"></i></span>')+unit(p.size)+icon('go',16)+'</button></div>').join('')
}
function tree(arr){
 arr=arr.slice().sort((a,b)=>b.size-a.size)
 if(!arr.length)return ''
 function part(list,x,y,w,h){
  if(list.length===1){
   const p=list[0],sticker=bold&&p.i<4&&w>20?'<svg class="stamp" viewBox="0 0 120 120" fill="none" stroke="#23221f" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round">'+stamps[p.i]+'</svg>':''
   return '<button class="tile" data-open="'+p.i+'" style="--c:'+p.c+';left:'+x+'%;top:'+y+'%;width:calc('+w+'% - 6px);height:calc('+h+'% - 6px)"><b>'+p.name+'</b>'+sticker+unit(p.size)+'</button>'
  }
  const total=sum(list,'size'),k=Math.min(list.length-1,list.findIndex((p,i)=>sum(list.slice(0,i+1),'size')>=total*.35)+1)
  const left=list.slice(0,k),right=list.slice(k),f=sum(left,'size')/total
  return w*1.62>=h?part(left,x,y,w*f,h)+part(right,x+w*f,y,w*(1-f),h):part(left,x,y,w,h*f)+part(right,x,y+h*f,w,h*(1-f))
 }
 return '<div class="tree">'+part(arr,0,0,100,100)+'</div>'
}
function refresh(){
 metrics()
 const q=$('input[type=search]').value.toLowerCase().trim()
 const arr=active.filter(p=>(p.name+p.folder).toLowerCase().includes(q)).sort((a,b)=>order*(a.size-b.size))
 $('#heading').textContent=view==='list'?'项目排行':'空间地图'
 $('[data-act=sort]').hidden=view==='map'&&!bold;
 $('.switch').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.act===view))
 $('#results').innerHTML=!arr.length?'<p class="empty">没有匹配的项目</p>':view==='map'?tree(arr):'<div class="thead"><input id="selectAll" type="checkbox" aria-label="全选当前列表" '+(arr.every(p=>selected.has(p.i))?'checked':'')+'><span>项目名称</span><span class="chats">聊天</span><span class="bar">相对大小</span><span>容量</span></div>'+rows(arr)
 $('#badge').textContent=vault.length||''
 $('#batch').innerHTML=selected.size?'<span>已选择 '+selected.size+' 个项目</span><button data-act="clear">取消</button><button data-act="move" class="primary">移入恢复区</button>':''
 const side=$('.extras')
 if(bold){side.innerHTML='<section class="panel"><h2>'+(view==='map'?'容量排行':'空间地图')+'</h2>'+(view==='map'?rows(arr,true):tree(arr))+'</section>';return}
 if(air){side.innerHTML='<section class="panel"><h2>最近引用<button data-act="chats">全部 '+icon('go',14)+'</button></h2>'+active.slice(0,5).map(p=>'<button class="ref" data-topic="'+p.i+'">'+glyph(p)+'<span><b>'+p.file+'</b><small>'+p.topic+'</small></span>'+icon('go',16)+'</button>').join('')+'</section>';return}
 const types=['媒体','依赖库','缓存','其他'],ratios=[.5,.25,.15,.10]
 side.innerHTML='<section class="panel"><h2>文件构成</h2><div class="ring" style="'+(!active.length?'background:var(--line)':'')+'"><div>'+unit(sum(active,'size'))+'<small>总占用</small></div></div>'+types.map((v,i)=>'<div class="legend" style="--c:'+colors[i]+'"><i></i>'+v+unit(ratios[i]*sum(active,'size'))+'</div>').join('')+'</section>'
}
const dlg=$('dialog')
function show(title,content){
 dlg.innerHTML='<h2>'+title+'<button data-act="close" aria-label="关闭">'+icon('x',22)+'</button></h2>'+content
 if(!dlg.open)dlg.showModal()
}
function openProject(i,chat=false){
 const p=projects[i]
 show(p.name,'<p>D:&#92;Projects&#92;'+p.folder+'　·　'+p.size+' GB</p><div class="tabs"><button data-open="'+i+'" aria-pressed="'+!chat+'">文件概览</button><button data-topic="'+i+'" aria-pressed="'+chat+'">聊天引用</button></div>'+(chat?'<p>最近提及该文件的对话</p>'+['项目聊天','归档聊天'].map((x,j)=>'<div class="record">'+icon('chat')+'<span>'+[p.topic,'整理交付文件'][j]+'<small>'+x+'　·　'+p.file+'</small></span></div>').join(''):'<p>'+p.count+' 个文件　·　'+p.chats+' 条聊天</p>'+[p.file,'assets','cache','其他文件'].map((x,j)=>'<div class="record">'+icon(j?'folder':p.type)+'<span>'+x+'</span>'+unit(p.size*[.4,.3,.2,.1][j])+'</div>').join(''))+'<button class="sub" data-move="'+i+'">移入恢复区</button>')
}
let pending=[]
function confirmMove(ids){
 pending=ids
 show('移入恢复区？','<p>'+ids.map(i=>projects[i].name).join('、')+'</p><p>仅模拟移入，不会访问或更改本机文件。移入恢复区仍占用空间。</p><button class="primary" data-act="confirm">确认模拟移入</button>')
}
function scanAll(full){
 if(busy)return
 busy=true;const start=performance.now(),ms=full?3200:1750
 $('.actions').classList.add('running')
 const id=setInterval(()=>{
  const n=Math.min(100,Math.floor((performance.now()-start)/ms*100))
  $('#status').textContent=(full?'正在完整核验':'正在扫描')+'　'+n+'%'
  $('.progress').style.width=n+'%'
  if(n===100){clearInterval(id);busy=false;$('.actions').classList.remove('running');$('.progress').style.width='0';$('#status').textContent=(full?'模拟核验完成':'模拟扫描完成')+' '+new Date().toTimeString().slice(0,5)+'　·　用时 '+(ms/1000).toFixed(1)+' 秒'}
 },40)
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button')
 if(!b){if(e.target===dlg)dlg.close();return}
 const d=b.dataset
 if('open'in d)return openProject(+d.open)
 if('topic'in d)return openProject(+d.topic,true)
 if('move'in d)return confirmMove([+d.move])
 if('restore'in d){const p=projects[+d.restore];active.push(p);active.sort((a,b)=>a.i-b.i);vault=vault.filter(v=>v!==p);dlg.close();refresh();return}
 switch(d.act){
 case 'close':dlg.close();return
 case 'home':$('input[type=search]').value='';selected.clear();view=bold?'map':'list';order=-1;break
 case 'scan':case 'full':return scanAll(d.act==='full')
 case 'sort':order*=-1;break
 case 'map':case 'list':view=d.act;selected.clear();break
 case 'info':return show('关于空间透视','<p>当前为 0.0.2 交互设计稿，全部数据为示例。项目按逻辑大小统计，共享文件在总览中去重。聊天引用表示文件被提及。</p><p>所有模拟操作仅保存在本页，刷新后重置。</p>')
 case 'chats':return show('聊天引用','<p>按项目浏览最近的文件引用。</p>'+(rows(active,true)||'<p>暂无记录</p>').replaceAll('data-open','data-topic'))
 case 'vault':return show('恢复区','<p>移入恢复区仍占用磁盘空间。此处仅展示本页模拟记录。</p>'+(vault.map(p=>'<div class="record">'+glyph(p)+'<span>'+p.name+'</span><button data-restore="'+p.i+'">恢复</button></div>').join('')||'<p class="empty">恢复区为空</p>'))
 case 'move':return confirmMove([...selected])
 case 'clear':selected.clear();break
 case 'confirm':vault.push(...active.filter(p=>pending.includes(p.i)));active=active.filter(p=>!pending.includes(p.i));selected.clear();dlg.close();break
 default:return
 }
 const sort=$('[data-act=sort]');sort.title=order<0?'按容量升序':'按容量降序';sort.setAttribute('aria-label',sort.title);sort.style.transform=order<0?'':'scaleY(-1)'
 refresh()
})
$('input[type=search]').oninput=()=>{selected.clear();refresh()}
document.addEventListener('change',e=>{
 if(e.target.type!=='checkbox')return
 const ids=e.target.id==='selectAll'?all('[data-select]').map(c=>+c.dataset.select):[+e.target.dataset.select]
 ids.forEach(i=>e.target.checked?selected.add(i):selected.delete(i));refresh()
})
refresh()


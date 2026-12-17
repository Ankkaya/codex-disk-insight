const $=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)]
const repo='https://github.com/Ankkaya/codex-disk-insight',command='$skill-installer install '+repo+'/tree/main/skills/codex-disk-insight',question='看看 Codex 项目占用了多少空间。'
const arrow='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M5 12h14M12 5l7 7-7 7"/></svg>'
const copy='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 5V3H3v12h2"/></svg>'
$('header').innerHTML='<a href="#" class="brand"><svg viewBox="0 0 36 36"><rect width="36" height="36" rx="9" fill="var(--accent)"/><path stroke="var(--on)" stroke-width="2.5" fill="none" d="M8 9h20v18H8zM20 9v18m0-10h8"/></svg>Codex Disk Insight</a><nav><a href="#features">功能</a><a href="'+repo+'" target="_blank" rel="noopener">GitHub ↗</a><a href="#install" class="topinstall">安装指南 '+arrow+'</a></nav>'
const mode=document.body.className
const data={
  prism:['从项目到文件，逐层看清。','定位占用','按逻辑大小排列项目。切换列表和树图，逐层找到体积最大的目录。','核对引用','查看普通、归档和独立聊天里提到的文件，核对共享路径。','保留退路','移入恢复区前预览影响范围。需要时按原路径恢复，遇到同名文件会停下。'],
  blocks:['每一块，都有来处。','面积代表大小','同一文件可能被多处引用，总览按文件标识去重，方便判断实际规模。','聊天连着文件','从项目的聊天列表跳到引用文件，确认哪些素材还在其他项目里使用。','给选择留余地','文件先移入本机恢复区，支持按批次恢复。原来的聊天记录会保留。'],
  tide:['从一条对话，找到一个文件。','读懂项目分布','项目按容量排列。点击矩形树图，从整个项目深入到某个文件夹。','追溯聊天引用','从本地历史和会话日志提取路径，覆盖归档及独立聊天。路径只能证明文件被提及。','在本机恢复','移动前核对文件路径和风险提示。随时查看恢复清单，将文件送回原处。']
}[mode]
$('#more').innerHTML='<section class="box details" id="features"><h2>'+data[0]+'</h2><div class="steps">'+[1,3,5].map((i,j)=>'<article><span class="num">0'+(j+1)+' / '+['STORAGE','REFERENCES','RECOVERY'][j]+'</span><h3>'+data[i]+'</h3><p>'+data[i+1]+'</p></article>').join('')+'</div></section><section class="box install" id="install"><div><h2>在 Codex 中安装</h2><p>将安装指令发送到 Codex，完成后重启客户端，再发送示例问题。</p><p>Windows 10 / 11 x64 · 需要本地 Codex 数据<br>移入恢复区仍占用磁盘空间。</p></div><div>'+[command,question].map((v,i)=>'<div class="cmd"><code>'+v+'</code><button data-copy="'+i+'">复制'+(i?'问题':'指令')+'</button></div>').join('')+'</div></section><footer><span>Codex Disk Insight　v0.0.2</span><a href="'+repo+'/issues">反馈问题 ↗</a><a href="index.html">返回三版对比 ↗</a></footer>'
all('[data-copy]').forEach(b=>{if(!b.textContent.trim())b.innerHTML=copy+'复制安装指令';const original=b.innerHTML;b.setAttribute('aria-live','polite');b.onclick=async()=>{try{await navigator.clipboard.writeText(+b.dataset.copy?question:command);b.textContent='已复制，粘贴到 Codex'}catch{const r=document.createRange();r.selectNodeContents(all('code')[+b.dataset.copy||0]);getSelection().removeAllRanges();getSelection().addRange(r);location.hash='install';b.textContent='按 Ctrl+C'}clearTimeout(b.timer);b.timer=setTimeout(()=>b.innerHTML=original,2400)}})
const reduced=matchMedia('(prefers-reduced-motion:reduce)').matches
const observer=new IntersectionObserver(list=>list.forEach(e=>{if(e.isIntersecting){e.target.classList.add('visible');observer.unobserve(e.target)}}))
all('.steps article,.install>div').forEach((el,i)=>{el.classList.add('appear');el.style.transitionDelay=i%3*80+'ms';observer.observe(el)})

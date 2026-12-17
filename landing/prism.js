const $=selector=>document.querySelector(selector)
const all=selector=>[...document.querySelectorAll(selector)]
const controls=all('#layers button')
const volumes=controls.map(button=>Number(button.dataset.size))
const motion=matchMedia('(prefers-reduced-motion:reduce)')
const reduced=motion.matches
const blocks=[[[6,6,145,238],[156,6,88,126],[156,137,88,107]],[[6,6,238,88],[6,99,102,145],[113,99,131,145]],[[6,6,116,116],[127,6,117,116],[6,127,238,117]]]
for(const i of [2,1,0]){
 const color=['#34eac1','#379bf5','#8173ed'][i]
 const y=34+i*98
 const face='transform="matrix(.94 .465 -.94 .465 310 '+y+')"'
 $('#sheets').insertAdjacentHTML('beforeend','<g class="slab" data-i="'+(i+1)+'" fill="'+color+'"><g transform="translate(0 17)"><rect '+face+' width="250" height="250" rx="16" stroke="'+color+'" fill-opacity=".25"/></g><path d="M82 '+(y+119)+'l228 111 228-111v17L310 '+(y+247)+' 82 '+(y+136)+'Z" fill-opacity=".68"/><path d="M82 '+(y+119)+'l228 111 228-111v17L310 '+(y+247)+' 82 '+(y+136)+'Z" fill="url(#side)"/><g '+face+' clip-path="url(#face)"><rect width="250" height="250" rx="15" stroke="white" stroke-width="2" fill-opacity=".22"/>'+blocks[i].map(([x,y,w,h],j)=>'<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="10" fill-opacity="'+[.82,.55,.32][j]+'" stroke="#efffff" stroke-opacity=".78"/><rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="10" fill="url(#'+(j===1?'dots':'shine')+')"/>').join('')+'<path class="sweep" d="M0 0v250" stroke="white" stroke-width="16" opacity=".25"/></g></g>')
}
let selected=0, displayed=volumes[0], frame, timer
function schedule(delay=3600){
 clearTimeout(timer)
 if (!motion.matches && !document.hidden) {
  timer=setTimeout(()=>pick((selected+1)%controls.length),delay)
 }
}
function updateMeter(target){
 cancelAnimationFrame(frame)
 const start=performance.now(), from=displayed
 function draw(now){
  const t=motion.matches || from===target ? 1 : Math.min(1,Math.max(0,(now-start)/750))
  displayed=target+(from-target)*(1-t)**3
  $('#tag').textContent=$('#bytes').textContent=displayed.toFixed(1)+' GB'
  $('.readout').style.setProperty('--pct',displayed/volumes[0]*100+'%')
  if(t<1) frame=requestAnimationFrame(draw)
 }
 draw(start)
}
function pick(n){
 selected=n
 all('.slab').forEach(el=>{const i=+el.dataset.i;el.style.opacity=n && i!==n ? .17 : 1;el.style.transform='translateY('+(n?(n-i)*24:0)+'px)'})
 controls.forEach((el,i)=>el.setAttribute('aria-pressed',n===i))
 $('#type').textContent=n ? controls[n].textContent : (english ? 'All files' : '全部文件')
 updateMeter(volumes[n])
 schedule()
}
function choose(n){
 pick(n)
 schedule(8000)
}
controls.forEach((b,i)=>b.onclick=()=>choose(i))
all('.slab').forEach(s=>s.onclick=()=>choose(selected===+s.dataset.i?0:+s.dataset.i))
document.addEventListener('visibilitychange',()=>schedule())
motion.addEventListener('change',()=>schedule())
render()
if(!reduced){$('#stack').onpointermove=e=>{const r=e.currentTarget.getBoundingClientRect();e.currentTarget.style.transform='perspective(800px) rotateY('+((e.clientX-r.left)/r.width-.5)*16+'deg) rotateX('+(.5-(e.clientY-r.top)/r.height)*15+'deg)'};$('#stack').onpointerleave=e=>e.currentTarget.style.transform=''}


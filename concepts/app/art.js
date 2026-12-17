const art='<svg id="stack" viewBox="0 0 620 500" role="img" aria-label="三层文件占用模型"><defs>\n<linearGradient id="shine" x2="1" y2="1"><stop stop-color="#fff" stop-opacity=".66"/><stop offset=".38" stop-color="#fff" stop-opacity=".04"/><stop offset=".7" stop-color="#fff" stop-opacity=".18"/><stop offset="1" stop-color="#fff" stop-opacity=".58"/></linearGradient>\n<linearGradient id="side"><stop stop-color="#000" stop-opacity=".18"/><stop offset=".48" stop-color="#001920" stop-opacity=".8"/><stop offset=".5" stop-color="#fff" stop-opacity=".54"/><stop offset=".53" stop-color="#001219" stop-opacity=".38"/><stop offset="1" stop-color="#001722" stop-opacity=".2"/></linearGradient>\n<pattern id="dots" width="7" height="7" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r=".85" fill="white" opacity=".55"/></pattern>\n<clipPath id="face"><rect width="250" height="250" rx="15"/></clipPath>\n<radialGradient id="glow"><stop stop-color="#26ffd8" stop-opacity=".38"/><stop offset="1" stop-color="#00ffc8" stop-opacity="0"/></radialGradient></defs>\n<ellipse cx="310" cy="369" rx="296" ry="125" fill="url(#glow)"/>\n<g stroke="#578781" stroke-width=".8" stroke-dasharray="4 6"><path d="M40 351 310 482 580 351 310 220Z M87 153V374 M533 153V374 M310 260V482" fill="none"/></g>\n<g id="sheets" class="float"></g></svg>';
const stamps=[
'<g transform="rotate(-12 60 60)"><path fill="#fff9eb" d="M7 91V26q0-6 7-6h31l11 13h46q6 0 6 7v53Z"/><path fill="#ffb098" d="M7 94l9-47h100l-12 50H8Z"/><path d="M45 62v8m18-8v8M41 78q11 15 25 0"/></g>',
'<g transform="rotate(12 60 60)"><rect x="10" y="20" width="100" height="80" rx="8" fill="#fcf8ec"/><path d="M10 36h100M10 84h100M25 20v16m17-16v16m17-16v16m17-16v16m17-16v16M25 84v16m17-16v16m17-16v16m17-16v16m17-16v16"/><path fill="#272420" d="m50 49 21 12-21 12Z"/></g>',
'<path fill="#fffbe9" d="M60 4 72 38 106 24 88 54 117 70 81 76 87 112 60 88 33 112 39 76 3 70 32 54 14 24 48 38Z"/><circle cx="60" cy="61" r="14" fill="#ff7449"/>',
'<g transform="rotate(12 60 60)"><ellipse cx="60" cy="81" rx="46" ry="24" fill="#faf6ef"/><ellipse cx="60" cy="61" rx="46" ry="24" fill="#93cfff"/><ellipse cx="60" cy="41" rx="46" ry="24" fill="#faf6ef"/><ellipse cx="60" cy="41" rx="12" ry="6" fill="#93cfff"/></g>']

function renderArt(){
if(mode==="prism"){
const blocks=[[[6,6,145,238],[156,6,88,126],[156,137,88,107]],[[6,6,238,88],[6,99,102,145],[113,99,131,145]],[[6,6,116,116],[127,6,117,116],[6,127,238,117]]]
for(const i of [2,1,0]){
 const color=['#34eac1','#379bf5','#8173ed'][i]
 const y=34+i*98
 const face='transform="matrix(.94 .465 -.94 .465 310 '+y+')"'
 $('#sheets').insertAdjacentHTML('beforeend','<g class="slab" data-i="'+(i+1)+'" fill="'+color+'"><g transform="translate(0 17)"><rect '+face+' width="250" height="250" rx="16" stroke="'+color+'" fill-opacity=".25"/></g><path d="M82 '+(y+119)+'l228 111 228-111v17L310 '+(y+247)+' 82 '+(y+136)+'Z" fill-opacity=".68"/><path d="M82 '+(y+119)+'l228 111 228-111v17L310 '+(y+247)+' 82 '+(y+136)+'Z" fill="url(#side)"/><g '+face+' clip-path="url(#face)"><rect width="250" height="250" rx="15" stroke="white" stroke-width="2" fill-opacity=".22"/>'+blocks[i].map(([x,y,w,h],j)=>'<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="10" fill-opacity="'+[.82,.55,.32][j]+'" stroke="#efffff" stroke-opacity=".78"/><rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="10" fill="url(#'+(j===1?'dots':'shine')+')"/>').join('')+'<path class="sweep" d="M0 0v250" stroke="white" stroke-width="16" opacity=".25"/></g></g>')
}
}
if(mode==="tide"){
const canvas=$('#waves'),ctx=canvas.getContext('2d')
let w,h,mx=.5,my=.5,x0=.5,y0=.5,prev=0,view=true
function resize(){const d=Math.min(2,devicePixelRatio);w=canvas.clientWidth;h=canvas.clientHeight;canvas.width=w*d;canvas.height=h*d;ctx.setTransform(d,0,0,d,0,0);paint(0)}
function paint(t){
 ctx.clearRect(0,0,w,h);x0+=(mx-x0)*.065;y0+=(my-y0)*.065
 const tau=Math.PI*2
 for(let layer=0;layer<3;layer++){
 const grad=ctx.createLinearGradient(0,0,w,0)
 const cols=[['#5ea3ff','#7773ff','#2352ff'],['#1362ff','#3c58ed','#59cbf8'],['#74e5ff','#303ee3','#ac72f6']][layer]
 cols.forEach((v,i)=>grad.addColorStop(i/2,v))
 ctx.fillStyle=grad;ctx.strokeStyle=grad
 for(let j=0;j<36;j++){
 const v=j/36
 ctx.beginPath()
 for(let i=0;i<w+5;i+=4){
 const u=i/w,phase=t*.34+layer*2.05+v*1.85
 const y=h*(.48+v*.23+.16*Math.sin(6.7*u+phase)+.069*Math.cos(12*u+v*2+layer+t*.46)+.17*(y0-.5)*Math.exp(-22*(u-x0)**2))
 if(j%6===0)ctx.lineTo(i,y)
 else{const size=(.75+1.1*v)*(1+.3*Math.sin(9*u+phase));ctx.rect(i,y,size,size)}
 }
 ctx.globalAlpha=.24+.63*v
 if(j%6===0){ctx.lineWidth=.65;ctx.stroke()}else ctx.fill()
 }
 }
}
function tick(t){if(view&&!document.hidden&&t-prev>32){paint(t/1000);prev=t}requestAnimationFrame(tick)}
new ResizeObserver(resize).observe(canvas)
new IntersectionObserver(([entry])=>view=entry.isIntersecting).observe(canvas)
$('.hero').onpointermove=e=>{mx=e.clientX/w;my=(e.clientY-canvas.getBoundingClientRect().top)/h}
resize();if(!reduced)requestAnimationFrame(tick)

}}
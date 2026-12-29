/* Public sample only. The illustration runs without a remote renderer. */
(()=>{
'use strict';
const get=id=>document.getElementById(id);
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const fine=matchMedia('(hover:hover) and (pointer:fine) and (forced-colors:none)');
const trace=get('trace'), panel=trace.querySelector('.scene'), beam=get('laser');
const layers=['code','data','error'].map(k=>get(k+'Layer'));
const evidence={
 code:['L2–17','Reservation routine','C03'],
 data:['L6','Read and lock inventory','D01'],
 error:['L8–9','Request exceeds stock','E01']
};
let scanFrame=0;
function scan(name,entrance=false){
 cancelAnimationFrame(scanFrame);
 const target=Object.keys(evidence).indexOf(name),start=performance.now();
 layers[target].firstElementChild.append(beam.parentNode);
 function paint(now){
  const elapsed=now-start, progress=Math.min(1,elapsed/(entrance?1150:790));
  const k=reduced.matches?1:progress;
  const phase=1-Math.pow(1-k,3);
  layers.forEach((layer,i)=>{
   const shift=(i-1)*((entrance?-49:0)*(1-phase)+13*Math.sin(k*Math.PI));
   layer.setAttribute('transform','translate(0 '+shift+')');
   layer.style.opacity=i===target?1:.82;
  });
  beam.setAttribute('opacity',k===1?0:Math.sin(k*Math.PI)*.92);
  beam.setAttribute('transform','translate('+(-74+404*k)+' 0)');
  get('fact').style.clipPath=k===1?'none':'inset(0 '+(100*(1-phase))+'% 0 0)';
  if(k<1)scanFrame=requestAnimationFrame(paint);
 }
 paint(start);
}
function choose(name,entrance=false){
 trace.dataset.on=name;
 get('proof').hash=evidence[name][2];
 for(const btn of trace.querySelectorAll('[data-layer]'))btn.setAttribute('aria-pressed',String(btn.dataset.layer===name));
 get('where').textContent='PKG_BOOK.pkb　'+evidence[name][0];get('fact').textContent=evidence[name][1];
 scan(name,entrance);
}
trace.querySelectorAll('[data-layer]').forEach(b=>b.addEventListener('click',()=>choose(b.dataset.layer)));
for(const layer of layers){
 layer.addEventListener('click',()=>choose(layer.dataset.pick))
}
choose('code',true);

// One sampled pointer drives both adjacent border lights and the stack's tilt.
const surfaces=new Set(),p={x:0,y:0,active:false};
let fire=0,tiltX=0,tiltY=0;
function schedule(){if(!fire)fire=requestAnimationFrame(light)}
function light(){
 fire=0;
 const live=p.active&&fine.matches&&!reduced.matches;
 const bounds=trace.getBoundingClientRect();
 const boxes=Array.from(surfaces,el=>[el,el.getBoundingClientRect()]);
 for(const [el,box] of boxes){
  const x=p.x-box.left,y=p.y-box.top;
  const near=live&&Math.hypot(Math.max(0,-x,x-box.width),Math.max(0,-y,y-box.height))<260;
  if(near){el.style.setProperty('--x',x+'px');el.style.setProperty('--y',y+'px')}
  el.classList.toggle('lit',near)
 }
 const hovering=live&&p.x>=bounds.left-120&&p.x<bounds.right+90&&p.y>bounds.top-80&&p.y<bounds.bottom+60;
 const destX=hovering?(-p.y+bounds.top+bounds.height*.5)/bounds.height*9:0;
 const destY=hovering?(p.x-bounds.left-bounds.width*.5)/bounds.width*12:0;
 tiltX+=(destX-tiltX)*.14;tiltY+=(destY-tiltY)*.14;
 if(reduced.matches)tiltX=tiltY=0;
 panel.style.setProperty('--pitch',tiltX.toFixed(3)+'deg');panel.style.setProperty('--yaw',tiltY.toFixed(3)+'deg');
 if(Math.abs(destX-tiltX)+Math.abs(destY-tiltY)>.02)schedule()
}
const elements=document.querySelectorAll('.tile,.install');
if('IntersectionObserver' in window){
 const watcher=new IntersectionObserver(entries=>{
  for(const e of entries){
   if(e.isIntersecting)surfaces.add(e.target);
   else{surfaces.delete(e.target);e.target.classList.remove('lit')}
  }
  schedule()
 });
 elements.forEach(el=>watcher.observe(el))
}else elements.forEach(el=>surfaces.add(el));
function leave(){p.active=false;schedule()}
document.addEventListener('pointermove',e=>{if(e.pointerType!=='mouse'||!fine.matches||reduced.matches)return;
 p.x=e.clientX;p.y=e.clientY;p.active=true;schedule()
},{passive:true});
document.addEventListener('pointerleave',leave);document.addEventListener('pointercancel',leave);window.addEventListener('blur',leave);
reduced.addEventListener('change',leave);fine.addEventListener('change',leave);

// Sparse contour field. Render only on resize and while the viewport is moving.
const canvas=get('terrain'),ctx=canvas.getContext('2d');
if(!ctx)return;
let frame=0;
function draw(){
 frame=0;
 const box=canvas.getBoundingClientRect(),w=box.width,h=box.height;
 if(box.bottom<=0||box.top>innerHeight||!w||!h)return;
 const scale=Math.min(2,devicePixelRatio||1);
 if(canvas.width!==Math.ceil(w*scale)||canvas.height!==Math.ceil(h*scale)){
  canvas.width=Math.ceil(w*scale);canvas.height=Math.ceil(h*scale)
 }
 ctx.setTransform(scale,0,0,scale,0,0);ctx.clearRect(0,0,w,h);
 const motion=reduced.matches?0:Math.min(1,Math.max(0,-box.top/h));
 const ox=w*(w>880?.739:.51),oy=h*(w>880?.51:.74);
 const halo=ctx.createRadialGradient(ox,oy,0,ox,oy,Math.min(w*.55,415));
 halo.addColorStop(0,'#0ac8af30');halo.addColorStop(.55,'#144c703d');halo.addColorStop(1,'#0c224000');
 ctx.fillStyle=halo;ctx.fillRect(0,0,w,h);
 let seed=74213;const rand=()=>((seed=seed*16807%2147483647)/2147483647);
 for(let i=0;i<w*.32;i++){
  const x=w*rand(),y=h*rand(),r=rand();
  if(w>880?x<w*.43&&y<h*.78:y<h*.41)continue;
  ctx.fillStyle=r>.92?'#bcfffdbc':'#85dbe858';
  ctx.fillRect(x,y+motion*r*10,.65+r,.65+r)
 }
 ctx.lineWidth=.75;
 for(let i=0;i<42;i++){
  const z=i/42,shine=Math.max(0,1-Math.abs(z-(motion*1.6-.28))*7);
  ctx.beginPath();
  for(let x=-10;x<=w+10;x+=7){
   const a=x/w;
   const y=h*.90+z*124-72*Math.sin(a*5.5+z*.85+motion*.58)-Math.pow(a,2)*h*.38
    +Math.sin(a*13+z*2.25+motion)*32+12*Math.sin(a*16-z*.4);
   ctx.lineTo(x,y)
  }
  ctx.strokeStyle='rgba(79,207,216,'+(.064+.078*(1-z)+shine*.20)+')';
  ctx.stroke()
 }
}
function queue(){if(!frame)frame=requestAnimationFrame(draw)}
window.addEventListener('scroll',()=>{if(p.active)schedule();if(!reduced.matches)queue()},{passive:true});
window.addEventListener('resize',()=>{schedule();queue()});
if(window.ResizeObserver)new ResizeObserver(queue).observe(canvas);
reduced.addEventListener('change',queue);draw()
})();
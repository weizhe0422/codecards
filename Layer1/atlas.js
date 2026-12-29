'use strict';
const types=new Map([['CODE','程式卡'],['DATA','資料卡'],['ERROR','錯誤卡']]);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const loc=e=>e.path+' · L'+e.start_line+(e.start_line===e.end_line?'':'–'+e.end_line);
const pending=e=>e.resolution!=='STATIC';
function indexDoc(d,proof){
 function index(rows,ok){
  const m=new Map();
  for(const r of rows){
   if(typeof r.id!=='string'||!/^[A-Za-z][\w-]*$/.test(r.id)||m.has(r.id)||!ok(r))throw Error('無效的卡片、證據或關聯');
   m.set(r.id,r)
  }return m
 }
 if(!d.scope||!Array.isArray(d.cards)||!Array.isArray(d.edge)||!Array.isArray(d.evidence))throw Error('請選擇結果包的 layer1.json');
 const ev=index(d.evidence,r=>typeof r.snippet==='string'&&typeof r.path==='string'&&Number.isInteger(r.start_line)&&Number.isInteger(r.end_line)&&r.start_line>0&&r.end_line>=r.start_line);
 const cards=index(d.cards,c=>types.has(c.type)&&typeof c.name==='string'&&ev.has(c.evidence_id));
 const edges=index(d.edge,e=>cards.has(e.src)&&cards.has(e.dst)&&typeof e.kind==='string'&&ev.has(e.evidence_id));
 const src=o=>ev.get(o.evidence_id),out=new Map(),inc=new Map(),labels=new Map();
 for(const id of cards.keys()){out.set(id,[]);inc.set(id,[]);labels.set(id,[])}
 for(const e of edges.values()){out.get(e.src).push(e);inc.get(e.dst).push(e)}
 for(const l of [...d.ui_label||[],...d.binding||[]])labels.get(l.target)?.push(l.caption||l.event);
 const bad=new Set(proof?.failed||[]);
 const key=c=>[c.type,c.name,src(c).path];
 const lookup=a=>d.cards.filter(c=>key(c).every((s,i)=>s===a[i]));
 const ranks=d.cards.slice().sort((a,b)=>out.get(b.id).length+inc.get(b.id).length-out.get(a.id).length-inc.get(a.id).length);
 const root=d.cards.find(c=>c.name==='PKG_BOOK.RESERVE')?.id||ranks[0]?.id;
 return {d,cards,edges,ev,src,out,inc,labels,bad,key,lookup,root,ranks}
}
function around(g,id,dir,depth,candidates){
 const pos=new Map(id?[[id,0]]:[]);
 for(const sign of (dir==='up'?[-1]:dir==='down'?[1]:[1,-1])){
  const todo=id?[id]:[],seen=new Map(id?[[id,0]]:[]);
  for(let i=0;i<todo.length;i++){
   const u=todo[i],h=seen.get(u)+1;if(h>depth)continue;
   for(const e of (sign===1?g.out:g.inc).get(u)){
    if(!candidates&&pending(e))continue;
    const v=sign===1?e.dst:e.src;if(seen.has(v))continue;
    todo.push(v);seen.set(v,h);if(!pos.has(v)||Math.abs(pos.get(v))>h)pos.set(v,h*sign)
   }
  }
 }
 const cols=new Map([...pos].sort((a,b)=>Math.abs(a[1])-Math.abs(b[1])).slice(0,24));
 const all=g.d.edge.filter(e=>cols.has(e.src)&&cols.has(e.dst)&&(candidates||!pending(e)));
 return {cols,links:all.slice(0,80),cut:pos.size>24||all.length>80,total:pos.size}
}
function validatePath(g,r){
 const x=g.lookup(r.a),y=g.lookup(r.b);
 if(x.length!==1||y.length!==1)return {state:'fail',msg:x.length&&y.length?'端點不唯一':'快照缺少端點'};
 const a=x[0].id,b=y[0].id;
 for(let mode=0;mode<3;mode++){
  const q=[a],prev=new Map([[a,null]]);
  for(let i=0;i<q.length;i++){
   const u=q[i];
   for(const e of g.out.get(u)){
    if(mode<2&&[e,g.cards.get(u),g.cards.get(e.dst)].some(o=>g.bad.has(o.evidence_id)))continue;
    if(!mode&&pending(e))continue;
    if(r.rel!=='PATH'&&r.rel!=='DIRECT'&&r.rel!==e.kind)continue;
    if(e.dst===b){
     const links=[e];let cur=u;
     while(cur!==a){const p=prev.get(cur);links.unshift(p);cur=p.src}
     return {links,state:['pass','warn','fail'][mode],msg:['靜態可達','含候選，待核對','證據不符'][mode]}
    }
    if(r.rel==='PATH'&&!prev.has(e.dst)){q.push(e.dst);prev.set(e.dst,e)}
   }
  }
 }return {state:'fail',msg:'圖中找不到路徑'}
}
function workflow(g,v){
 const nodes=[...v.cols].sort((a,b)=>a[1]-b[1]).map(([id],col)=>{
  const c=g.cards.get(id);
  return {id,lane:c.type,label:c.name,type:c.type==='DATA'?'database':c.type==='ERROR'||c.fields?.language==='PL/SQL'?'backend':'frontend',detail:loc(g.src(c))}
 });
 const lanes=[...new Set(nodes.map(n=>n.lane))].map(id=>({id,label:types.get(id)}));
 const edges=v.links.map(e=>({id:e.id,from:e.src,to:e.dst,label:(pending(e)?'待核對 ':'')+e.kind,variant:pending(e)?'dashed':'default',detail:e.resolution+' · '+loc(g.src(e))}));
 return {schema_version:2,diagram_type:'workflow',layout:{mode:'auto'},meta:{title:'CodeCards · '+(g.d.scope.system||'Flow'),output:'flow.html'},lanes,nodes,edges}
}
if(typeof document==='undefined')module.exports={indexDoc,around,validatePath,workflow};
else {
const $=id=>document.getElementById(id),set=(id,s)=>$(id).textContent=s,put=(id,s)=>$(id).innerHTML=s;
const original=document.documentElement.cloneNode(true);
const data=JSON.parse($('payload').textContent),examples=[data,...data.examples||[]];
let g,current,focusId,selected,edgeId,dir,view,rules,zoom,width,height,route,timer;
function message(s){set('message',s);$('message').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('message').hidden=true,4500)}
const name=id=>g.cards.get(id).name,caption=id=>id+' · '+name(id);
// Keep actual SVG colors inline so downloaded diagrams also render without CSS.
const palette={
 CODE:{fill:'#153653',border:'#102944',label:'#8cf4d5',ink:'#ffffff'},
 DATA:{fill:'#dcf9ef',border:'#49aa97',label:'#006456',ink:'#003d38'},
 ERROR:{fill:'#fff0e9',border:'#e7957d',label:'#ab391c',ink:'#702916'}
};
const connectors={arrow:'#49647a',maybe:'#994807',active:'#006d68'};
const txt=(x,y,s,c,size=13)=>'<text x="'+x+'" y="'+y+'" fill="'+c+'" font-size="'+size+'">'+esc(s)+'</text>';
function draw(){
 const cols=new Map(),points=new Map(),pairs=new Map();
 for(const [id,x] of view.cols){if(!cols.has(x))cols.set(x,[]);cols.get(x).push(id)}
 width=Math.max(1,cols.size)*340-100;height=Math.max(3,...[...cols.values()].map(a=>a.length))*122+24;
 let nodes='',paths='',tags='',j=0;
 for(const [,ids] of [...cols].sort((a,b)=>a[0]-b[0])){
  const x=24+j++*340;
  ids.forEach((id,i)=>{
   const y=height/2+(i-(ids.length-1)/2)*122;
   points.set(id,{x,y});
   const c=g.cards.get(id),co=palette[c.type],on=selected===id&&!edgeId;
   const chunks=Array.from(c.name).reduce((a,ch)=>{
    if(a.at(-1).replace(/[^\x00-\x7F]/g,'aa').length+(ch.charCodeAt(0)>127?2:1)>20)a.push('');
    a[a.length-1]+=ch;return a
   },['']);
   nodes+='<g data-node="'+id+'" role="button" tabindex="0"><title>'+esc(c.name)+'</title>'+
   (on?'<rect class="selection" x="'+(x-4)+'" y="'+(y-46)+'" width="200" height="92" rx="16" fill="none" stroke="#008278" stroke-width="2.5"/>':'')+
   '<rect x="'+x+'" y="'+(y-42)+'" width="192" height="84" rx="12" fill="'+co.fill+'" stroke="'+co.border+'" stroke-width="'+(id===focusId?2:1.2)+'"/>'+
   txt(x+12,y-19,types.get(c.type)+'   '+id,co.label,12)+txt(x+12,y+6,chunks[0],co.ink)+txt(x+12,y+24,chunks.length>2?chunks[1].slice(0,16)+'…':chunks[1]||'',co.ink)+'</g>'
  })
 }
 for(const e of view.links){const key=e.src+'>'+e.dst;if(!pairs.has(key))pairs.set(key,[]);pairs.get(key).push(e)}
 for(const list of pairs.values()){
  list.forEach((e,i)=>{
   const a=points.get(e.src),b=points.get(e.dst),s=b.x>=a.x?1:-1;
   const d=(i-(list.length-1)/2)*26;
   let x=a.x+(s>0?192:0),y=a.y+d/3,u=b.x+(s>0?0:192),v=b.y+d/3,tx=(x+u)/2,ty=(y+v)/2+d;
   let path='M'+x+' '+y+' C'+tx+' '+(y+d*1.33)+' '+tx+' '+(v+d*1.33)+' '+u+' '+v;
   if(a.x===b.x){x=a.x+156;u=a.x+40;y=a.y-42;v=b.y-42;ty=Math.min(y,v)-24+d;tx=a.x+96;
    path='M'+x+' '+y+' Q'+(a.x+224)+' '+(ty-9)+' '+tx+' '+ty+' T'+u+' '+v}
   const on=e.id===edgeId,marker=on?'active':pending(e)?'maybe':'arrow',c=connectors[marker];
   const attr=' data-link="'+e.id+'" role="button" tabindex="0"';
   paths+='<g'+attr+'><path d="'+path+'" class="visible" fill="none" stroke="'+c+'" stroke-width="'+(on?3:1.7)+'" '+(pending(e)?'stroke-dasharray="6 5"':'')+' marker-end="url(#'+marker+')"/><path d="'+path+'" fill="none" stroke="transparent" stroke-width="12"/></g>';
   const label=e.kind.length>14?e.kind.slice(0,13)+'…':e.kind,w=label.length*7.2+16;
   tags+='<g'+attr+'><title>'+esc(e.kind+' · '+loc(g.src(e)))+'</title><rect x="'+(tx-w/2)+'" y="'+(ty-11)+'" width="'+w+'" height="22" rx="6" fill="'+(on?c:'#ffffff')+'" stroke="'+c+'"/>'+txt(tx-w/2+8,ty+4,label,on?'#ffffff':c,12)+'</g>'
  })
 }
 put('canvas',nodes?'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 '+width+' '+height+'" font-family="ui-monospace,monospace"><defs>'+Object.keys(connectors).map(id=>'<marker id="'+id+'" markerWidth="6" markerHeight="6" refX="6" refY="3" orient="auto"><path d="M0 0 L6 3 L0 6Z" fill="'+connectors[id]+'"/></marker>').join('')+'</defs><rect width="100%" height="100%" fill="#f6fafb" fill-opacity=".28"/>'+paths+tags+nodes+'</svg>':'<p>此快照沒有卡片，請查看解析缺口。</p>');
 size();
}
function size(){
 const canvas=$('canvas'),svg=canvas.firstElementChild;
 const z=zoom||Math.max(.72,Math.min(1.2,canvas.clientWidth/width,canvas.clientHeight/height));
 svg.setAttribute('width',width*z);svg.setAttribute('height',height*z)
}
function inspect(){
 if(!selected){set('detail','沒有卡片');set('verify','');return}
 const c=g.cards.get(selected),e=g.edges.get(edgeId),o=e||c,src=g.src(o),bad=g.bad.has(src.id);
 set('verify',bad?'內容不符':current.proof?'建卡時已核對 Git':'快照片段 · 未核對');
 $('verify').className=bad?'fail':current.proof?'pass':'warn';
 const action=(id,t)=>'<button data-center="'+id+'">'+esc(t)+'</button>';
 const nearby=[...new Set([...g.inc.get(selected),...g.out.get(selected)])].filter(l=>$('candidate').checked||!pending(l));
 put('detail',(e?'<div class="detailTag '+(pending(e)?'warn':'pass')+'">'+esc(e.kind)+(pending(e)?' · 候選':' · 靜態')+'</div><h3>'+esc(name(e.src))+' → '+esc(name(e.dst))+'</h3>'+(pending(e)?'<p class="reason">找到呼叫線索，仍須核對實際目標、連線及部署版本。</p>':'')+'<div class="row compact">'+action(e.src,'查看來源')+action(e.dst,'查看目標')+'</div>':
 '<div class="detailTag '+c.type.toLowerCase()+'">'+types.get(c.type)+' · '+c.id+'</div><h3>'+esc(c.name)+'</h3><p>'+esc(g.labels.get(selected).join(' · '))+'</p><div class="row compact">'+action(selected,'以此為中心')+'<button data-set="a">設為起點</button><button data-set="b">設為終點</button></div>')+
 '<div class="loc">'+esc(loc(src))+'</div><pre>'+src.snippet.split('\n').map((s,i)=>'<span><i>'+(src.start_line+i)+'</i>'+esc(s)+'</span>').join('')+'</pre><details><summary>版本與檔案指紋</summary><p class="mono">Git '+esc(g.d.scope.revision)+'</p><p class="mono">SHA-256 '+esc(src.sha256)+'</p></details><p>直接關聯 · '+nearby.length+'</p>'+
 nearby.map(l=>'<button class="edge" data-link="'+l.id+'" aria-pressed="'+(l===e)+'"><b class="'+(pending(l)?'warn':'code')+'">'+(l.src===selected?'→ ':'← ')+esc(l.kind)+(pending(l)?' · 候選':'')+'</b> '+esc(name(l.src===selected?l.dst:l.src))+'<small>'+esc(loc(g.src(l)))+'</small></button>').join(''));
 $('detail').parentElement.scrollTop=0
}
function refresh(){
 if(route){
  const ids=[...new Set([route[0].src,...route.map(e=>e.dst)])];
  view={cols:new Map(ids.map((id,i)=>[id,i])),links:route};
 }else view=around(g,focusId,dir,+$('depth').value,$('candidate').checked);
 document.querySelectorAll('[data-dir]').forEach(b=>b.setAttribute('aria-pressed',!route&&b.dataset.dir===dir));
 set('focus',focusId?name(focusId):'查無卡片');
 set('context',route?'必要路徑 · '+route.length+' 條關聯，點重設返回':'點選卡片或連線查看證據，從右側切換中心');
 set('shown',view.cols.size+' 張卡片 · '+view.links.length+' 條關聯');
 $('hint').hidden=!view.cut;set('hint','範圍內有 '+view.total+' 張卡片。畫面與圖面匯出最多顯示 24 張卡片、80 條關聯，請縮小範圍或切換中心。');
 zoom=null;draw();inspect();
 const box=$('canvas');box.scrollTop=0;box.scrollLeft=0;
 const node=box.querySelector('[data-node="'+focusId+'"]');
 if(node){const p=node.getBoundingClientRect(),b=box.getBoundingClientRect();box.scrollLeft+=p.left-b.left+(p.width-b.width)/2;box.scrollTop+=p.top-b.top+(p.height-b.height)/2}
}
function center(id){route=edgeId=null;focusId=selected=id;$('q').value='';$('suggest').hidden=true;refresh()}
function select(e){
 const el=e.target.closest('[data-node],[data-link],[data-center],[data-set]');if(!el)return;
 const z=el.dataset;
 if(z.center)return center(z.center);
 if(z.set){$(z.set).value=caption(selected);return message('已設定'+(z.set==='a'?'起點':'終點'))}
 edgeId=z.link;selected=z.node||g.edges.get(z.link).src;draw();inspect()
}
$('canvas').onclick=$('detail').onclick=select;
$('canvas').onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(e)}};
$('dirs').onclick=e=>{if(e.target.dataset.dir){dir=e.target.dataset.dir;center(focusId)}};
$('candidate').onchange=$('depth').onchange=()=>center(focusId);
$('fit').onclick=()=>{zoom=Math.min($('canvas').clientWidth/width,$('canvas').clientHeight/height);size()};
for(const [btn,k] of [['minus',.82],['plus',1.22]])$(btn).onclick=()=>{zoom=Math.max(.1,Math.min(3,+$('canvas').firstElementChild.getAttribute('width')/width*k));size()};
window.addEventListener('resize',size);
function reset(id){dir='both';$('depth').value='2';$('candidate').checked=true;center(g.cards.has(id)?id:g.root)}
$('reset').onclick=()=>reset();
function search(){
 const term=$('q').value.trim().toLowerCase(),hits=[];
 for(const stage of [0,1,2]){
  for(const c of g.ranks){
   if(hits.length===25)break;
   if(hits.includes(c))continue;
   const e=g.src(c);
   if(!term||(stage===0?[c.id,c.name].some(v=>v.toLowerCase()===term):stage===1?[c.name,c.type,e.path,...g.labels.get(c.id),c.fields?.error_number].join(' ').toLowerCase().includes(term):e.snippet.toLowerCase().includes(term)))hits.push(c)
  }
 }
 put('suggest',hits.map(c=>'<button data-center="'+c.id+'">'+esc(caption(c.id))+'<small>'+types.get(c.type)+' · '+esc(loc(g.src(c)))+'</small></button>').join('')||'<p>找不到卡片，請確認解析缺口。</p>');$('suggest').hidden=false
}
$('q').oninput=$('q').onfocus=search;$('suggest').onclick=select;
$('q').onkeydown=e=>{if(e.key==='Enter')$('suggest').querySelector('button')?.click();if(e.key==='Escape')$('suggest').hidden=true};
document.addEventListener('click',e=>{if(!e.target.closest('.search'))$('suggest').hidden=true});
function checks(){
 put('results',rules.map((r,i)=>{
  const v=validatePath(g,r);
  return '<div class="result"><span class="pill '+v.state+'">'+v.msg+'</span><div><b>'+esc(r.a[1])+' → '+esc(r.b[1])+'</b><p>'+esc(r.rel)+(v.links?' · '+esc(v.links.map(e=>e.kind).join(' → ')):'')+'</p></div>'+(v.links?'<button data-show="'+i+'">查看路徑</button>':'')+'<button data-remove="'+i+'">移除</button></div>'
 }).join('')||'<p>尚未設定必要路徑。可從原始碼證據指定起點與終點。</p>')
}
$('results').onclick=e=>{
 const {show,remove}=e.target.dataset;
 if(remove!==undefined){rules.splice(+remove,1);checks()}
 if(show!==undefined){
  route=validatePath(g,rules[show]).links;focusId=route[0].src;
  const t=route.find(pending)||route[0];selected=t.src;edgeId=t.id;$('candidate').checked=true;
  refresh();$('canvas').parentElement.scrollIntoView({block:'center'})
 }
};
$('check').onclick=()=>{
 const resolve=id=>{
  const value=$(id).value.trim(),c=g.cards.get(value.split(' · ')[0]);
  if(c&&(value===c.id||value===caption(c.id)))return c;
  const found=g.d.cards.filter(c=>c.name===value);
  if(found.length===1)return found[0]
 };
 const a=resolve('a'),b=resolve('b');
 if(!a||!b)return message('請選取唯一的起點和終點');
 if(rules.length>=200)return message('最多 200 條規則');
 rules.push({a:g.key(a),b:g.key(b),rel:$('rel').value});checks()
};
function init(p,id){
 const graph=indexDoc(p.doc,p.proof);
 g=graph;current=p;
 window.dispatchEvent(new CustomEvent('cc-snapshot',{detail:p.doc.scope.snapshot}));
 const d=g.d,s=d.scope;
 set('scope',[s.system,s.fab,s.environment,(s.revision||'').slice(0,10),p.engine].filter(Boolean).join('   /   '));
 put('stats',[['卡片',g.cards.size],['關聯',g.edges.size],['候選',d.edge.filter(pending).length],['證據不符',p.proof?g.bad.size:'未核對']].map(([k,v])=>'<span>'+k+'<b>'+v+'</b></span>').join(''));
 $('back').hidden=data.offline;$('retrieve').hidden=data.offline||!p.job;
 if(!$('retrieve').hidden)$('retrieve').href='/retrieval#'+p.job+'/'+p.engine;
 put('options',d.cards.map(c=>'<option value="'+esc(caption(c.id))+'">'+esc(g.src(c).path)+'</option>').join(''));
 $('rel').length=2;
 for(const k of new Set(d.edge.map(e=>e.kind)))$('rel').add(new Option(k,k));
 const gaps=d.gap||[];set('notesTitle','解析缺口 · '+gaps.length+' 筆');
 let shown=0;function more(){
  $('more')?.remove();
  $('gaps').insertAdjacentHTML('beforeend',gaps.slice(shown,shown+60).map(r=>'<p><code>'+esc(r.path)+' · L'+esc(r.start_line)+'</code>　'+esc(r.reason)+'</p>').join(''));
  shown+=60;if(shown<gaps.length){$('gaps').insertAdjacentHTML('beforeend','<button id="more">載入更多</button>');$('more').onclick=more}
 }
 put('gaps',gaps.length?'':'<p>這次沒有記錄缺口，仍可能存在未辨識的程式碼。</p>');more();
 const byName=n=>d.cards.find(c=>c.name===n);
 const a=byName('TReserveForm.btnReserveClick'),m=byName('PKG_BOOK.RESERVE'),b=byName('E042');
 rules=(p.rules||((a&&m&&b)?[{a:g.key(m),b:g.key(b),rel:'RAISES'},{a:g.key(a),b:g.key(b),rel:'PATH'}]:[])).slice();
 $('a').value=a?caption(a.id):'';$('b').value=b?caption(b.id):'';
 checks();reset(id||p.focus)
}
function save(name,obj,type='application/json'){
 const a=document.createElement('a'),url=URL.createObjectURL(new Blob([typeof obj==='string'?obj:JSON.stringify(obj,null,2)],{type}));
 a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);$('exports').close()
}
$('load').onclick=()=>$('input').click();$('readRules').onclick=()=>$('rulesFile').click();
$('input').onchange=$('rulesFile').onchange=async e=>{
 const input=e.target,file=input.files[0];if(!file)return;
 try{
  const obj=JSON.parse(await file.text());
  if(input.id==='input')init({doc:obj});
  else{
   if(obj.version!==1||!Array.isArray(obj.rules)||obj.rules.length>200||!obj.rules.every(r=>typeof r.rel==='string'&&[r.a,r.b].every(k=>Array.isArray(k)&&k.length===3&&k.every(s=>typeof s==='string'))))throw Error('檢查規則格式不符');
   rules=obj.rules;checks()
  }
 }catch(err){message('無法匯入 · '+err.message)}finally{input.value=''}
};
$('saveRules').onclick=()=>save('FlowRules.json',{version:1,rules});
$('download').onclick=()=>{if(!g.cards.size)return message('沒有可匯出的卡片');$('exports').showModal()};
$('close').onclick=()=>$('exports').close();
$('workflow').onclick=()=>save('workflow.json',workflow(g,view));
$('evidence').onclick=()=>{
 const cards=[...view.cols.keys()].map(id=>g.cards.get(id)),edge=view.links;
 const evidence=[...new Set([...cards,...edge].map(o=>g.src(o)))].map(e=>({...e,verification:!current.proof?'UNCHECKED':g.bad.has(e.id)?'MISMATCH':'MATCH'}));
 save('FlowEvidence.json',{scope:g.d.scope,engine:current.engine,cards,edge,evidence,truncated:!!view.cut})
};
$('svg').onclick=()=>{
 const svg=$('canvas').firstElementChild.cloneNode(true);
 svg.setAttribute('width',width);svg.setAttribute('height',height);svg.querySelector('rect').setAttribute('fill-opacity',1);
 save('Flow.svg',new XMLSerializer().serializeToString(svg),'image/svg+xml')
};
$('html').onclick=async()=>{
 try{
  const copy=original.cloneNode(true);
  const p={doc:g.d,proof:current.proof,engine:current.engine,offline:true,focus:focusId,rules};
  copy.querySelector('#payload').textContent=JSON.stringify(p).replace(/</g,'\\u003c');
  if(!data.offline){
   async function inline(selector,tag,url){
    const res=await fetch(url);if(!res.ok)throw Error();
    const node=document.createElement(tag);node.textContent=await res.text();copy.querySelector(selector).replaceWith(node)
   }
   await inline('link[rel="stylesheet"]','style','/atlas.css');
   await inline('script[src]','script','/atlas.js');
   const meta=document.createElement('meta');meta.httpEquiv='Content-Security-Policy';
   meta.content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'";
   copy.querySelector('meta[charset]').after(meta)
  }
  if($('sourceIndex')&&JSON.parse($('sourceIndex').textContent).snapshot===g.d.scope.snapshot){
   const idx=$('sourceIndex').cloneNode(true),src=document.createElement('script');
   src.id='sourceScript';
   src.textContent=data.offline?$('sourceScript').textContent:await (await fetch('/source.js')).text();
   if(!data.offline)await inline('link[href="/source.css"]','style','/source.css');
   copy.querySelector('body').append(idx,src)
  }else copy.querySelector('link[href="/source.css"]')?.remove();
  save('FlowMap.html','<!doctype html>'+copy.outerHTML,'text/html')
 }catch(_){$('exports').close();message('無法取得離線資源，請確認 Studio 仍在執行')}
};
if(examples.length>1){$('samples').hidden=false;for(const p of examples){
 const b=document.createElement('button');b.textContent=p.title||p.doc.scope.system;b.onclick=()=>init(p);$('samples').append(b)
}}
init(data,location.hash.slice(1));
}

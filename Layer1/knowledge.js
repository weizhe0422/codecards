// A snapshot-only explorer. All labels originating from repositories are text nodes.
window.ccKnowledge=function(root,graph,input,open){
 'use strict';
 const byID=new Map(graph.nodes.map(x=>[x.id,x])),links=new Map(),s=graph.summary;
 const make=(tag,parent,text,cls)=>{
  const e=document.createElement(tag);
  if(cls)e.className=cls;
  if(text!=null)e.textContent=text;
  parent.appendChild(e);
  return e;
 };
 for(const r of graph.edges){
  for(const id of [r.src,r.dst]){
   if(!links.has(id))links.set(id,[]);
   links.get(id).push(r);
  }
 }
 const shell=make('details',root,null,'k6');
 shell.open=open;
 const headline=make('summary',shell),bar=make('div',shell,null,'k6bar');
 const search=make('input',bar),filter=make('select',bar),audit=make('button',bar),locale=make('button',bar);
 const hint=make('small',shell,null,'k6hint'),main=make('div',shell,null,'k6grid');
 const list=make('div',main,null,'k6list'),detail=make('div',main,null,'k6detail');
 let en=document.documentElement.lang.startsWith('en'),page=0,mode=false,chosen=null;
 const t=(zh,english)=>en?english:zh;
 const loc=r=>(r.file||graph.scope.system)+(r.line?' · L'+r.line:'');
 const button=(parent,text,action,cls)=>{
  const e=make('button',parent,text,cls);
  e.type='button';e.onclick=action;return e;
 };
 const show=(row,offset=0)=>{
  chosen=row;detail.replaceChildren();
  for(const el of list.querySelectorAll('[data-key]'))el.classList.toggle('chosen',!!row&&row.id===el.dataset.key);
  if(!row)return;
  make('small',detail,[row.kind||row.group,row.status].filter(Boolean).join('  /  '));
  make('h3',detail,row.name||row.reason);
  make('div',detail,loc(row),'k6loc');
  if(row.limited)make('p',detail,t('\u5df2\u9054\u8ffd\u8e64\u4e0a\u9650\uff0c\u4ecd\u6709\u8def\u5f91\u5f85\u78ba\u8a8d','Trace limit reached. Some paths remain unverified.'));
  const parts=[...(row.conditions||[]),row.sql,...(row.reasons||[]),...(row.dictionaryPaths||[]).map(x=>x.join(' → ')),...(row.resolutionNotes||[])];
  if(row.fields)for(const [k,v] of Object.entries(row.fields))if(v!=null&&v!=='')parts.push(k+'   '+v);
  if(row.trace)for(const a of row.trace)parts.push(a.method+'   '+loc(a));
  if(parts.some(Boolean))make('pre',detail,parts.filter(Boolean).join('\n'));
  if(!row.id)return;
  const nearby=links.get(row.id)||[];
  make('strong',detail,t('\u53ef\u8ffd\u6eaf\u95dc\u806f','Evidence links')+'  ·  '+nearby.length);
  for(const e of nearby.slice(offset,offset+30)){
   const out=e.src===row.id,other=byID.get(out?e.dst:e.src);
   if(!other)continue;
   const b=button(detail,(out?'→ ':'← ')+e.kind+'   '+other.name,()=>show(other),'k6edge');
   make('small',b,[loc(e),e.status,e.detail].filter(Boolean).join('  ·  '));
  }
  if(offset)button(detail,'← 30',()=>show(row,offset-30));
  if(nearby.length>offset+30)button(detail,'30 →',()=>show(row,offset+30));
  detail.scrollTop=0;
 };
 function draw(){
  const q=search.value.trim().toLowerCase(),kind=filter.value;
  const rows=(mode?graph.issues:graph.nodes).filter(n=>(mode||!kind||n.kind===kind)&&
   (!q||[n.name,n.file,n.sql,n.reason,n.conditions,n.dictionaryPaths,n.kind].join(' ').toLowerCase().includes(q)));
  list.replaceChildren();
  const nav=make('div',list,null,'k6nav');
  if(page)button(nav,'←',()=>{page--;draw()});
  make('small',nav,(rows.length?page*20+1:0)+'–'+Math.min(rows.length,(page+1)*20)+' / '+rows.length);
  if(rows.length>(page+1)*20)button(nav,'→',()=>{page++;draw()});
  for(const r of rows.slice(page*20,page*20+20)){
   const b=button(list,r.name||r.reason,()=>show(r),'k6row');
   if(r.id)b.dataset.key=r.id;
   make('small',b,(r.kind||r.group)+' · '+loc(r));
  }
  list.scrollTop=0;
  if(!rows.length)make('p',list,t('\u6c92\u6709\u7b26\u5408\u7684\u9805\u76ee','No results'));
  show(rows[page*20]);
 }
 function labels(){
  headline.textContent=t('\u77e5\u8b58\u5361\u8207\u5efa\u5361\u7a3d\u6838','Knowledge and audit')+'   /   '+graph.nodes.length+t(' \u5f35\u5361',' cards')+'   ·   '+s.statements+' SQL   ·   '+s.problems+t(' \u9805\u5f85\u6838\u5c0d',' to review');
  search.placeholder=t('\u641c\u5c0b\u8868\u540d、\u6b04\u4f4d、\u689d\u4ef6\u6216\u6a94\u6848','Table, column, condition or file');
  search.setAttribute('aria-label',search.placeholder);
  filter.setAttribute('aria-label',t('\u5361\u7247\u985e\u578b','Card type'));
  filter.disabled=mode;
  audit.textContent=mode?t('\u56de\u5361\u7247','Cards'):t('\u770b\u7f3a\u53e3','Audit');
  locale.textContent=en?'\u7e41\u4e2d':'English';
  const previous=filter.value;
  filter.replaceChildren();
  make('option',filter,t('\u6240\u6709\u5361\u7247','All cards')).value='';
  for(const [name,count] of Object.entries(s.types).sort())make('option',filter,name+' · '+count).value=name;
  filter.value=previous;
  hint.textContent=t('\u7368\u7acb\u6383\u63cf\u7684 SQL \u8a0a\u865f\u884c','Independent SQL line scan')+'   '+s.matched+' / '+s.signals+t(' \u884c\u6709\u5c0d\u61c9\u8b49\u64da\u3002\u672a\u767b\u9304\u6216\u5f85\u78ba\u8a8d\u7684\u547c\u53eb\u6709 ',' matched. Unregistered or unconfirmed calls ')+s.unregistered+t(' \u7b46\u3002\u5019\u9078\u95dc\u806f\u9700\u4eba\u5de5\u78ba\u8a8d\u3002',' · Candidate links need review.');
  draw();
 }
 for(const b of [audit,locale])b.type='button';
 search.type='search';search.oninput=filter.onchange=()=>{page=0;draw()};
 audit.onclick=()=>{mode=!mode;page=0;labels()};
 locale.onclick=()=>{en=!en;labels()};
 if(input)input.addEventListener('input',()=>{if(!shell.open)search.value=input.value});
 shell.ontoggle=()=>{if(shell.open){page=0;draw()}};
 labels();
};

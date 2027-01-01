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
 const metrics=s.sqlQuality;
 let status='',purpose='',grouped=false,site='';
 const locationID=n=>JSON.stringify([n.file,n.line]);
 const purposes={
  dml:['\u67e5\u8a62\u8207\u8b80\u5beb','Data access'],ddl:['\u7269\u4ef6\u7570\u52d5','DDL'],privilege:['\u6b0a\u9650\u7570\u52d5','Privileges'],
  dual:['\u5167\u5efa\u4f86\u6e90 DUAL','Built-in DUAL'],table_function:['\u8868\u51fd\u5f0f\u6216\u96c6\u5408','Table functions / collections'],
  substitution:['\u64c1\u6709\u8005\u8b8a\u6578','Schema variables'],command:['\u5176\u4ed6\u6307\u4ee4','Commands'],block:['\u7a0b\u5f0f\u5340\u584a\u8207\u547c\u53eb','Blocks and calls'],
  dynamic:['\u52d5\u614b\u7247\u6bb5','Dynamic fragments'],other:['\u5176\u4ed6','Other'],editor:['\u7de8\u8f2f\u5668','Editor'],regex:['\u6b63\u898f\u8868\u793a\u5f0f','Regex'],export:['\u6587\u5b57\u8f38\u51fa','Text output']
 };
 const titleOf=key=>purposes[key]?t(...purposes[key]):key;
 function clearQuality(){status=purpose=site='';grouped=false}
 function showQuality(){
  if(!metrics)return;
  const dash=make('div',hint,null,'sql62');
  const heading=make('div',dash,null,'sql62top');
  make('b',heading,t('SQL \u89e3\u6790\u54c1\u8cea','SQL quality'));
  const reset=()=>{mode=false;filter.value='';search.value='';page=0;site=''};
  button(heading,t('\u6e05\u9664\u7be9\u9078','Clear filters'),()=>{reset();clearQuality();labels()});
  const counts=make('div',dash,null,'sql62counts');
  const pill=(parent,label,num,hit,fn)=>{
   const b=button(parent,label,fn,hit?'selected':'');
   b.setAttribute('aria-pressed',String(hit));
   if(num!=null)make('b',b,num.toLocaleString());
   return b;
  };
  for(const [k,label,num] of [
    ['all','QUERY',metrics.queries],['parsed',t('\u5df2\u89e3\u6790','Parsed'),metrics.status.parsed||0],
    ['candidate',t('\u5019\u9078','Candidate'),metrics.status.candidate||0],
    ['unresolved',t('\u672a\u89e3\u6790','Unresolved'),metrics.unresolved],
    ['locations',t('\u672a\u89e3\u6790\u4f4d\u7f6e','Unresolved sites'),metrics.unresolvedLocations],
    ['text',t('\u50c5\u6587\u5b57\u8b49\u64da','Text only'),metrics.textOnly]]){
   const hit=k==='locations'?grouped:!grouped&&status===k;
   pill(counts,label,num,hit,()=>{reset();purpose='';grouped=k==='locations';status=grouped?'unresolved':k;labels()}).dataset.status=k;
  }
  const types=make('div',dash,null,'sql62types');
  const totals={};
  for(const n of graph.nodes){
   if(!n.purpose||status==='all'&&n.kind!=='QUERY'||status&&status!=='all'&&n.status!==status)continue;
   totals[n.purpose]=(totals[n.purpose]||0)+1;
  }
  for(const [k,count] of Object.entries(totals).sort((a,b)=>b[1]-a[1]))
   pill(types,titleOf(k),count,k===purpose,()=>{reset();purpose=purpose===k?'':k;labels()}).dataset.purpose=k;
  make('div',dash,t('\u4e0a\u65b9\u70ba\u5168\u6848\u7b46\u6578。\u9ede\u9078\u672a\u89e3\u6790\u4f4d\u7f6e，\u4f9d\u6a94\u6848\u8207\u884c\u865f\u5408\u4f75，\u518d\u5c55\u958b\u5404\u689d\u8def\u5f91。\u7528\u9014\u5206\u985e\u4e0d\u4ee3\u8868\u57f7\u884c\u7d50\u679c。','Totals cover the snapshot. Select unresolved sites, then open a file and line to inspect its paths. Categories do not prove execution.'));
  if(site)button(dash,'← '+t('\u56de\u5230\u4f4d\u7f6e\u6e05\u55ae','Back to sites'),()=>{site='';grouped=true;page=0;labels()});
 }
 const show=(row,offset=0)=>{
  chosen=row;detail.replaceChildren();
  for(const el of list.querySelectorAll('[data-key]'))el.classList.toggle('chosen',!!row&&row.id===el.dataset.key);
  if(!row)return;
  make('small',detail,[row.kind||row.group,row.status].filter(Boolean).join('  /  '));
  make('h3',detail,row.name||row.reason);
  make('div',detail,loc(row),'k6loc');
  if(row.purpose)make('div',detail,titleOf(row.purpose),'k6loc');
  if(row.kind==='SQL_TEXT')make('p',detail,t('\u50c5\u6709\u6587\u5b57\u8655\u7406\u8b49\u64da，\u6b64\u8655\u672a\u5efa\u7acb\u8cc7\u6599\u8868\u8b80\u5beb\u95dc\u806f。','Text evidence only. No data link was inferred here.'));
  if(row.purpose==='substitution')make('p',detail,t('\u64c1\u6709\u8005\u9808\u4f9d\u90e8\u7f72\u8a2d\u5b9a\u78ba\u8a8d。','Verify the schema against the deployment settings.'));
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
  let rows=(mode?graph.issues:graph.nodes).filter(n=>
   (!status||(status==='text'?n.kind==='SQL_TEXT':n.kind==='QUERY'&&(status==='all'||n.status===status)))&&
   (!purpose||purpose===n.purpose)&&(!site||locationID(n)===site)&&(mode||!kind||n.kind===kind)&&
   (!q||[n.name,n.file,n.file+':'+n.line,n.sql,n.reason,n.reasons,n.conditions,n.dictionaryPaths,n.kind].join(' ').toLowerCase().includes(q)));
  if(grouped){
   const sites=new Map();
   for(const r of rows){
    const key=locationID(r);
    if(!sites.has(key))sites.set(key,{...r,paths:0});
    sites.get(key).paths++;
   }
   rows=Array.from(sites.values()).sort((a,b)=>b.paths-a.paths);
  }
  list.replaceChildren();
  const nav=make('div',list,null,'k6nav');
  if(page)button(nav,'←',()=>{page--;draw()});
  make('small',nav,(rows.length?page*20+1:0)+'–'+Math.min(rows.length,(page+1)*20)+' / '+rows.length);
  if(rows.length>(page+1)*20)button(nav,'→',()=>{page++;draw()});
  for(const r of rows.slice(page*20,page*20+20)){
   const b=button(list,grouped?r.paths+t(' \u689d\u8def\u5f91 · ',' paths · ')+loc(r):r.name||r.reason,()=>{
    if(!grouped)return show(r);
    site=locationID(r);grouped=false;page=0;labels();
   },'k6row');
   if(r.id)b.dataset.key=r.id;
   make('small',b,grouped?r.name:(r.kind||r.group)+' · '+loc(r)+(r.purpose?' · '+titleOf(r.purpose):''));
   if(!grouped&&r.sql&&r.purpose)make('small',b,r.sql.slice(0,92),'sql62preview');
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
  showQuality();draw();
 }
 for(const b of [audit,locale])b.type='button';
 search.type='search';search.oninput=()=>{page=0;draw()};filter.onchange=()=>{clearQuality();page=0;labels()};
 audit.onclick=()=>{clearQuality();mode=!mode;page=0;labels()};
 locale.onclick=()=>{en=!en;labels()};
 if(input)input.addEventListener('input',()=>{if(!shell.open)search.value=input.value});
 shell.ontoggle=()=>{if(shell.open){page=0;draw()}};
 labels();
};

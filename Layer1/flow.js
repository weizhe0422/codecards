'use strict';
function mountFlows(root,doc,integrated=false){
 const h=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const all=doc.flows||[], lookup=Object.fromEntries(doc.evidence.map(e=>[e.id,e]));
 const edge=Object.fromEntries(doc.edge.map(e=>[e.id,e])), cards=Object.fromEntries(doc.cards.map(c=>[c.id,c]));
 const state={LINKED:'已連結',PENDING:'待覆核',UNRESOLVED:'待查',EXCLUDED:'已排除'};
 const kind={branch:'路徑條件',return:'函式回傳',call:'呼叫',receive:'接收回傳值',sink:'傳入元件',assign:'指派',literal:'字串來源',input:'外部輸入',argument:'參數傳遞',value:'純量值',append:'附加片段',clear:'清空清單',stop:'追蹤中止'};
 const pill=f=>'<span class="f-tag f-'+f.state+'">'+h(state[f.state])+'</span>';
 const pick=(id,text)=>integrated&&id?'<button class="f-link" data-follow="'+h(id)+'">'+h(text)+' ↗</button>':'<b>'+h(text)+'</b>';
 const labels=f=>[...new Set(f.steps.map(s=>s.path))];
 const key=f=>[f.id,f.call,f.reason,f.service,f.sql,f.operation,...f.steps.flatMap(s=>[s.symbol,s.path])].join(' ').toLowerCase();
 const related={},captions={};
 const conditions=f=>f.conditions||[];
 const guardNames=[...new Set(all.flatMap(conditions))];
 const guardText=f=>conditions(f).join(' AND ');
 const warnings=(doc.gap||[]).filter(g=>g.reason.includes('未完整分析')||g.reason.includes('超過 128')||g.reason.includes('未解析分支'));
 const notice=warnings.length?'<details class="f-warn"><summary>部分路徑未完整解析 · '+warnings.length+' 筆</summary>'+warnings.slice(0,20).map(g=>'<small>'+h(g.path)+' L'+g.start_line+'　'+h(g.reason)+'</small>').join('')+'</details>':'';
 const picker=guardNames.length?'<div class="f-guards"><label>路徑條件 <select aria-label="依完整條件篩選"><option value="">所有條件</option>'+guardNames.map((g,i)=>'<option value="'+i+'">'+h(g)+'</option>').join('')+'</select></label><small>比對單一完整條件，保留路徑中的其他限制。</small></div>':'';
 for(const f of all){
   captions[f.id]=guardText(f)?' · '+guardText(f):'';
   const ids=new Set([...f.steps.map(x=>x.card_id),...f.edge_ids.map(id=>edge[id]?.dst)]);
   for(const i of ids)if(i)(related[i]??=[]).push(f.id)
 }
 root.onclick=null;root.hidden=false;root.className='flow-panel';
 if(!all.length){root.innerHTML=notice+'<p class="f-note">'+(doc.flows?'本版未找到可追蹤的 Delphi SQL 呼叫。可檢查元件規則或解析缺口。':'這是較早的分析結果，重新掃描後可查看 SQL 來源。')+'</p>';return {related}}
 let selected=all[0].id,guard='',filter='ALL',needle='',full=false,limit=60;
 root.innerHTML=notice+'<div class="f-head"><div><h2>SQL 來源追蹤</h2><small>依呼叫情境區分，點選每個步驟可核對原始碼。</small></div><input type="search" aria-label="搜尋 SQL 來源" placeholder="搜尋表名、方法、檔案或 SQL"></div>'+picker+'<div class="f-tabs"></div><div class="f-grid"><div class="f-side"></div><div class="f-detail"></div></div>';
 const el=x=>root.querySelector(x),menu=el('.f-side'),out=el('.f-detail'),input=el('input');
 const select=guardNames.length?el('select'):null;
 if(select)select.onchange=()=>{guard=select.value===''?'':guardNames[Number(select.value)];filter='ALL';full=false;limit=60;menu.scrollTop=0;render()};
 function render(){
   const scoped=all.filter(f=>(!guard||conditions(f).includes(guard))&&(!needle||key(f).includes(needle)));
   const found=scoped.filter(f=>filter==='ALL'||f.state===filter);
   if(!found.some(f=>f.id===selected))selected=found[0]?.id;
   el('.f-tabs').innerHTML=Object.entries({ALL:'全部',...state}).map(([k,v])=>'<button class="'+(filter===k?'f-on':'')+'" data-fstate="'+k+'">'+v+' '+(k==='ALL'?scoped.length:scoped.filter(f=>f.state===k).length)+'</button>').join('');
   menu.innerHTML=found.slice(0,limit).map(f=>'<button class="f-row '+(f.id===selected?'f-active':'')+'" data-flow="'+h(f.id)+'">'+pill(f)+' <small>'+h(f.id)+'</small><b>'+h(f.operation||'SQL')+' · '+h([...new Set(f.effects.map(e=>e[1]))].join('、')||f.call)+'</b><small>'+h(f.steps.find(s=>s.kind!=='branch')?.symbol||f.src)+'</small>'+(guardText(f)?'<span class="f-predicate">'+h(guardText(f))+'</span>':'')+'<small>'+labels(f).length+' 個檔案 · '+f.steps.length+' 筆證據</small></button>').join('')+(found.length>limit?'<button data-more="1" class="f-link">顯示更多</button>':'');
   const f=found.find(x=>x.id===selected);
   if(!f){out.innerHTML='<p class="f-note">未找到符合的呼叫。</p>';return}
   const tag=f.state==='LINKED'?(f.template?'查詢值以占位符顯示，實際值未知。':'從程式字串還原。')+' 資料關聯是靜態候選，執行與提交狀態未知。':f.reason||'請在共用元件探索中確認 SQL 的傳送方式。';
   const refs=f.edge_ids.map(id=>{const t=edge[id];return '<span>'+h(t.kind)+' '+pick(t.dst,cards[t.dst].name)+'</span>'}).join('　');
   const shots=f.steps.map((s,i)=>({...s,i})).filter(s=>full||s.i===0||['branch','return','assign','argument','sink','stop','input','append'].includes(s.kind));
   out.innerHTML='<div class="f-top">'+pill(f)+'<b>'+h(f.call)+'</b> · 第 '+h(f.arg)+' 個參數</div>'+
    '<small>'+h([f.service,f.rule_id].filter(Boolean).join(' / ')||'尚未指定中介服務')+'</small>'+
    (guardText(f)?'<div class="f-require"><small>此路徑需同時符合</small>'+f.steps.filter(s=>s.kind==='branch').map(s=>'<div><b>'+h(s.detail)+'</b><small>'+h(s.branch_type.toUpperCase())+' · '+h(s.path)+' L'+s.line+(s.basis==='literal'?' · 常值已知':' · 靜態推估')+'</small></div>').join('')+'</div>':'')+
    (f.sql?'<pre>'+h(f.sql)+'</pre>':'')+'<div class="f-info">'+h(tag)+'</div>'+(refs?'<div class="f-refs">'+refs+'</div>':'')+
    '<div class="f-head"><b>來源與傳遞證據</b><button class="f-link" data-expand="1">'+(full?'只看關鍵步驟':'全部 '+f.steps.length+' 步')+'</button></div>'+
    '<div class="f-trace">'+shots.map((s,j)=>{
      const e=lookup[s.evidence_id];
      return '<div class="f-step"><i>'+(s.i+1)+'</i><details '+(j===0?'open':'')+'><summary><strong>'+h(kind[s.kind]||s.kind)+'</strong>　'+h(s.symbol)+'<small>'+h(s.path)+' · L'+s.line+'　'+h(s.detail)+'</small></summary><pre>'+h(e?.snippet||'無片段')+'</pre>'+ (integrated?pick(s.card_id,'查看方法 '+s.symbol):'')+'</details></div>'
    }).join('')+'</div>';
   out.scrollTop=0;
 }
 function go(id){
   selected=id;guard='';if(select)select.value='';filter='ALL';input.value=needle='';full=false;limit=Math.max(60,all.findIndex(x=>x.id===id)+1);render();
   root.scrollIntoView({block:'start'});menu.querySelector('.f-active')?.scrollIntoView({block:'nearest'})
 }
 root.onclick=e=>{
  const btn=e.target.closest('button');if(!btn)return;
  const d=btn.dataset;
  if(d.fstate){filter=d.fstate;full=false;limit=60;menu.scrollTop=0}
  else if(d.flow){selected=d.flow;full=false}
  else if(d.more)limit+=60;
  else if(d.expand)full=!full;
  else return;
  render();if(d.flow&&window.innerWidth<730)out.scrollIntoView({block:'start'})
 };
 input.oninput=()=>{needle=input.value.trim().toLowerCase();limit=60;menu.scrollTop=0;render()};
 render();
 return {related,go,captions}
}

'use strict';
let impactPrefill=null,impactUI=null;
function openImpact(){
 if(!impactUI)impactUI=mountImpact(document.getElementById('impact'));
 impactUI.load(!!impactPrefill?false:impactUI.lab(),impactPrefill);
 impactPrefill=null
}
async function jumpImpact(job,card,flow){
 current=job;document.getElementById('gitTab').click();
 await refresh();
 if(loaded!==job||current!==job)return;
 if(flow&&flowUI?.go){flowUI.go(flow);return}
 if(card){selected=card;tab='ALL';$('query').value='';limit=Math.max(80,cards.findIndex(c=>c.id===card)+1);showCards();$('detail').scrollIntoView({block:'center'})}
}
function impactCSV(rows,meta,name,kind,partial){
 const safe=v=>{let s=String(v??'');if(/^[\s\uFEFF]*[=+@-]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};
 const raw=[['查詢類型','目標','系統','站點','環境','資料庫別名','分支','Commit','快照','操作','入口','條件','跨 Repo','服務','參數總數','規則','追蹤','狀態','路徑','依據','查詢限制']];
 for(const r of rows){
   const s=meta[r.origin];
   raw.push([kind,name,s.system,s.fab,s.environment,s.db,s.branch,s.commit,s.snapshot,r.op,r.entry,(r.conditions||[]).join(' AND '),r.cross?'是':'否',r.service,r.arity,r.rule,r.flow,r.state||'STATIC',
    r.route.map(x=>meta[x.job].system+' / '+x.name+' ('+x.path+' L'+x.line+' @ '+meta[x.job].commit+')').join(' → '),r.note,partial?'結果有缺口，請核對':'靜態候選'])
 }
 return '\uFEFF'+raw.map(line=>line.map(safe).join(',')).join('\r\n')
}
function mountImpact(root,offline=null){
 const h=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const types={table:'資料表',procedure:'Stored Procedure',component:'公用元件'};
 const ops={READS:'讀取',UPDATES:'更新',INSERTS:'新增',DELETES:'刪除',CALL:'呼叫',DEFINITION:'定義'};
 const statuses={PENDING:'待覆核',UNRESOLVED:'待查',LINKED:'候選關聯'};
 const uniq=a=>[...new Set(a)];
 const writes=['UPDATES','INSERTS','DELETES'];
 const badge=k=>'<span class="ia-tag ia-'+(writes.includes(k)?'write':k)+'">'+h(ops[k]||k)+'</span>';
 let lab=!!offline,kind='table',catalog,meta,answer,rows=[],focus=0,seq=0,shown=60,last='',choices=[],partial=false;
 const $=name=>root.querySelector('.ia-'+name);
 root.innerHTML='<div class="row heading"><div><h1>影響分析</h1><p>從變更目標反查使用系統、站點與程式入口。</p></div>'+
 (offline?'<span class="ia-demo push">模擬資料 · 2 個站點</span>':'<div class="ia-mode push"><button data-ia="real">我的系統</button><button data-ia="demo">跨站點範例</button></div><button class="secondary" data-ia="reload">更新清單</button>')+
 '</div><div class="ia-status" role="status"></div><div class="ia-body" hidden><section class="ia-head"><div class="ia-kind"></div>'+
 '<div class="ia-search"><input type="search" class="ia-input" aria-label="搜尋物件" placeholder="輸入部分名稱篩選清單"><select aria-label="完整物件名稱" class="ia-target"></select><button class="primary ia-run" data-ia="run">查詢影響</button></div><div class="ia-coverage"></div></section>'+
 '<div class="ia-result" hidden><div class="ia-summary"></div><section class="ia-find"><div class="row"><h2 class="ia-name"></h2><button data-ia="reset" class="link push">重設篩選</button><button class="secondary ia-export" data-ia="csv">匯出 CSV</button></div><div class="ia-filters"></div><div class="ia-note"></div><div class="ia-matrix"></div></section>'+
 '<section class="ia-evidence"><div class="row"><h2>影響路徑</h2><small class="ia-count"></small></div><div class="ia-grid"><div class="ia-list"></div><div class="ia-detail"></div></div></section></div></div>';
 const msg=t=>{$('status').textContent=t;$('status').hidden=!t};
 function targets(want){
   const q=$('input').value.trim().toUpperCase();
   choices=catalog.targets.filter(t=>t.kind===kind&&t.name.toUpperCase().includes(q));
   const exact=choices.find(t=>t.name.toUpperCase()===(want||q).toUpperCase());
   $('target').innerHTML=choices.map(t=>'<option value="'+h(t.name)+'">'+h(t.name)+'</option>').join('')||'<option value="">查無符合的名稱</option>';
   $('target').value=exact?.name||choices[0]?.name||'';
   $('run').disabled=!choices.length;
   $('result').hidden=true;seq++;
 }
 function pick(k,want=''){
   kind=k;$('input').value='';
   $('kind').innerHTML=Object.entries(types).map(([v,t])=>'<button data-ia="kind" data-key="'+v+'" class="'+(kind===v?'ia-on':'')+'">'+t+' <small>'+catalog.targets.filter(x=>x.kind===v).length+'</small></button>').join('');
   targets(want);
   if(want&&$('target').value.toUpperCase()!==want.toUpperCase()){
     $('input').value=want;targets();msg('目前的最新快照未列出該完整名稱，請核對掃描範圍。');return
   }
   if(choices.length)run();else msg('此類別尚無可查詢的物件。')
 }
 async function load(isLab=false,pre=null){
   const keep=!pre&&lab===isLab&&catalog&&answer&&!$('result').hidden;
   const gen=++seq;lab=isLab;
   $('body').hidden=true;msg('正在讀取分析快照…');
   if(!offline)root.querySelectorAll('.ia-mode button').forEach(b=>b.classList.toggle('ia-on',(b.dataset.ia==='demo')===lab));
   try{
    const data=offline?offline.catalog:await api('impact-index',{lab});
    if(gen!==seq)return;
    if(keep&&catalog.version===data.version){msg('');$('body').hidden=false;return}
    catalog=data;meta=Object.fromEntries(data.scopes.map(x=>[x.job,x]));
    if(!data.scopes.length){msg('尚無可用快照。請到 Git 分析掃描專案，或選「跨站點範例」。 '+data.notes.join(' '));return}
    const gaps=data.scopes.reduce((n,s)=>n+s.gaps,0);
    $('coverage').innerHTML='<details><summary>'+(lab?'模擬資料':'每個範圍取最新成功結果')+' · '+data.scopes.length+' 份快照 · '+gaps+' 筆解析缺口 · 查看涵蓋範圍</summary>'+
      data.scopes.map(s=>'<small>'+h([s.system,s.fab,s.environment,s.db||'未指定別名',s.branch,s.commit.slice(0,12)].join(' / '))+' · '+s.gaps+' 筆缺口</small>').join('')+'</details>'+
      (data.notes.length?'<div class="ia-alert">'+data.notes.slice(0,10).map(h).join('<br>')+'</div>':'');
    msg('');$('body').hidden=false;
    const next=pre?.kind||(data.targets.some(t=>t.kind===kind)?kind:['table','procedure','component'].find(k=>data.targets.some(t=>t.kind===k))||'table');
    pick(next,pre?.name||'')
   }catch(e){if(gen===seq)msg(e.message)}
 }
 async function run(){
   const name=$('target').value;if(!name)return;
   const gen=++seq;msg('正在反查…');$('result').hidden=true;
   try{
    const data=offline?offline.answers.find(a=>a.kind===kind&&a.name===name):await api('impact',{kind,name,lab,version:catalog.version});
    if(gen!==seq)return;
    answer=data;last=data.name;msg('');$('result').hidden=false;
    $('name').textContent=last;
    partial=data.truncated||data.cycles||catalog.notes.length>0||catalog.scopes.some(s=>s.gaps>0);
    const info=['依完整名稱列出候選。站點取自掃描標記，請核對現場部署與實際路由。點選表格中的數字可縮小範圍。'];
    if(data.truncated)info.unshift('已達路徑上限，結果不完整。');
    if(data.cycles)info.unshift('偵測到循環呼叫，已停止重複展開。');
    if(uniq(data.rows.map(r=>meta[r.origin].db)).length>1)info.push('包含不同資料庫別名，請使用別名篩選。');
    $('note').textContent=info.join(' ');$('note').classList.toggle('ia-alert',!!(data.truncated||data.cycles));
    filters();apply()
   }catch(e){if(gen===seq)msg(e.message)}
 }
 const fields={system:'系統',fab:'站點',environment:'環境',db:'資料庫別名',branch:'分支',op:'操作',service:'中介服務',guard:'路徑條件'};
 const value=(r,k)=>k==='op'?r.op:k==='service'?(r.service||'未指定'):(meta[r.origin][k]||'未指定');
 function filters(){
   $('filters').innerHTML=Object.entries(fields).map(([k,label])=>{
     const vals=uniq(k==='guard'?answer.rows.flatMap(r=>r.conditions||[]):answer.rows.map(r=>value(r,k))).sort();
     if(!vals.length)return '';
     if(k==='service'&&vals.length===1&&vals[0]==='未指定')return '';
     return '<label>'+label+'<select class="ia-filter" data-key="'+k+'"><option value="">全部</option>'+vals.map(v=>'<option value="'+h(v)+'">'+h(k==='op'?ops[v]:v)+'</option>').join('')+'</select></label>'
   }).join('')
 }
 const allFilters=()=>Array.from(root.querySelectorAll('.ia-filter'));
 function apply(){
   const ff=allFilters();
   rows=answer.rows.filter(r=>ff.every(f=>!f.value||(f.dataset.key==='guard'?(r.conditions||[]).includes(f.value):value(r,f.dataset.key)===f.value)));
   const systems=uniq(rows.map(r=>meta[r.origin].system)).sort(),fabs=uniq(rows.map(r=>meta[r.origin].fab)).sort();
   const count=label=>rows.filter(label).length;
   const active=kind==='table'?['寫入路徑',count(r=>writes.includes(r.op))]:['呼叫路徑',count(r=>r.op==='CALL')];
   $('summary').innerHTML=[['系統',systems.length],['站點標記',fabs.length],['候選路徑',rows.length],active].map(([l,n])=>'<div><small>'+l+'</small><b>'+n+'</b></div>').join('');
   const grid=new Map();
   for(const r of rows){
    const key=JSON.stringify([meta[r.origin].system,meta[r.origin].fab]);
    if(!grid.has(key))grid.set(key,[]);
    grid.get(key).push(r.op)
   }
   $('matrix').innerHTML=rows.length?'<table><thead><tr><th>系統 / 站點</th>'+fabs.map(f=>'<th>'+h(f)+'</th>').join('')+'</tr></thead><tbody>'+systems.map(s=>'<tr><th>'+h(s)+'</th>'+fabs.map(f=>{
    const a=grid.get(JSON.stringify([s,f]));
    return '<td>'+(a?'<button data-ia="cell" data-system="'+h(s)+'" data-fab="'+h(f)+'">'+uniq(a).map(badge).join('')+' <b>'+a.length+'</b></button>':'—')+'</td>'
   }).join('')+'</tr>').join('')+'</tbody></table>':'<p>沒有符合篩選的路徑。</p>';
   $('export').disabled=!rows.length;$('evidence').hidden=!rows.length;
   focus=0;shown=60;renderList();$('list').scrollTop=0;detail()
 }
 function renderList(){
   $('count').textContent=rows.length+' 筆 · 點選路徑核對檔名與行號';
   $('list').innerHTML=rows.slice(0,shown).map((r,i)=>{
     const s=meta[r.origin];
     return '<button data-ia="row" data-n="'+i+'" class="ia-row '+(focus===i?'ia-active':'')+'">'+badge(r.op)+' <small>'+h(s.fab)+' · '+h(s.environment)+'</small><b>'+h(s.system)+'</b><small>'+h(r.entry)+'</small>'+(r.cross?'<em>跨 Repo</em>':'')+(r.state&&r.state!=='LINKED'?'<em>'+h(statuses[r.state])+'</em>':'')+'</button>'
   }).join('')+(shown<rows.length?'<button class="link" data-ia="more">顯示更多</button>':'')
 }
 function detail(){
   const r=rows[focus];if(!r)return;
   const s=meta[r.origin],route=r.route;
   const explain=(r.conditions||[]).join(' AND ');
   $('detail').innerHTML='<div class="row">'+badge(r.op)+'<b>'+h(s.system)+' · '+h(s.fab)+'</b></div>'+
    '<small>'+h([s.environment,s.db||'未指定資料庫別名',s.branch,s.commit.slice(0,12)].join(' / '))+'</small>'+
    (explain?'<div class="ia-guard">路徑條件　'+h(explain)+'</div>':'')+
    (r.note?'<p>'+h(r.note)+'</p>':'')+
    (r.cross?'<p>跨 Repo 候選依站點、環境、資料庫別名與唯一程序定義串接。</p>':'')+
    (r.service||r.arity!=null?'<small>'+h([r.service,r.rule,r.arity!=null?'參數總數 '+r.arity:''].filter(Boolean).join(' · '))+'</small>':'')+
    (r.sql?'<pre>'+h(r.sql)+'</pre>':'')+
    (r.effects?.length?'<small>'+r.effects.map(e=>h(e.join(' '))).join('　')+'</small>':'')+
    '<div class="ia-chain">'+route.map((x,i)=>{
      const b=meta[x.job];
      return '<div class="ia-step"><i>'+(i+1)+'</i><details '+(i===route.length-1?'open':'')+'><summary><strong>'+h(x.name)+'</strong><small>'+h(b.system)+' · '+h(x.path)+' L'+x.line+'</small></summary><pre>'+h(x.text)+'</pre><small>'+h(b.branch+' / '+b.commit)+'</small>'+(!lab&&x.card?'<button class="link" data-ia="jump" data-n="'+i+'">查看原始卡片 ↗</button>':'')+'</details></div>'
    }).join('')+'</div><div class="ia-end">'+h(last)+'</div>'+
    (!lab&&r.flow?'<button class="link" data-ia="flow">開啟 SQL 來源追蹤 ↗</button>':'');
   $('detail').scrollTop=0
 }
 $('input').oninput=()=>{targets();msg('')};
 $('input').onkeydown=e=>{if(e.key==='Enter')run()};
 $('target').onchange=run;
 $('filters').onchange=apply;
 root.onclick=e=>{
   const b=e.target.closest('button[data-ia]');if(!b)return;
   const d=b.dataset,a=d.ia;
   if(a==='real'||a==='demo'||a==='reload')return load(a==='reload'?lab:a==='demo');
   if(a==='kind')return pick(d.key);
   if(a==='run')return run();
   if(a==='reset'){filters();apply()}
   if(a==='cell'){
     for(const f of allFilters())if(['system','fab'].includes(f.dataset.key))f.value=d[f.dataset.key];
     apply();$('evidence').scrollIntoView({block:'start'})
   }
   if(a==='more'){shown+=60;renderList()}
   if(a==='row'){focus=Number(d.n);renderList();detail();if(window.innerWidth<740)$('detail').scrollIntoView({block:'start'})}
   if(a==='jump'||a==='flow'){
     const r=rows[focus],step=r.route[Number(d.n)||0];
     jumpImpact(step.job,step.card,a==='flow'?r.flow:null)
   }
   if(a==='csv'){
     const link=document.createElement('a');link.download='CodeCards-Impact.csv';
     link.href=URL.createObjectURL(new Blob([impactCSV(rows,meta,last,kind,partial)],{type:'text/csv;charset=utf-8'}));
     link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1500)
   }
 };
 if(offline)load(true);
 return {load,lab:()=>lab}
}

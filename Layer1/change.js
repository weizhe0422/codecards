'use strict';
function mountChange(root,data,job=''){
 const h=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const q=k=>root.querySelector('.ch-'+k);
 const C=data.changes,R=C.flatMap(c=>c.routes.map(r=>({...r,change:c.id}))),T=data.tests,ctx=data.context;
 const byId=Object.fromEntries(C.map(c=>[c.id,c]));
 const uniq=xs=>Array.from(new Set(xs));
 const types={ADD:'新增',DELETE:'移除',MODIFY:'修改',MOVE:'搬移',DATA:'共用資料表',CALLER:'跨系統呼叫候選',LOCAL:'版本內呼叫',INDEX:'既有快照',BOTH:'兩版皆有',BASE:'僅基準版',TARGET:'僅目標版',READS:'查詢',UPDATES:'更新',DELETES:'刪除',INSERTS:'新增資料',CALL:'呼叫',REVIEW:'待核對',CHECK:'待釐清',VIA:'中介元件',RAISES:'錯誤',DB_CALL:'呼叫程序',CALLS:'方法呼叫',procedure:'資料庫程序',component:'Delphi 方法',file:'檔案層級'};
 const baseline={BASE:'符合基準版',TARGET:'符合目標版',DIFFERENT:'版本不同',CONSUMER:'相依快照'};
 const labels={changes:'程式變更',routes:'影響範圍',tests:'回歸測試',scope:'版本與缺口'};
 const tag=k=>'<span class="ch-tag ch-t-'+h(k)+'">'+h(types[k]||k)+'</span>';
 const tabBtn=(k,text,attr='')=>'<button type="button" class="link" data-ch="'+k+'" '+attr+'>'+h(text)+'</button>';
 const status=['未執行','通過','失敗','略過'];
 const opt=(v,label,selected)=>'<option value="'+h(v)+'" '+(v===selected?'selected':'')+'>'+h(label)+'</option>';
 function sqlProof(c){
   return ['old','new'].map((key,i)=>{
     const sql=c[key]?.sql||[];
     if(!sql.length)return '';
     return '<details><summary>'+['基準','目標'][i]+'版 · SQL 證據（'+sql.length+'）</summary>'+sql.map(x=>'<small>'+h([x.method,x.service,x.file+' L'+x.line,...x.conditions].filter(Boolean).join(' · '))+'</small><pre>'+h(x.sql)+'</pre>').join('')+'</details>'
   }).join('')
 }
 function matrix(){
   const systems=uniq(filtered.map(r=>r.system)).sort(),fabs=uniq(filtered.map(r=>r.fab)).sort();
   if(!systems.length||systems.length*fabs.length>2000)return '';
   const counts=new Map();
   for(const r of filtered){const key=JSON.stringify([r.system,r.fab]);counts.set(key,(counts.get(key)||0)+1)}
   return table(['系統 / 站點',...fabs],systems.map(s=>'<tr><th>'+h(s)+'</th>'+fabs.map(f=>{
     const n=counts.get(JSON.stringify([s,f]));
     return '<td>'+(n?tabBtn('cell',n+' 條','data-system="'+h(s)+'" data-fab="'+h(f)+'"'):'—')+'</td>'
   }).join('')+'</tr>').join(''))
 }
 let tab='changes',picked=C[0]?.id,scope={},limit=60,filtered=[],saving=0;
 for(const t of T)t.status=data.progress?.[t.id]||t.status;
 function ref(r){
    return '<div><small>'+h(r.type.toUpperCase())+'</small><b>'+h(r.name)+'</b><code title="'+h(r.sha)+'">'+h(r.sha.slice(0,12))+'</code></div>'
 }
 const stats=[['變更項目',C.length],['涉及系統',uniq([...R.map(x=>x.system),...(C.length?[ctx.system]:[])]).length],['站點標記',uniq([...R.map(x=>x.fab),...(C.length?[ctx.fab]:[])]).length],['建議測試',T.length]];
 root.className='ch-root';
 root.innerHTML='<div class="ch-hero"><div class="row"><span class="ch-eyebrow">'+(ctx.demo?'模擬案例　／　':'')+'CHANGE IMPACT</span><small class="push">'+h(data.created.slice(0,19).replace('T',' '))+'</small></div><h1>'+h(ctx.system)+' · 變更影響報告</h1><div class="ch-refs">'+ref(data.refs[0])+'<span>→</span>'+ref(data.refs[1])+'</div></div>'+
 '<div class="ch-nums">'+stats.map(([k,n])=>'<div><small>'+k+'</small><b>'+n+'</b></div>').join('')+'</div>'+
 (data.notes.length?'<details class="ch-warn"><summary>'+data.notes.length+' 項核對提示　'+h(data.notes[0])+'</summary>'+data.notes.slice(1).map(n=>'<p>'+h(n)+'</p>').join('')+'</details>':'')+
 '<div class="ch-nav"></div><section class="ch-section"><div class="ch-controls"></div><div class="ch-results"></div></section>'+
 '<p class="ch-foot">靜態分析只列出候選影響。站點與版本須對照實際部署紀錄，測試請使用隔離環境。'+(job?'':'離線勾選僅保留在本頁，關閉前請匯出 CSV。')+'</p>';
 function table(head,body){return '<div class="ch-scroll"><table><thead><tr>'+head.map(t=>'<th>'+h(t)+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody></table></div>'}
 function place(o){return o?h(o.file)+' · L'+o.line:'—'}
 function change(){
   if(!C.length)return '<p>兩個版本間沒有可列出的變更。請查看版本與缺口。</p>';
   const c=byId[picked],old=c.old?.deps||[],next=c.new?.deps||[];
   const equal=(deps,p)=>deps.some(d=>p[0]===d[0]&&p[1]===d[1]);
   const patch=c.patch.split('\n').map(line=>'<span class="'+(line[0]==='+'?'ch-add':line[0]==='-'?'ch-del':line[0]==='@'?'ch-at':'')+'">'+h(line)+'</span>').join('\n');
   return '<div class="ch-grid"><div class="ch-menu">'+C.slice(0,limit).map(x=>'<button type="button" class="ch-item '+(c===x?'ch-active':'')+'" data-ch="pick" data-id="'+x.id+'">'+tag(x.priority)+' '+tag(x.status)+'<b>'+h(x.name)+'</b><small>'+x.id+' · '+h(types[x.kind])+' · '+x.routes.length+' 條路徑</small></button>').join('')+(limit<C.length?tabBtn('more','顯示更多'):'')+'</div>'+
   '<div class="ch-object"><div class="row">'+tag(c.priority)+' '+tag(c.status)+'<strong>'+h(c.name)+'</strong></div><small>'+place(c.old)+'　→　'+place(c.new)+'</small>'+
   (c.note?'<p>'+h(c.note)+'</p>':'')+'<div class="row ch-shortcuts">'+tabBtn('related','查看影響路徑 ('+c.routes.length+')','data-panel="routes" data-id="'+c.id+'"')+tabBtn('related','驗證此變更 ('+T.filter(t=>t.change===c.id).length+')','data-panel="tests" data-id="'+c.id+'"')+'</div>'+
   (c.deps.length?'<h3>物件內的相依與操作</h3><div class="ch-deps">'+c.deps.map(p=>'<div>'+tag(p[0])+' '+h(p[1])+' <small>'+(equal(old,p)?equal(next,p)?'兩版皆有':'僅基準版':'僅目標版')+'</small></div>').join('')+'</div>':'')+
   (c.conditions.length?'<p>相關條件　'+h(c.conditions.join(' ／ '))+'</p>':'')+
   sqlProof(c)+(c.patch?'<h3>程式差異</h3><pre>'+patch+'</pre>':'<p>無可展示的文字差異。請確認檔案路徑或權限變動。</p>')+
   (c.clipped?'<p>差異過長，請核對 Git 原始檔。</p>':'')+'</div></div>'
 }
 function dropdown(key,label,items){
    return '<select data-filter="'+key+'" aria-label="'+label+'">'+opt('','全部'+label,scope[key]||'')+uniq(items.map(r=>r[key])).filter(Boolean).sort().map(v=>opt(v,key==='change'?v+' '+byId[v].name:(['priority','why'].includes(key)?types[v]||v:v),scope[key])).join('')+'</select>'
 }
 function controls(){
   const rows=tab==='tests'?T:R;
   q('controls').innerHTML=['routes','tests'].includes(tab)?'<div class="ch-filters">'+dropdown('change','變更',rows)+dropdown('system','系統',rows)+dropdown('fab','站點',rows)+(tab==='tests'?dropdown('priority','優先級',rows):dropdown('why','依據',rows))+tabBtn('reset','重設')+'</div>':'';
 }
 function showScope(){
   return '<h2>比較依據</h2>'+data.refs.map((r,i)=>'<div class="ch-scope"><b>'+['基準','目標'][i]+'　'+h(r.name)+'</b><code>'+h(r.sha)+'</code></div>').join('')+
    '<p>'+h([ctx.system,ctx.fab,ctx.environment,ctx.db_service||'未指定資料庫別名'].join(' / '))+'</p><p>兩版共用 '+(data.rules.patterns.length+data.rules.reviewed.length)+' 筆 SQL 規則。已記錄完整設定於 report.json。</p>'+
    '<h3>既有快照 · '+data.scopes.length+'</h3><p>既有掃描可能涵蓋其他分支或環境。版本相符只表示 Git Commit 相同。</p>'+
    table(['系統','站點 / 環境','資料庫別名','分支 / 版本','基準核對'],data.scopes.map(s=>'<tr><td>'+h(s.system)+'</td><td>'+h(s.fab+' / '+s.environment)+'</td><td>'+h(s.db||'—')+'</td><td>'+h(s.branch)+'<small title="'+h(s.commit)+'">'+h(s.commit.slice(0,12))+'</small></td><td>'+h(baseline[s.baseline])+'</td></tr>').join(''))+
    '<details><summary>Git 差異清單 · '+data.files.length+' 個檔案</summary>'+data.files.map(f=>'<small>'+h(f.status+'　'+(f.old||'—')+' → '+(f.new||'—'))+'</small>').join('')+'</details>'+
    data.gaps.map((g,i)=>'<details><summary>'+['基準版','目標版'][i]+' · '+g.count+' 筆解析缺口（最多列出 35 筆）</summary>'+g.examples.map(s=>'<small>'+h(s.path)+' L'+s.start_line+' · '+h(s.reason)+'</small>').join('')+'</details>').join('')
 }
 function repaint(){
   const oldScroll=q('results').querySelector('.ch-menu')?.scrollTop||0;
   if(tab==='changes'){q('results').innerHTML=change();const menu=q('results').querySelector('.ch-menu');if(menu)menu.scrollTop=oldScroll;return}
   if(tab==='scope'){q('results').innerHTML=showScope();return}
   filtered=(tab==='tests'?T:R).filter(r=>Object.entries(scope).every(([k,v])=>!v||r[k]===v));
   let html='<div class="row ch-top"><b>'+filtered.length+(tab==='tests'?' 個建議案例':' 條候選路徑')+'</b>';
   if(tab==='tests')html+='<small class="ch-count"></small><button class="secondary push" data-ch="csv">匯出目前 CSV</button></div><p>優先級依寫入、移除、介面及證據完整性建議。結果須由執行人員填寫。<span class="ch-save"></span></p>';
   else html+='</div><p>跨系統呼叫依完整名稱比對。共用資料表代表潛在相依，請先核對服務、版本與實際使用欄位。</p>'+matrix();
   if(!filtered.length)html+='<p>此範圍查無項目，請檢查篩選或解析缺口。</p>';
   else if(tab==='routes')html+=filtered.slice(0,limit).map(r=>'<details class="ch-card"><summary>'+tag(r.why)+' '+tag(r.op)+' <b>'+h(r.system)+' · '+h(r.fab)+'</b>　'+h(r.entry)+'<small>'+r.id+'　'+h(r.target)+'　'+h(types[r.side])+'　'+h(r.environment)+'</small></summary><div class="ch-path">'+r.chain.map(s=>'<div><b>'+h(s.name)+'</b><small>'+h(s.system+' / '+s.file)+' L'+s.line+' · '+h(s.commit.slice(0,12))+'</small></div>').join('')+'</div><p>'+h([r.db,r.branch,r.conditions.join(' AND '),r.scope_note,r.note].filter(Boolean).join(' · '))+'</p>'+(job&&!ctx.demo&&r.side==='INDEX'?tabBtn('jump','開啟快照卡片 ↗','data-ref="'+r.id+'"')+'　':'')+tabBtn('pick','回到 '+r.change,'data-id="'+r.change+'"')+'</details>').join('');
   else html+=filtered.slice(0,limit).map(t=>'<article class="ch-card"><div class="row">'+tag(t.priority)+'<b>'+h(t.theme)+'</b>'+tabBtn('pick',t.change,'data-id="'+t.change+'"')+'<select class="push" data-test="'+t.id+'" aria-label="'+t.id+' 測試結果">'+status.map(v=>opt(v,v,t.status)).join('')+'</select></div><small>'+h([t.id,t.system,t.fab,t.environment,t.entry].join(' · '))+'</small>'+(t.conditions.length?'<small>相關條件　'+h(t.conditions.join(' ／ '))+'</small>':'')+'<p>'+h(t.action)+'</p><div class="ch-expect"><b>預期</b>　'+h(t.expect)+'</div>'+(t.paths.length?'<small>相關路徑　'+h(t.paths.join('、'))+'</small>':'')+'</article>').join('');
   q('results').innerHTML=html+(filtered.length>limit?tabBtn('more','顯示更多'):'');count()
 }
 function count(){if(q('count'))q('count').textContent='通過 '+filtered.filter(t=>t.status==='通過').length+' · 失敗 '+filtered.filter(t=>t.status==='失敗').length+' · 未執行 '+filtered.filter(t=>t.status==='未執行').length}
 function render(){
    q('nav').innerHTML=Object.entries(labels).map(([k,t])=>'<button type="button" data-ch="tab" data-panel="'+k+'" class="'+(k===tab?'ch-selected':'')+'">'+t+'</button>').join('');
    controls();repaint()
 }
 function csv(){
    const fields=['id','priority','change','system','fab','environment','entry','theme','conditions','action','expect','paths','status','commit'];
    const lines=[['測試','優先級','變更','系統','站點','環境','入口','情境','條件','步驟','預期結果','路徑','結果','相依版本','變更物件','基準 SHA','目標 SHA'],...filtered.map(t=>[...fields.map(k=>t[k]),byId[t.change].name,...data.refs.map(r=>r.sha)])];
    const cell=x=>{let s=String(x??'');if(/^[\s\ufeff]*[=+@-]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};
    const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\ufeff'+lines.map(l=>l.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));a.download='CodeCards-Regression.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
 }
 root.onclick=e=>{
   const d=e.target.closest('button[data-ch]')?.dataset;if(!d)return;
   if(d.ch==='csv')return csv();
   if(d.ch==='cell'){scope.system=d.system;scope.fab=d.fab;limit=60;render();return}
   if(d.ch==='jump'){const step=R.find(x=>x.id===d.ref)?.chain[0];if(step)jumpImpact(step.job,step.card,null);return}
   if(d.ch==='more'){limit+=60;repaint();return}
   if(d.ch==='pick'){picked=d.id;if(tab==='changes'){repaint();return}tab='changes'}
   else if(d.panel)tab=d.panel;
   limit=tab==='changes'?Math.max(60,C.indexOf(byId[picked])+1):60;
   scope=d.ch==='related'?{change:d.id}:{};
   render();q('nav').scrollIntoView({block:'nearest'})
 };
 root.onchange=async e=>{
    const box=e.target,k=box.dataset.filter,id=box.dataset.test;
    if(k){scope[k]=box.value;limit=60;repaint();return}
    if(!id)return;
    const t=T.find(x=>x.id===id),old=t.status;t.status=box.value;count();
    if(!job)return;
    box.disabled=true;saving++;
    try{await api('compare/'+job+'/progress',{test:id,status:t.status});if(q('save'))q('save').textContent=' 已儲存於本機。'}
    catch(err){box.value=t.status=old;count();if(q('save'))q('save').textContent=' 儲存失敗，請重試。'}
    finally{saving--;box.disabled=false}
 };
 render()
}

'use strict';
(()=>{
const d=id=>document.getElementById(id), h=esc;
let lab=false,page='git',view=null,key='',refreshId=0,generation=0,chosenHistory=null;
const modes={QUERY:'限查詢',WRITE:'限寫入',AUTO:'查詢與寫入',IGNORE:'排除這個方法',OFF:'停用此規則'};
const tags={REVIEW:'待覆核',MIXED:'參數位置衝突',SINK:'疑似非執行'};
const shapes={flow:'跨方法傳遞',variable:'變數',literal:'字串常值',concat:'字串串接',list:'清單組合',dynamic:'動態或未知'};
const types={MATCH:'符合',UNKNOWN:'未解析',POSITION:'參數衝突',MODE:'操作不符',AMBIGUOUS:'多個 SQL 參數',IGNORE:'排除',OFF:'停用'};
function msg(text='',kind=''){
 d('message').hidden=!text;d('message').className=kind;d('message').textContent=text;
}
function stat(n,t){return `<div class="stat"><small>${h(t)}</small><b>${n}</b></div>`}
function flag(g){return badge(tags[g.risk],g.risk==='REVIEW'?'CODE':'failed')}
function scopeLabel(s){return [s.system,s.fab,s.environment,s.branch].join(' / ')}
function cur(){return view.groups.find(g=>g.key===key)}
function change(which){
 page=which;d('compare').hidden=page!=='compare';d('impact').hidden=page!=='impact';d('studio').hidden=page==='git'||page==='impact'||page==='compare';d('gitview').hidden=page!=='git';
 ['git','compare','impact','review','log'].forEach(k=>d(k+'Tab').classList.toggle('here',page===k));
 if(page==='compare'){refreshId++;generation++;openComparisons();return}
 if(page==='impact'){refreshId++;generation++;openImpact();return}
 if(page!=='git')load();else{refreshId++;generation++;refresh()}
}
async function load(success=''){
 const request=++refreshId;generation++;
 d('real').classList.toggle('on',!lab);d('lab').classList.toggle('on',lab);
 d('paneltitle').textContent=page==='log'?'規則版本':'共用元件探索';
 d('panelintro').textContent=page==='log'?'每次覆核都會留下版本。可帶回先前設定，重新驗證後另存新版。':'比較 SQL 所在參數，檢查呼叫證據，再選擇適用範圍。';
 msg('正在讀取分析結果…');d('overview').innerHTML='';d('decision').innerHTML='';
 try{
  const res=await api(lab?'lab':'discover');if(request!==refreshId)return;view=res;
  const groups=view.groups,scopes=groups.flatMap(g=>g.scopes);
  msg(success||(lab?'範例與正式規則分開保存。先選 DBBridge.SendSQL 的 2 參數版本，勾選 ReserveA 和 TransferB，選第 2 個參數，填 DemoGateway，再按試跑。':
   (view.skipped?'有 '+view.skipped+' 筆舊版或缺少檔案的工作無法比較，請重新分析。':'')),success?'good':'');
  d('overview').innerHTML=`<div class="stats">${stat(view.scope_count,'分析範圍')+stat(groups.length,'候選方法簽名')+stat(groups.filter(g=>g.risk==='MIXED').length,'參數位置衝突')+stat(scopes.filter(s=>s.rule&&s.rule.mode!=='OFF').length,'已生效的範圍規則')}</div>`;
  if(page==='log'){historyView();return}
  if(!groups.length){
    d('decision').innerHTML='<section class="blank"><h2>尚無可比較的 SQL 呼叫</h2><p>先在 Git 分析頁掃描 Delphi 專案，或用三套內建範例測試同名元件的差異。</p><button class="primary" id="tryLab">開啟三套範例</button></section>';
    d('tryLab').onclick=()=>{lab=true;load()};return
  }
  if(!cur())key=groups[0].key;
  d('decision').innerHTML=`<div class="pgrid"><section class="side"><h3 class="sidebarheading">共用方法</h3><input type="search" id="filterMethod" aria-label="搜尋共用方法" placeholder="方法、系統或操作"><div id="methods"></div></section><section id="focus"></section></div>`;
  d('filterMethod').oninput=methods;
  methods();focusCard(chosenHistory);chosenHistory=null;
 }catch(e){if(request===refreshId)msg(e.message,'bad')}
}
function methods(){
 const q=d('filterMethod').value.trim().toLowerCase();
 d('methods').innerHTML=view.groups.filter(g=>[g.call,...g.ops,...g.scopes.map(s=>s.system)].join(' ').toLowerCase().includes(q)).map(g=>{
  const n=g.scopes.filter(s=>s.rule&&s.rule.mode!=='OFF').length;
  return `<button class="method ${key===g.key?'chosen':''}" data-method="${g.key}"><strong>${h(g.call)} <span class="pill">${g.arity} 參數</span></strong>${flag(g)} ${n?badge(n+' 個範圍生效','done'):''}<small>${g.systems} 個系統 · ${g.hits} 次呼叫</small></button>`
 }).join('')||'<p class="empty">找不到相符的方法</p>';
}
function historyView(){
 d('decision').innerHTML=`<section><div class="row"><h2>覆核紀錄</h2><button id="exportHistory" class="link push">匯出紀錄 JSON</button></div>${view.history.map(r=>{
 const s=r.summary,x=r.rule,g=view.groups.find(g=>g.key===r.signature),live=g?.scopes.find(t=>t.identity===r.scope);
 return `<div class="entrylog"><div>${badge('v'+r.seq,live?.version===r.seq?'CODE':'')}　${live?.version===r.seq?(x.mode==='OFF'?'已停用':'目前版本'):'歷史'}<small>${h(r.ts.slice(0,19).replace('T',' '))} · ${h(r.actor)}</small></div><div><b>${h(x.call)} (${x.arity})</b><small>${h(scopeLabel(s))}</small><small>${h(s.commit.slice(0,12))}</small></div><div>${h(modes[x.mode])} ${x.service?'· #'+x.sql_arg+' · '+h(x.service):''}<small>${h(r.note)}</small></div><div>${live?`<button class="secondary" data-restore="${r.seq}">帶回試跑</button>`:'目前未命中'}</div></div>`
 }).join('')||'<p class="empty">尚無覆核紀錄</p>'}</section>`;
 d('exportHistory').onclick=()=>{
   const a=document.createElement('a');a.download='CodeCards-Reviews.json';a.href=URL.createObjectURL(new Blob([JSON.stringify(view.history,null,2)],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
 }
}
function siteLines(site){
 const info=site.args.map(a=>`第 ${a.pos} 個 · ${h(shapes[a.shape])} · ${h(a.op||'未知')} ${a.effects.map(([kind,t])=>h(kind)+' '+h(t)).join('、')}`).join('<br>');
 const conditions=[...new Set(site.args.flatMap(a=>(a.trace||[]).filter(s=>s.kind==='branch').map(s=>h(s.detail))))];
 const trace=[...new Set(site.args.flatMap(a=>(a.trace||[]).filter(s=>['return','argument'].includes(s.kind)).map(s=>h(s.symbol)+' · '+h(s.path)+' L'+h(s.line))))];
 return `<div class="evi">${conditions.length?'<b>'+conditions.join(' AND ')+'</b><br>':''}${h(site.path)} L${site.start} · ${h(site.src)}<br>${info||'無可辨識 SQL'}${site.conditional?' · 條件編譯待查':''}${trace.length?'<small>'+trace.join('<br>')+'</small>':''}${site.excerpt?'<pre>'+h(site.excerpt)+'</pre>':''}</div>`
}
function focusCard(restore=null){
 generation++;
 const g=cur(),v=restore?.rule;
 const mode=v?.mode||(g.risk==='SINK'?'IGNORE':g.ops.length===1&&g.ops[0]==='SELECT'?'QUERY':g.ops.includes('SELECT')?'AUTO':'WRITE');
 const arg=v?.sql_arg||g.positions[0]||1;
 d('focus').innerHTML=`<div class="row"><h2>${h(g.call)}</h2>${flag(g)}</div>
 <p>共 ${g.arity} 個參數 · ${g.hits} 次呼叫 · ${h(g.ops.join(' / ')||'動態語句')}</p>
 ${restore?'<div class="introbox">已載入 v'+restore.seq+' 的設定。試跑會使用目前的來源快照。</div>':''}
 ${g.risk==='SINK'?'<p class="warn">可能只記錄或顯示 SQL。僅可排除或停用，避免建立錯誤的資料庫關聯。</p>':''}
 <div class="row shead"><h3>1　選擇適用範圍</h3><button class="link push" id="allScopes">全部選取</button></div>
 ${g.scopes.map((s,i)=>{
  const label=Object.entries(s.positions).map(([pos,n])=>'第 '+pos+' 個參數 × '+n).join('、')||'位置待確認';
  const active=s.rule?'v'+s.version+' · '+modes[s.rule.mode]+(s.rule.service?' · #'+s.rule.sql_arg+' · '+s.rule.service:''):'尚未覆核';
  return `<div class="systemline"><label class="scope"><input type="checkbox" data-scope="${i}" ${(restore?s.identity===restore.scope:g.scopes.length===1)?'checked':''}><div><b>${h(s.system)}</b>　${badge(label,'CODE')}<small>${h([s.fab,s.environment,s.branch].join(' / '))} · ${lab?'模擬來源':h(s.commit.slice(0,10))} · ${h(active)}</small></div></label>
  <details><summary>查看 ${s.sites.length} 處呼叫證據</summary><div class="wraplist">${s.sites.map(siteLines).join('')}</div></details></div>`
 }).join('')}
 <div class="review"><div class="row"><h3>2　設定辨識方式</h3><button class="link push" id="inspectModel">預覽地端 LLM 輸入</button></div>
 <div id="advice"></div><div class="pair shead"><label>SQL 位置<select id="sqlPosition">${Array.from({length:Math.min(g.arity,32)},(_,i)=>`<option value="${i+1}" ${arg===i+1?'selected':''}>第 ${i+1} 個</option>`).join('')}</select></label>
 <label>處理方式<select id="ruleMode">${Object.entries(modes).map(([k,name])=>`<option value="${k}" ${k===mode?'selected':''} ${g.risk==='SINK'&&!['IGNORE','OFF'].includes(k)?'disabled':''}>${name}</option>`).join('')}</select></label>
 <label>中介服務<input id="service" maxlength="100" placeholder="已查證的服務名稱" value="${h(v?.service||'')}"></label></div>
 <div class="row actions"><button class="primary" id="trial">試跑規則</button><small>僅重播靜態證據，不連資料庫。</small></div>
 <div id="trialResult"></div></div><div class="review" id="publishPanel" hidden><h3>3　工程師覆核</h3><label>覆核人<input id="actor" maxlength="80" placeholder="姓名或工號"></label><label>驗證依據<input id="approvalNote" maxlength="500" placeholder="元件版本、服務契約或測試紀錄"></label>
 <p class="notice">${lab?'只寫入範例紀錄，不影響真實專案。':'只影響下次相同 Repo、系統、分支、站點與環境的分析。舊結果不會改寫。'}</p>
 <button class="primary" id="publish">確認並建立版本</button><p id="publishMessage" role="alert"></p></div>`;
 const checks=()=>[...d('focus').querySelectorAll('[data-scope]')];
 function params(){return {lab,key:g.key,revision:g.revision,scopes:checks().filter(c=>c.checked).map(c=>g.scopes[Number(c.dataset.scope)].identity),mode:d('ruleMode').value,pos:Number(d('sqlPosition').value),service:d('service').value.trim()}}
 function invalidate(){
  generation++;d('publishPanel').hidden=true;d('trialResult').innerHTML='';d('advice').innerHTML='';
  const off=['IGNORE','OFF'].includes(d('ruleMode').value);
  d('service').disabled=off;d('sqlPosition').disabled=off;
 }
 invalidate();
 d('allScopes').onclick=()=>{const val=!checks().every(c=>c.checked);checks().forEach(c=>c.checked=val);invalidate()};
 checks().forEach(c=>c.onchange=invalidate);
 d('service').oninput=invalidate;d('sqlPosition').onchange=d('ruleMode').onchange=invalidate;
 d('inspectModel').onclick=async()=>{
  const state=generation,body=params();
  const fail=e=>{if(state===generation)d('advice').textContent=e.message};
  try{
   const r=await api('inspect',body);if(state!==generation)return;
   d('advice').innerHTML=`<div class="introbox">${r.enabled?'目的地 '+h(r.destination)+' · '+(r.auth==='api-key'?'api-key':'Bearer'):'尚未設定 CODECARDS_URL 與 CODECARDS_MODEL，僅供預覽。'}<pre>${h(JSON.stringify(r.payload,null,2))}</pre>${r.enabled?'<button class="secondary" id="ask">送出本次統計，取得建議</button>':''}<div id="answer"></div></div>`;
   if(r.enabled)d('ask').onclick=async()=>{
    d('ask').disabled=true;d('answer').textContent='模型分析中…';
    try{
     const a=await api('advice',{...body,model_token:r.token});if(state!==generation)return;
     d('answer').innerHTML=`<b>模型建議 · ${h(modes[a.decision]||'需覆核')} ${a.pos?' · 第 '+a.pos+' 個參數':''}</b><p>${h(a.reason)}</p><p>待確認　${h(a.verify)}</p>`;
    }catch(e){fail(e)}
   }
  }catch(e){fail(e)}
 };
 d('trial').onclick=async()=>{
  const state=++generation,body=params();d('publishPanel').hidden=true;d('trialResult').textContent='比對中…';
  try{
   const r=await api('trial',body);if(state!==generation)return;
   const t=r.totals;
   d('trialResult').innerHTML=`<div class="row notice">${Object.entries(t).filter(([k])=>k!=='edges').map(([k,n])=>badge(types[k]+' '+n,['MATCH','OFF','IGNORE'].includes(k)?'done':'failed')).join('')}${badge('預期資料關聯 '+t.edges,'CODE')}</div>
   <div class="wraplist">${r.rows.map(x=>`<div class="evi"><b>${h(x.system)} · ${h(types[x.status])}</b>　${h(x.path)} L${x.line}<small>${x.edges.map(e=>h(e.join(' '))).join('、')}</small></div>`).join('')}</div>
   ${r.issues.length?'<div class="warn">'+r.issues.map(h).join('<br>')+'</div>':''}`;
   if(!r.issues.length){
    d('publishPanel').hidden=false;d('publishMessage').textContent='';
    d('publish').onclick=async()=>{
     const btn=d('publish');btn.disabled=true;
     try{
      const result=await api('publish',{...body,token:r.token,actor:d('actor').value,note:d('approvalNote').value});
      if(state!==generation)return;
      await load('完成覆核，已為 '+result.changed+' 個範圍建立版本。'+(lab?'僅影響範例。':'重新執行 Git 分析即可使用新規則。'));d('studio').scrollIntoView({block:'start'})
     }catch(e){if(state===generation)d('publishMessage').textContent=e.message}finally{btn.disabled=false}
    }
   }
  }catch(e){if(state===generation)d('trialResult').textContent=e.message}
 }
}
d('decision').addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.method){key=b.dataset.method;methods();focusCard();if(innerWidth<=840)d('focus').scrollIntoView({block:'start'})}
 if(b.dataset.restore){chosenHistory=view.history.find(x=>x.seq===Number(b.dataset.restore));key=chosenHistory.signature;change('review')}
});
d('real').onclick=()=>{lab=false;key='';load()};d('lab').onclick=()=>{lab=true;key='';load()};
d('reload').onclick=()=>load();
['git','compare','impact','review','log'].forEach(k=>d(k+'Tab').onclick=()=>change(k));
})();

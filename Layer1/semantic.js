'use strict';
const $=id=>document.getElementById(id), esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const token=document.querySelector('[name=local-token]').content,sample=JSON.parse($('sample').textContent);
const types={CODE:'程式卡',DATA:'資料卡',ERROR:'錯誤卡'},groups={ui:'畫面與觸發事件',condition:'判斷條件',effect:'資料及元件',error:'異常與訊息',hint:'程式註解'},fields={purpose:'功能與目的',operation:'操作方式',precondition:'前置條件',exception:'異常情境',report:'可能的報案說法'};
const actions={generate:'模型產生草稿',draft:'儲存草稿',approve:'核准',reject:'退回',revoke:'撤銷核准'};
let jobs=[],items=[],cfg={},scope={},detail,cid='',page=0,reviewer='',gloss='',current=0,pending=false;
const message=s=>{$('status').textContent=s};
const flag=t=>'<span class="tag '+t+'">'+types[t]+'</span>';
const describe=t=>Object.keys(fields).map(k=>'<p><b>'+fields[k]+'</b>　'+esc(t[k]||'未提供')+'</p>').join('');
const option=(id,label)=>'<option value="'+esc(id)+'">'+esc(label)+'</option>';
const selector=()=>({job:$('job').value,engine:$('engine').value,cid,glossary:gloss});
async function post(action,params={}){
 const r=await fetch('/api/semantic',{method:'POST',headers:{'X-Local-Token':token,'Content-Type':'application/json'},body:JSON.stringify({...selector(),action,...params})});
 const d=await r.json();if(!r.ok)throw Error(d.error||'讀取失敗');return d;
}
async function start(){
 if(sample){
  $('job').innerHTML=option('demo','圖書預約 · 範例快照');$('engine').innerHTML=option('tree','Tree-sitter Pascal');$('job').disabled=$('engine').disabled=true;
  items=sample.items;scope=sample.scope;gloss=sample.glossary;await openCard('C03');return;
 }
 document.querySelectorAll('.live').forEach(e=>e.hidden=false);$('env').textContent='本機模式';
 const [jid,engine,initial]=location.hash.slice(1).split('/');
 jobs=(await (await fetch('/api/jobs')).json()).jobs.filter(x=>x.state==='done'&&x.parsers?.length);
 $('job').innerHTML=jobs.map(j=>option(j.id,j.system+' · '+j.branch+' · '+j.commit.slice(0,10)+' · '+j.started.slice(0,16))).join('');
 if(!jobs.length){$('batch').hidden=true;$('intro').textContent='尚無建卡工作。請回建卡工作台執行「圖書試跑」或掃描 Git 分支，再按重新載入。';$('export').disabled=true;return}
 if(jobs.some(j=>j.id===jid))$('job').value=jid;
 await changeJob(engine,initial);
}
async function changeJob(engine,initial){
 const ks=jobs.find(j=>j.id===$('job').value).parsers;
 $('engine').innerHTML=ks.map(k=>option(k,({tree:'Tree-sitter Pascal',builtin:'內建 Parser',ast:'DelphiAST'})[k])).join('');
 if(ks.includes(engine))$('engine').value=engine;
 await load(initial);
}
async function load(id){
 resetBatch();$('batchGloss').value='';const n=++current;$('workspace').hidden=true;$('export').disabled=true;gloss='';cid='';page=0;$('filter').value='';$('find').value='';
 const d=await post('list');if(n!==current)return;
 items=d.items;scope=d.scope;cfg=d.settings;
 if(!items.length){$('intro').textContent='此快照沒有卡片，請先查看 Parser 報告。';return}
 page=Math.floor(Math.max(0,items.findIndex(x=>x.id===id))/40);await openCard(items.some(x=>x.id===id)?id:items[0].id);
}
function filtered(){
 const query=$('find').value.trim().toLowerCase(),k=$('filter').value;
 return items.filter(x=>(!k||x.type===k||x[k])&&(x.name+' '+x.id).toLowerCase().includes(query));
}
function catalog(){
 const list=filtered();
 const pages=Math.max(1,Math.ceil(list.length/40));page=Math.min(page,pages-1);
 $('count').textContent=list.length+' / '+items.length;
 $('cards').innerHTML=list.slice(page*40,page*40+40).map(x=>'<button class="entry '+(x.id===cid?'on':'')+'" data-card="'+esc(x.id)+'">'+flag(x.type)+' <small>'+esc(x.id)+'</small><b>'+esc(x.name)+'</b><small>'+x.facts+' 筆線索　'+(x.approved?'已核准 ':'')+(x.draft?'待核對':!x.approved?'尚無草稿':'')+'</small></button>').join('')||'<p class="pad">沒有符合的卡片。</p>';
 $('pagination').innerHTML=pages>1?'<button data-page="-1" '+(!page?'disabled':'')+'>上一頁</button><small>'+(page+1)+' / '+pages+'</small><button data-page="1" '+(page===pages-1?'disabled':'')+'>下一頁</button>':'';
 $('intro').textContent=sample?'圖書預約範例 · 六張卡片各提供兩輪模擬草稿。可編輯、模擬核准及撤銷，變更僅在本頁有效。':scope.system+' · '+scope.revision.slice(0,12)+'　｜　'+items.length+' 張卡片　·　'+items.filter(x=>x.facts).length+' 張有附加線索　·　'+items.filter(x=>x.draft).length+' 待核對　·　'+items.filter(x=>x.approved).length+' 已核准。核准文字只加入「工單找程式」的 2.5 語意卡結果。';
}
async function openCard(id){
 if(pending)return;
 const n=++current;cid=id;message('');$('card').innerHTML='<p class="pad">讀取卡片…</p>';
 const d=sample?sample.details[id]:await post('get');
 if(n!==current)return;detail=d;$('workspace').hidden=false;$('export').disabled=false;render();
}
function render(){
 const {state:s,row:r,refs,payload}=detail,active=s.active,draft=s.draft,txt=draft?.text||active?.text||{};
 const item=items.find(x=>x.id===r.id);item.draft=!!draft;item.approved=!!active;catalog();
 const ids=draft?.refs||active?.refs||[r.ref];
 const uncertain=!r.facts.some(f=>f.group==='error'&&!f.via.length&&!f.candidate);
 const link=sample?'':'<a target="_blank" rel="noopener" href="/api/'+$('job').value+'/study'+(jobs.find(j=>j.id===$('job').value).parsers[0]===$('engine').value?'':'/'+$('engine').value)+'#'+encodeURIComponent(cid)+'">開啟關聯圖 ↗</a>';
 const facts=Object.entries(groups).map(([g,label])=>{
 const ls=r.facts.filter(f=>f.group===g);if(!ls.length)return '';
 return '<div class="group">'+label+'</div>'+ls.map(f=>{const v=refs.find(a=>a.ref===f.ref&&a.line===f.line);return '<div class="fact"><b>'+esc(f.text)+'</b>'+(f.candidate?'<span class="tag maybe">候選</span> ':'')+'<button data-ref="'+esc(f.ref)+'">'+esc(v?.path)+' · L'+f.line+' ↗</button>'+(f.via.length?'<small>經由 '+f.via.map(id=>'<button data-ref="'+esc(id)+'">'+esc(id)+'</button>').join(' → ')+'</small>':'')+'</div>'}).join('')
 }).join('');
 const source=refs.filter((x,i)=>refs.findIndex(y=>y.ref===x.ref)===i).map(x=>'<label class="source"><input class="ref" type="checkbox" value="'+esc(x.ref)+'" '+(ids.includes(x.ref)?'checked':'')+'> '+esc(x.ref)+' · '+esc(x.path)+' L'+x.line+'<code>'+esc(x.code)+'</code></label>').join('');
 const demo=sample?'<details><summary>對照第一輪草稿 · 未加入領域詞彙</summary>'+describe(detail.before)+'<p>第二輪同時加入系統名稱、詞彙與更明確的提示。兩次均為模型實際輸出。</p></details>':'';
 const local=sample?'<details><summary>查看第二輪領域詞彙</summary><p>'+esc(gloss)+'</p></details>':'<details id="model"><summary>使用地端 LLM 產生草稿</summary><p>'+esc(cfg.model||'尚未設定模型')+'　'+esc(cfg.url)+'</p><a href="/gap.html" target="_blank" rel="noopener">設定 API ↗</a>　<small>設定後請重新載入工作台</small><label><br>本次工作詞彙表（切換工作會清空）<textarea id="gloss" maxlength="600" placeholder="例如 BOOK = 圖書">'+esc(gloss)+'</textarea></label><button id="preview">預覽傳送內容</button><div id="previewBox" hidden><pre id="request"></pre><label><input type="checkbox" id="consent"> 已確認目的地、詞彙與原始碼片段，允許送出這一張。新草稿會替換待審版本。</label><p><button class="solid" id="generate">送出並產生草稿</button></p></div></details>';
 const edits=Object.entries(fields).map(([k,label])=>'<div class="field"><label>'+label+'<textarea data-text="'+k+'" maxlength="360" rows="2" placeholder="證據不足可留空">'+esc(txt[k]||'')+'</textarea></label></div>').join('');
 $('card').innerHTML='<div class="head"><div class="bar">'+flag(r.type)+'<small>'+esc(cid)+' · v'+s.version+'</small>'+(active?'<span class="tag ok">已核准</span>':'')+(draft?'<span class="tag maybe">待核對</span>':'')+'<i></i>'+link+'</div><h2>'+esc(r.name)+'</h2><small>'+esc(refs[0].path)+' · L'+refs[0].line+'　'+esc(draft?.model||draft?.source||'')+'</small></div>'+
 '<div class="inside"><section><div class="bar"><h3>語意描述</h3><i></i><small>'+(draft?'草稿未進入搜尋':active?'使用核准版本':'尚無描述')+'</small></div>'+
 (sample&&cid==='C03'?'<div class="warning">模型把按鈕操作當作程序前置條件。請比對 PKG_BOOK.pkb 的數量判斷，再決定保留哪些文字。</div><button id="correct">填入示範修訂</button>':'')+
 demo+local+(active?'<details><summary>已核准版本 · '+esc(active.reviewer)+'</summary>'+describe(active.text)+'</details>':'')+edits+
 '<details id="citations"><summary>核對並選取來源證據</summary>'+source+'</details><p><button id="draft">儲存草稿</button></p>'+
 '<div class="inline"><input id="reviewer" maxlength="64" aria-label="核對人" placeholder="核對人姓名或工號" value="'+esc(reviewer)+'"><p><label><input id="checked" type="checkbox"> 已核對描述與原始碼</label></p>'+
 (uncertain?'<div class="warning"><label><input id="uncertain" type="checkbox"> 此卡沒有直接拋錯證據。若保留異常欄位，我已另行查證。</label></div>':'')+
 '<div class="bar">'+(draft?'<button id="approve" class="solid">'+(sample?'模擬核准':'核准並加入搜尋')+'</button><button id="reject">退回草稿</button>':'')+(active?'<button id="revoke">撤銷核准</button>':'')+'</div></div>'+
 '<details><summary>核對紀錄</summary>'+detail.history.map(h=>'<p>v'+h.version+'　'+esc(actions[h.action])+'　'+esc(h.reviewer)+'<br><small>'+new Date(h.stamp*1000).toLocaleString('zh-TW')+'</small></p>').join('')+'</details></section>'+
 '<section><div class="bar"><h3>來源與關聯</h3><i></i><button data-ref="'+esc(r.ref)+'">主證據 '+esc(r.ref)+'</button></div><small>候選代表跨方法關聯或尚未確認的解析結果。點選檔名可查看原始碼。</small><div id="snippet"><pre>'+esc(payload.source)+(payload.truncated?'\n…':'')+'</pre></div><div id="evidence">'+(facts||'<p>此卡僅有主證據。</p>')+'</div>'+(r.omitted?'<p>另有 '+r.omitted+' 筆線索，請查完整卡片。</p>':'')+'</section></div>';
 $('reviewer').oninput=e=>reviewer=e.target.value;
 if($('correct'))$('correct').onclick=()=>{document.querySelectorAll('[data-text]').forEach(t=>t.value=sample.correction[t.dataset.text]);message('這是示範修訂，請核對後儲存草稿。')};
 if($('gloss')){
  $('gloss').oninput=e=>{gloss=e.target.value;$('previewBox').hidden=true;$('consent').checked=false};
  $('preview').onclick=()=>task(async()=>{
   const d=await post('get');if(d.state.version!==s.version)throw Error('目前卡片已變更，請重新載入。');
   detail.fingerprint=d.fingerprint;$('request').textContent=JSON.stringify(d.payload,null,2);
   $('previewBox').hidden=false;$('consent').checked=false;
  });
 }
 for(const act of Object.keys(actions))if($(act))$(act).onclick=()=>task(()=>change(act));
 document.querySelectorAll('[data-ref]').forEach(btn=>btn.onclick=()=>task(async()=>{
  const ref=btn.dataset.ref;const e=sample?sample.evidence[ref]:await post('source',{ref});
  $('snippet').innerHTML='<small>'+esc(e.path)+' · L'+e.start_line+'–'+e.end_line+'</small><pre>'+esc(e.snippet.split('\n').map((l,i)=>e.start_line+i+'  '+l).join('\n'))+'</pre>';
  $('snippet').scrollIntoView({block:'nearest'})
 }));
}
async function task(fn){
 if(pending)return;pending=true;message('');$('studio').inert=true;
 try{await fn()}catch(e){message(e.message)}finally{pending=false;$('studio').inert=false}
}
function mock(a,p){
 const s=detail.state;if(a==='draft')s.draft={text:p.text,source:'manual',refs:p.refs};
 if(a==='approve'){s.active={...s.draft,reviewer};s.draft=null}
 if(a==='reject')s.draft=null;if(a==='revoke')s.active=null;
 detail.history.unshift({version:++s.version,action:a,reviewer,stamp:Date.now()/1000});
}
async function change(action){
 const {row,state,fingerprint}=detail;
 const text=Object.fromEntries([...document.querySelectorAll('[data-text]')].map(t=>[t.dataset.text,t.value.trim().replace(/\s+/g,' ')]));
 const refs=[...document.querySelectorAll('.ref:checked')].map(t=>t.value);
 const params={text,refs,key:row.key,version:state.version,reviewer:reviewer.trim(),checked:$('checked').checked,uncertain:$('uncertain')?.checked===true,fingerprint,consent:$('consent')?.checked===true,modelVersion:cfg.version};
 if(action==='generate'&&!params.consent)throw Error('請先核對傳送內容並勾選同意。');
 if(action==='draft'&&(!Object.values(text).some(Boolean)||!refs.length))throw Error('請填寫描述，並至少選取一筆來源。');
 if(['approve','reject','revoke'].includes(action)&&!params.reviewer)throw Error('請填寫核對人。');
 if(action==='approve'){
  if(!params.checked)throw Error('請先核對並勾選來源。');
  if(Object.keys(fields).some(k=>text[k]!==state.draft.text[k])||refs.slice().sort().join()!==state.draft.refs.slice().sort().join())throw Error('內容或證據有變更，請先儲存草稿。');
  if(text.exception&&$('uncertain')&&!params.uncertain)throw Error('請確認異常證據或刪除異常描述。');
 }
 if(action==='generate')message('地端模型處理中，請稍候。');
 if(sample)mock(action,params);else detail=await post(action,params);
 render();message((sample?'模擬操作 · ':'')+actions[action]+'完成。');
}
$('find').oninput=$('filter').onchange=()=>{page=0;resetBatch();catalog()};
$('cards').onclick=e=>{const el=e.target.closest('[data-card]');if(el)openCard(el.dataset.card).catch(e=>message(e.message))};
$('pagination').onclick=e=>{if(e.target.dataset.page){page+=Number(e.target.dataset.page);catalog();$('cards').scrollTop=0}};
$('job').onchange=()=>changeJob().catch(e=>message(e.message));$('engine').onchange=()=>load().catch(e=>message(e.message));
$('refresh').onclick=()=>location.reload();
$('export').onclick=()=>task(async()=>{
 const data=sample?{simulation:true,scope,cards:Object.values(sample.details).map(d=>({...d.row,approved:d.state.active}))}:await post('export');
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.download='CodeCards-Semantic.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
});
async function report(show){
 $('studio').hidden=show;$('report').hidden=!show;$('bench').classList.toggle('sel',show);$('work').classList.toggle('sel',!show);message('');
 if(!show)return;
 const rows=sample?sample.rows:(await post('metrics')).rows;
 const score=(ls,k,n)=>ls.filter(x=>x[k]&&x[k]<=n).length;
 const stats=(ls,n)=>score(ls,'base',n)+' → '+score(ls,'enriched',n);
 $('report').innerHTML='<h2>自動擷取的語意線索能改善定位嗎？</h2><p>17 張已知工單 · Tree-sitter Pascal · 同一組修復前快照與原始英文標題。比較 2.3 離線排序和 2.5 附加靜態線索。未啟用模型或人工核准。</p><p>43,577 張程式卡中，33,758 張至少有一筆附加線索。這是線索覆蓋率，不能當作語意正確率。</p>'+
 '<div class="kpis">'+[1,5,20].map(n=>'<div class="box pad"><small>前 '+n+' 名命中 · 共 17 題</small><b>'+stats(rows,n)+'</b></div>').join('')+'</div>'+
 '<div class="warning">前五多命中一題，但第一名與前二十命中減少。保留舊版為預設，2.5 排序供工程師另行比較。這批案例已看過，不能當成新的盲測結果。</div>'+
 '<div class="box"><table><thead><tr><th>工單</th><th>代表方法</th><th>2.3</th><th>2.5</th></tr></thead><tbody>'+rows.map(x=>'<tr><td>'+esc(x.project.split('/')[1])+' #'+x.number+'<br><small>'+esc(x.title)+'</small></td><td>'+esc(x.method)+'</td><td>'+(x.base||(x.target?'—':'缺卡'))+'</td><td class="'+((x.enriched||Infinity)<(x.base||Infinity)?'up':(x.enriched||Infinity)>(x.base||Infinity)?'down':'')+'">'+(x.enriched||(x.target?'—':'缺卡'))+'</td></tr>').join('')+'</tbody></table></div><div class="box pad"><h3>圖書範例 · 模擬核准的效果</h3><p>使用「預約失敗」查詢 PKG_BOOK.RESERVE，原排序與只加靜態線索均排第 2 名。套用範例修訂並模擬核准後升至第 1 名。這是示範查詢，不納入 17 題成績。</p></div><p>「—」表示目標已建卡但未召回。「缺卡」表示沒有符合檔案、方法與行號的卡片。每個快照都會計入方法總數，不代表不同方法的數量。</p>';
}
$('work').onclick=()=>report(false);$('bench').onclick=()=>report(true).catch(e=>message(e.message));
function resetBatch(){
 $('batchPreview').innerHTML='';$('progress').textContent='';
}
$('batchGloss').oninput=$('limit').oninput=resetBatch;
$('stage').onclick=()=>task(async()=>{
 resetBatch();
 if(!cfg.url)throw Error('請先設定地端 LLM 並重新載入。');
 const size=Number($('limit').value);
 if(!Number.isInteger(size)||size<1||size>10)throw Error('請輸入 1 到 10 的整數。');
 const targets=filtered().filter(x=>!x.approved&&!x.draft).slice(0,size);
 const batch=[];const glossary=$('batchGloss').value;
 for(const item of targets){
  const d=await post('get',{cid:item.id,glossary});
  if(!d.state.active&&!d.state.draft)batch.push(d)
 }
 if(!batch.length)throw Error('目前篩選範圍沒有待產生的卡片。');
 $('batchPreview').innerHTML='<p>目的地　'+esc(cfg.model)+'　'+esc(cfg.url)+'</p>'+batch.map(d=>'<details><summary>'+esc(d.row.id+' · '+d.row.name)+'</summary><pre>'+esc(JSON.stringify(d.payload,null,2))+'</pre></details>').join('')+'<p><label><input type="checkbox" id="permission"> 已核對每一張卡片的原始碼片段，允許將上列內容傳給指定地端模型</label></p><button id="submitBatch" class="solid">送出 '+batch.length+' 張</button> <button id="stopBatch" disabled>本張完成後停止</button>';
 $('submitBatch').onclick=async()=>{
  if(pending)return;
  if(!$('permission').checked){message('請先核對批次傳送內容。');return}
  pending=true;message('');let stop=false,done=0,failed=[],updated;
  const nodes=['pick','workspace','stage','limit','batchGloss','submitBatch','permission','bench'];
  nodes.forEach(id=>$(id).inert=true);
  $('stopBatch').disabled=false;$('stopBatch').onclick=()=>{stop=true;$('stopBatch').disabled=true};
  try{
   for(const d of batch){
    if(stop)break;
    $('progress').textContent='處理 '+d.row.name+' · 已完成 '+done+'/'+batch.length;
    try{
     const result=await post('generate',{cid:d.row.id,glossary,key:d.row.key,version:d.state.version,consent:true,fingerprint:d.fingerprint,modelVersion:cfg.version});
     items.find(x=>x.id===d.row.id).draft=true;done++;
     if(d.row.id===cid)updated=result;
    }catch(e){failed.push(d.row.id+' '+e.message);if(failed.length>=2)break}
   }
   if(updated){detail=updated;gloss=glossary;render()}else catalog();
   $('progress').textContent='成功 '+done+' 張，失敗 '+failed.length+' 張，未送出 '+(batch.length-done-failed.length)+' 張。'+failed.join(' / ');
  }finally{nodes.forEach(id=>$(id).inert=false);$('batchPreview').innerHTML='';pending=false}
 };
});
start().catch(e=>message(e.message));

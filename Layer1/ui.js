'use strict';
const $=id=>document.getElementById(id);
const esc=x=>String(x??'').replace(/[&<>"']/g,v=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[v]));
const token=document.querySelector('meta[name=local-token]').content;
const bytes=n=>n>=1048576?(n/1048576).toFixed(1)+' MB':n>=1024?(n/1024).toFixed(1)+' KB':n+' B';
const statusName={done:'已完成',failed:'失敗',running:'分析中'};
const fields={CODE:'程式卡',DATA:'資料卡',ERROR:'錯誤卡',GAP:'解析缺口'};
let jobs=[],current='',selected='',loaded='',cards=[],tab='ALL',evid={},bundle=null,limit=80,cleanId='',timer,submitting=false,seq=0;
const badge=(s,c='')=>`<span class="badge ${c}">${esc(s)}</span>`;
const download=s=>`<a class="primary" href="/api/${s.id}/download">下載 ZIP · ${bytes(s.size)}</a>`;
const cleanup=s=>['kept','warning'].includes(s.work)?`<button class="clean" data-clean="${s.id}">${s.work==='kept'?'清理暫存':'重試清理'}</button>`:'';
const work=s=>({kept:'已保留 '+bytes(s.bytes),cleaned:'暫存已清除',warning:'清理未完成',running:'暫存使用中'}[s.work]);
function error(s=''){$('error').textContent=s;$('error').hidden=!s}
async function api(path,data){
 const r=await fetch('/api/'+path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':token},body:JSON.stringify(data)});
 const v=await r.json();
 if(!r.ok)throw Error(v.error||'讀取失敗');
 return v
}
const pNames={builtin:'CodeCards',ast:'DelphiAST',tree:'Tree-sitter Pascal'};
let multi=false,pEnabled={builtin:true},chosen=['builtin'];
function drawPicker(){
 $('oneP').setAttribute('aria-pressed',String(!multi));$('manyP').setAttribute('aria-pressed',String(multi));
 $('choices').innerHTML=Object.keys(pNames).map(k=>`<label><input type="${multi?'checkbox':'radio'}" name="parserSelect" value="${k}" ${chosen.includes(k)?'checked':''} ${pEnabled[k]?'':'disabled'}><span>${pNames[k]}</span><small>${pEnabled[k]?({builtin:'內建',ast:'FPC',tree:'Pascal'})[k]:'未就緒'}</small></label>`).join('');
 const last=$('mainP').value;
 $('mainWrap').hidden=!multi;
 $('mainP').innerHTML=chosen.map(k=>'<option value="'+k+'">'+pNames[k]+'</option>').join('');
 if(chosen.includes(last))$('mainP').value=last;
 $('pickHint').textContent=multi?(chosen.length<2?'至少選兩套可用的解析器。':'同一個 Commit 各自建卡，ZIP 保留每套結果。'):'只執行選定的 Delphi 方法擷取器。';
 $('start').textContent=multi?'Clone 並比較解析器 →':'Clone 並建立卡片 →';
}
$('choices').onchange=e=>{
 const k=e.target.value;chosen=multi?(e.target.checked?[...chosen,k]:chosen.filter(x=>x!==k)):[k];drawPicker()
};
$('oneP').onclick=()=>{chosen=[$('mainP').value||'builtin'];multi=false;drawPicker()};
$('manyP').onclick=()=>{multi=true;chosen=Object.keys(pNames).filter(k=>pEnabled[k]);drawPicker()};
$('preP').onchange=()=>{const yes=$('preP').checked;$('definesWrap').hidden=!yes;$('flagHint').textContent=yes?'請依實際建置加入站點符號。未列出的 IFDEF 符號視為未定義。':'直接交給各引擎。可能同時列出互斥分支，或使用引擎預設符號。'};
drawPicker();api('parser-options').then(v=>{pEnabled=v;$('nativeInfo').textContent=v.tree&&v.ast?'三套解析器均已就緒。':'外部解析器未就緒，請核對 CPU、作業系統、執行權限或執行許可清單後重新啟動。';if(multi)chosen=Object.keys(pNames).filter(k=>v[k]);drawPicker()}).catch(()=>error('未能檢查解析器，請重新整理。'));
$('tryP').onclick=()=>start(true,false,false,true);
function renderStage(s){
 $('state').className='badge push '+(s?.state||'');$('state').textContent=s?statusName[s.state]:'待執行';
 const text=s?`<h3>${esc(s.system)} · ${esc(s.branch)}</h3><p>${esc(s.fab)} / ${esc(s.environment)} ${s.commit?' · '+esc(s.commit.slice(0,12)):''}</p>`:
 '<h3>準備分析第一個 Repo</h3><p>填入路徑與分支，或用內建範例跑完一次流程。</p>';
 let body=`<div class="target">${text}</div>`;
 if(s?.parsers)body+='<div class="prun">'+(s.parsers.length>1?'比較':'單一')+'　'+s.parsers.map(k=>esc(pNames[k])).join(' · ')+'</div>';
 if(s?.state==='done'&&s.parser_report)body+=`<div class="pready"><b>${s.parsers.length>1?'比較結果':'解析明細'}</b><small>下方卡片採用 ${pNames[s.parsers[0]]}。</small>${s.coverage?'<small>'+['pas','sql'].map(k=>{const t=s.coverage[k];return (k==='pas'?'Delphi':'PL/SQL')+'　'+(s.parsers.length>1?'共同':'')+'未涵蓋 '+t.common+' / '+t.eligible+' 行，未判讀 '+t.unknown+' 檔'}).join('<br>')+'</small>':''}<small>請在報告中核對建卡覆蓋率與原始碼。${s.extensions?.length?' 本次已套用規則 '+s.extensions.map(x=>esc(x.id)).join('、'):''}</small><div class="row"><a class="primary" target="_blank" rel="noopener" href="/parser.html#${s.id}">開啟 Parser 報告 ↗</a><a class="link" href="/gap.html#${s.id}" target="_blank" rel="noopener">LLM 補卡 ↗</a><a class="link" href="/api/${s.id}/offline">離線報告 ↓</a></div></div>`;
 const steps=[['複製分支','僅抓取最新一次提交'],['解析程式碼','辨識 Delphi 方法、PL/SQL 程序與引用'],['產生卡片','建立三種卡片、關聯及來源證據'],['保存結果',s&&!s.auto?'保留 Clone，以便稍後手動清理':'保留 ZIP，移除 Clone 和中間索引']];
 if(s?.state==='done'){
   const c=s.counts||{};if(s.reviewed?.length)body+='<small>已套用 '+s.reviewed.length+' 筆覆核規則 · '+s.reviewed.map(x=>esc(x.id)).join('、')+'</small>';
   body+='<div class="stats">'+['CODE','DATA','ERROR','edges'].map(k=>`<div class="stat"><b>${c[k]||0}</b><small>${fields[k]||'關聯'}</small></div>`).join('')+'</div>';
   body+=`<p class="notice">${esc(s.note)} · ${c.gaps||0} 筆解析缺口 · ${c.flows??'—'} 筆 SQL 追蹤</p>
    <div class="row actions">${download(s)}<a class="primary" target="_blank" rel="noopener" id="openDesk" href="/api/${s.id}/study">開啟卡片工作台 ↗</a><button class="secondary" id="browse">快速檢視 ↓</button></div>
    ${s.schema_version?`<div class="row actions"><a class="link" href="/api/${s.id}/viewer">離線卡片 HTML ↓</a><a class="link" href="/api/${s.id}/layer1">卡片 JSON ↓</a><small>規格 ${esc(s.schema_version)} · 結構驗證通過</small></div>`:''}
    <div class="row target"><div><b>${work(s)}</b><small>${s.work==='cleaned'?'已保留結果與工作紀錄':'只移除這次分析的暫存資料'}</small></div><div class="push">${cleanup(s)}</div></div>
    <small title="${esc(s.commit)}">Commit　${esc(s.commit)}</small>`;
 }else{
   body+='<div class="pipeline">'+steps.map(([a,b],i)=>{
    const step=Math.max(1,s?.step||0);
    const style=!s?'':step>i+1?'ok':step===i+1?(s.state==='failed'?'bad':'busy'):'';
    return `<div class="step ${style}"><b class="dot">${style==='ok'?'✓':style==='bad'?'!':i+1}</b><div><strong>${a}</strong><small>${style==='busy'?esc(s.note):b}</small></div></div>`
   }).join('')+'</div>';
   if(s?.state==='failed')body+=`<div class="warn">${esc(s.note)}<br>${work(s)}　${cleanup(s)}</div>`;
 }
 $('stage').innerHTML=body;
 const n=s?.state==='done'?3:s?.state==='running'?2:$('form').elements.repo.value?1:0;
 document.querySelectorAll('#pipelineGuide button').forEach((el,i)=>el.className=i===n?'current':i<n?'completed':'');
 if($('browse'))$('browse').onclick=()=>$('result').scrollIntoView({behavior:'smooth'});
}
function historyList(){
 $('group').innerHTML='';$('savegroup').hidden=true;
 $('disk').textContent=jobs.length+' 次分析 · 結果 '+bytes(jobs.reduce((a,j)=>a+(j.state==='done'?j.size||0:0),0))+' · 暫存 '+bytes(jobs.reduce((a,j)=>a+j.bytes,0));
 $('history').innerHTML=jobs.map(s=>`<div class="history ${s.id===current?'selected':''}">
 <div><button class="link" data-job="${s.id}">${esc(s.system)} / ${esc(s.branch)}</button><small>${s.parsers?.map(k=>pNames[k]).join(' / ')||''}　${esc(s.started.slice(0,16).replace('T',' '))}</small></div>
 <div>${badge(statusName[s.state],s.state)}<small>${esc(s.commit.slice(0,10))}</small></div>
 <div><small>${s.counts?s.counts.cards+' 張卡片 · '+s.counts.edges+' 條關聯':'—'}</small></div>
 <div><small>${work(s)}</small>${cleanup(s)}</div>
 <div>${s.state==='done'?`<a class="link" target="_blank" rel="noopener" href="/api/${s.id}/study">卡片工作台 ↗</a><br><a class="link" href="/api/${s.id}/download">下載結果</a>${s.parser_report?`<br><a class="link" href="/parser.html#${s.id}" target="_blank" rel="noopener">Parser 報告 ↗</a>`:""}`:''}</div></div>`).join('')||'<div class="empty">尚無分析紀錄。完成後可以在這裡開啟結果或清理暫存。</div>';
}
async function refresh(){
 const req=++seq;clearTimeout(timer);
 try{
  const v=await api('jobs');if(req!==seq)return;if($('error').textContent.startsWith('無法讀取本機資料'))error();
  jobs=v.jobs;$('root').textContent=v.folder;
  const busy=jobs.some(s=>s.state==='running');
  $('health').className=v.git?'push online':'push';
  $('health').textContent=v.git?'本機服務已連線':'請先安裝 Git';
  $('tryP').disabled=$('start').disabled=$('demo').disabled=$('flowDemo').disabled=$('branchDemo').disabled=busy||submitting||!v.git;
  const s=jobs.find(x=>x.id===current)||jobs[0];current=s?.id||'';
  renderStage(s);historyList();
  if(busy)timer=setTimeout(refresh,900);
  if(s?.state!=='done'){$('result').hidden=true;loaded='';return}
  if(current===loaded)return;
  $('result').hidden=true;
  const data=await api(current+'/cards');
  if(req!==seq)return;
  bundle=data;loaded=current;discover();
  flowUI=typeof mountFlows==='function'?mountFlows($('flowPanel'),data,true):null;
  evid=Object.fromEntries(data.evidence.map(e=>[e.id,e]));
  cards=[...data.cards,...data.gap.map((g,i)=>({...g,id:'G'+(i+1),type:'GAP',name:g.reason}))];
  selected='';tab='ALL';limit=80;$('query').value='';$('result').hidden=false;showCards();
 }catch(e){error('無法讀取本機資料。'+e.message);$('health').textContent='請確認服務狀態';timer=setTimeout(refresh,4000)}
}
async function start(demo,flowDemo=false,branchDemo=false,parserDemo=false){
 if(!chosen.length||(multi&&chosen.length<2))return error('比較模式請選兩套以上解析器。');
 const primary=$('mainP').value;
 const parsers=[primary,...chosen.filter(k=>k!==primary)];
 if(submitting)return;
 error();submitting=true;$('tryP').disabled=$('start').disabled=$('demo').disabled=$('flowDemo').disabled=$('branchDemo').disabled=true;
 try{
  const r=await api('start',{...Object.fromEntries(new FormData($('form'))),parserDemo,parsers,preprocess:$('preP').checked,defines:$('definesP').value,patterns:demo?[]:readPatterns(),cards_only:$('onlyCards').checked,auto:$('auto').checked,demo,flowDemo,branchDemo});
  current=r.id;loaded='';if(innerWidth<800)$('stage').scrollIntoView({block:'center'})
 }catch(e){error(e.message)}
 finally{submitting=false;await refresh()}
}
$('form').onsubmit=e=>{e.preventDefault();start(false)};
$('demo').onclick=()=>start(true);
$('flowDemo').onclick=()=>start(true,true);
$('branchDemo').onclick=()=>start(true,false,true);
const where=e=>e?esc(e.path)+' · L'+(e.start_line??e.start)+(e.end_line>e.start_line?'–'+e.end_line:''):'';
let flowUI=null;
function showCards(){
 const q=$('query').value.trim().toLowerCase();
 const found=cards.filter(c=>(tab==='ALL'?c.type!=='GAP':tab===c.type)&&[c.id,c.uid,c.name,c.path,evid[c.evidence_id]?.path,...Object.values(c.fields||{})].join(' ').toLowerCase().includes(q));
 if(!found.some(c=>c.id===selected))selected=found[0]?.id||'';
 $('tabs').innerHTML=Object.entries({ALL:'全部卡片',...fields}).map(([k,v])=>`<button data-tab="${k}" class="${k===tab?'active':''}">${v} ${k==='ALL'?bundle.cards.length:cards.filter(c=>c.type===k).length}</button>`).join('');
 $('items').innerHTML=found.slice(0,limit).map(c=>`<button data-card="${c.id}" class="entry ${c.id===selected?'active':''}">${badge(fields[c.type],c.type)}　${c.id}<b>${esc(c.name)}</b></button>`).join('')+(found.length>limit?'<button class="secondary" id="more">顯示更多</button>':'');
 if($('more'))$('more').onclick=()=>{limit+=80;showCards()};
 const c=found.find(c=>c.id===selected);
 if(!c){$('detail').innerHTML='<p class="empty">沒有符合的卡片</p>';return}
 const e=evid[c.evidence_id];
 const edges=bundle.edge.filter(t=>t.src===c.id||t.dst===c.id);
 let html=badge(fields[c.type],c.type)+`<h3>${esc(c.name)}</h3><small>${where(e||c)}</small>`;
 const lookupKind=c.type==='DATA'?'table':c.fields?.language==='PL/SQL'?'procedure':c.type==='CODE'?'component':'';
 if(lookupKind&&!jobs.find(j=>j.id===current)?.cards_only)html+='<button class="link" data-impact-kind="'+lookupKind+'" data-impact-name="'+esc(c.name)+'">跨系統影響分析 ↗</button>';
 if(c.type==='DATA')html+='<p>目前僅辨識 SQL 使用的名稱，實際 Owner 與物件類別待核對。</p>';
 if(c.type==='ERROR')html+=`<p>Oracle ${esc(c.fields.error_number)} · ${esc(c.fields.guard_raw)}</p>`;
 if(c.uid)html+='<details><summary>卡片識別碼與來源指紋</summary><small>UID　'+esc(c.uid)+'</small><small>比對鍵　'+esc(c.match_key)+'</small><small>檔案 SHA-256　'+esc(e.sha256)+'</small></details>';
 if(e)html+=`<pre>${esc(e.snippet)}</pre>`;
 for(const b of bundle.binding.filter(b=>b.target===c.id))html+=`<div class="rel">畫面入口　${esc(b.event)}<small>${where(evid[b.evidence_id])}</small></div>`;
 for(const t of edges){
   const out=t.src===c.id,other=cards.find(x=>x.id===(out?t.dst:t.src));
   html+=`<div class="rel">${out?'→':'←'} ${esc(t.kind)}　<button class="link" data-follow="${other.id}">${esc(other.name)}</button>　${badge(t.resolution==='STATIC'?'靜態證據':'候選關聯',t.resolution==='STATIC'?'done':'failed')}<small>${where(evid[t.evidence_id])}</small>${sqlInfo(t)}</div>`;
 }
 html+=(flowUI?.related?.[c.id]||[]).map(id=>'<button class="secondary" data-showflow="'+esc(id)+'">追蹤 SQL · '+esc(id)+esc(flowUI.captions[id])+'</button>').join(' ');
 $('detail').innerHTML=html;$('detail').scrollTop=0;
}
$('query').oninput=()=>{limit=80;showCards();$('items').scrollTop=0};
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 const d=b.dataset;
 if(d.impactKind){impactPrefill={kind:d.impactKind,name:d.impactName};$('impactTab').click()}
 if(d.showflow)flowUI?.go?.(d.showflow);
 if(d.job){current=d.job;refresh();document.querySelector('.status').scrollIntoView({block:'start'})}
 if(d.clean){
   cleanId=d.clean;const s=jobs.find(x=>x.id===cleanId);
   $('prompt').textContent=s.system+' / '+s.branch+' · '+s.started.slice(0,16).replace('T',' ')+' · '+bytes(s.bytes);
   $('confirm').showModal()
 }
 if(d.tab){tab=d.tab;limit=80;showCards();$('items').scrollTop=0}
 if(d.card){selected=d.card;showCards()}
 if(d.follow){selected=d.follow;tab='ALL';$('query').value='';limit=Math.max(80,cards.findIndex(c=>c.id===selected)+1);showCards();document.querySelector('.entry.active')?.scrollIntoView({block:'nearest'});$('detail').scrollIntoView({block:'nearest'})}
});
$('cancel').onclick=()=>$('confirm').close();
$('delete').onclick=async()=>{const id=cleanId;$('confirm').close();error();try{await api(id+'/clean',{})}catch(e){error(e.message)}await refresh()};
refresh();

function sqlInfo(t){
 const call=bundle.sql_calls?.find(x=>x.edge_id===t.id);
 const flow=call&&bundle.flows?.find(f=>f.edge_ids?.includes(t.id));
 const guard=flow?.conditions?.length?'<button class="link" data-showflow="'+esc(flow.id)+'">'+esc(flow.conditions.join(' AND '))+' ↗</button><br>':'';
 return call?`<div class="bridge">${guard}<button class="link" data-impact-kind="component" data-impact-name="${esc(call.method)}">${esc(call.method)} ↗</button> → ${esc(call.service)} · 第 ${call.sql_arg} 個參數 · ${esc(call.rule_id)}<code>${esc(call.sql_text)}</code></div>`:''
}
function discover(){
 const found=bundle.pattern_candidates||[];
 $('discover').hidden=!found.length;$('discover').open=!!found.length;
 $('discoverTitle').textContent='待確認的 SQL 呼叫寫法 · '+found.length;
 $('suggest').innerHTML=found.map((v,i)=>`<div class="row"><div><b>${esc(v.call)}</b>　參數 ${v.sql_arg} · ${esc(v.operation)} · ${v.hits} 處<small>${v.examples.map(where).join('、')}</small></div><button class="secondary push" data-suggest="${i}">加入待編輯規則</button></div>`).join('');
}
function readPatterns(){
 return [...document.querySelectorAll('.rule')].map(el=>{
 const value=k=>el.querySelector('[data-field="'+k+'"]').value.trim();
 return {id:value('id'),call:value('call'),sql_arg:Number(value('sql_arg')),mode:value('mode'),service:value('service')}
 })
}
function countRules(){$('rulecount').textContent=$('patterns').children.length+' 筆'}
function addRule(r={}){
 const div=document.createElement('div');div.className='rule';
 const input=(title,key,num=false)=>`<label>${title}<input required data-field="${key}" ${num?'type="number" min="1" max="32"':'maxlength="100"'} value="${esc(r[key]??(num?1:''))}"></label>`;
 div.innerHTML=`<div class="row"><b>SQL 呼叫規則</b><button class="clean push" type="button">移除</button></div><div class="two">${input('規則 ID（含版本）','id')}${input('服務名稱','service')}</div>${input('元件.方法','call')}<div class="two">${input('第幾個參數','sql_arg',true)}<label>允許的 SQL<select data-field="mode"><option value="AUTO">依語句判斷</option><option value="QUERY">限查詢</option><option value="WRITE">限寫入</option></select></label></div>`;
 div.querySelector('select').value=r.mode||'AUTO';
 div.querySelector('button').onclick=()=>{div.remove();countRules()};
 $('patterns').append(div);countRules();
}
$('add').onclick=()=>addRule();
function appendRules(arr){
 if(!Array.isArray(arr)||arr.length>64||!arr.every(r=>r&&['id','call','service','mode'].every(k=>typeof r[k]==='string')&&Number.isInteger(r.sql_arg)&&['AUTO','QUERY','WRITE'].includes(r.mode)))throw Error('請選用規則 JSON 陣列。');
 const existing=new Set(readPatterns().map(v=>v.call.toLowerCase()));
 let n=0;
 for(const r of arr)if(!existing.has(r.call.toLowerCase())){addRule(r);existing.add(r.call.toLowerCase());n++}
 $('rulemessage').textContent='已加入 '+n+' 筆，略過 '+(arr.length-n)+' 筆同名方法。'
}
$('sample').onclick=()=>appendRules([{id:'demo.query.v1',call:'Bridge.Query',sql_arg:2,service:'DemoGateway',mode:'QUERY'},{id:'demo.write.v1',call:'Bridge.ExecSQL',sql_arg:1,service:'DemoGateway',mode:'WRITE'}]);
$('import').onclick=()=>$('file').click();
$('file').onchange=async()=>{
 const file=$('file').files[0];if(!file)return;
 try{if(file.size>16000)throw Error('規則檔案過大。');appendRules(JSON.parse((await file.text()).replace(/^\uFEFF/,'')))}
 catch(e){$('rulemessage').textContent=e.message}finally{$('file').value=''}
};
$('export').onclick=()=>{
 const a=document.createElement('a');a.download='patterns.json';a.href=URL.createObjectURL(new Blob([JSON.stringify(readPatterns(),null,2)],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
};
$('suggest').onclick=e=>{
 const pos=e.target.closest('button')?.dataset.suggest;if(pos===undefined)return;
 const v=bundle.pattern_candidates[pos];
 $('rules').open=true;
 appendRules([{id:v.call+'.v1',call:v.call,sql_arg:v.sql_arg,service:'',mode:v.operation==='SELECT'?'QUERY':'WRITE'}]);
 $('rules').scrollIntoView({block:'center'})
};
$('aggregate').onclick=async()=>{
 try{
  const data=await api('patterns');
  $('group').innerHTML=`<small>每個系統名稱取最近一次成功分析，排除內建範例。共 ${data.systems} 個系統，略過 ${data.skipped} 筆無法讀取的紀錄。僅統計尚未定義規則的呼叫。</small>`+
   (data.candidates.map(c=>`<div class="rel"><b>${esc(c.call)}</b> · 第 ${c.sql_arg} 個參數 · ${esc(c.operation)} · ${c.systems.length} 個系統 · ${c.hits} 次<small>${c.systems.map(s=>esc(s.system)+' × '+s.hits).join('、')}</small></div>`).join('')||'<small>尚無候選。先用個別系統名稱分析不同 Repo，第一次可不填 SQL 規則。</small>');
  $('savegroup').hidden=!data.candidates.length;
  $('savegroup').onclick=()=>{
    const a=document.createElement('a');a.download='pattern-candidates.json';a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
  }
 }catch(e){error(e.message)}
};

$('pipelineGuide').onclick=e=>{
 const k=e.target.closest('button')?.dataset.step;
 if(!k)return;
 if(k==='result'){
  if($('openDesk'))$('openDesk').click();else error('請先完成 Git 掃描，或使用「看卡片範例」體驗核對流程。');
  return
 }
 $(k).scrollIntoView({block:'center'});
 if(k==='form')$('form').elements.repo.focus();
 if(k==='picker')$('oneP').focus()
};
$('form').elements.repo.addEventListener('input',()=>{
 document.querySelectorAll('#pipelineGuide button').forEach((el,i)=>el.className=i===($('form').elements.repo.value?1:0)?'current':'')
});

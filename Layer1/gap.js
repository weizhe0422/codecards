'use strict';
const $=id=>document.getElementById(id),esc=x=>String(x??'').replace(/[&<>"']/g,v=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[v]));
const token=document.querySelector('[name=local-token]').content;
let settings,doc,job,active='',dirty=false,busy=false,stop=false,limit=50;
const states={new:'未分析',pending:'待核對',accepted:'已採納',rejected:'已退回'};
const status=r=>r.answer?.review||'new';
const msg=(s='',bad=false)=>{$('msg').textContent=s;$('msg').className=bad?'bad':''};
async function api(action,data={}){
 const res=await fetch('/api/gap',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':token},body:JSON.stringify({action,...data})});
 const v=await res.json();if(!res.ok)throw Error(v.error||'服務失敗');return v
}
async function task(fn){
 if(busy)return;
 busy=true;msg();lock();
 try{await fn()}catch(e){msg(e.message,true)}finally{busy=false;$('stop').hidden=true;lock()}
}
function lock(){
 document.querySelectorAll('button:not(#stop),input,select').forEach(el=>el.disabled=busy);
 if(!busy&&doc){
  $('batch').disabled=!filtered().some(r=>!r.answer);
  $('fixtures').disabled=!doc.rows.some(r=>status(r)==='accepted');
  $('approved').disabled=!doc.rows.some(r=>status(r)==='accepted'&&r.answer.cards.length)
 }
}
const authName=mode=>mode==='api-key'?'api-key':'Bearer';
function credentials(){
 const apiKey=$('auth').value==='api-key';
 $('keyLabel').textContent=apiKey?'API Key':'Bearer Token';
 $('key').placeholder=apiKey?'只填金鑰，不含 api-key 標頭':'只填 Token，不含 Bearer';
 $('authInfo').textContent='有填金鑰時只傳送 '+(apiKey?'api-key: ••••••••':'Authorization: Bearer ••••••••')+'。重啟後需重新輸入。';
}
function profile(v){
 settings={...settings,...v};
 for(const k of ['model','url','ca','timeout'])$(k).value=v.config[k];
 $('auth').value=v.config.auth||'bearer';credentials();
 $('key').value='';$('keep').checked=true;$('keepLabel').hidden=!v.hasKey;$('http').checked=v.config.http;
 $('dest').textContent=v.config.model?v.config.model+'　·　'+v.config.url+'　·　'+authName(v.config.auth)+(v.hasKey?'　·　含金鑰':'　·　無金鑰'):'尚未設定';
 dirty=false
}
$('cfg').oninput=e=>{
 dirty=true;
 if(['auth','url','ca','http'].includes(e.target.id)){
  $('key').value='';$('keep').checked=false;$('keepLabel').hidden=true;
  credentials();
  $('dest').textContent='連線條件已變更，需要驗證時請重新輸入金鑰';
 }else $('dest').textContent='設定有變更，請儲存後再分析';
};
async function configure(test){
 const o={version:settings.version,auth:$('auth').value,http:$('http').checked,keep:$('keep').checked,timeout:Number($('timeout').value)};
 for(const k of ['model','url','ca','key'])o[k]=$(k).value.trim();
 profile(await api('configure',o));
 if(test){msg('已儲存，測試中…');await api('test',{version:settings.version})}
 msg(test?'已接通模型，JSON 格式測試通過。':'已儲存設定。')
}
$('test').onclick=()=>task(()=>configure(true));$('apply').onclick=()=>task(()=>configure(false));
async function init(){
 const v=await api('settings');profile(v);$('setup').open=!v.config.url||!v.hasKey;
 $('job').innerHTML=v.jobs.map(s=>'<option value="'+esc(s.id)+'">'+esc(s.title)+'</option>').join('');
 if(v.jobs.some(s=>s.id===location.hash.slice(1)))$('job').value=location.hash.slice(1);
 await load()
}
async function load(){
 job=$('job').value;doc=null;active='';$('workspace').hidden=true;$('scope').textContent='';
 if(!job){$('scope').textContent='請先在 Git 分析完成一次掃描，再重新載入。';return}
 location.hash=job;
 $('search').value=$('state').value='';limit=50;
 await refresh();tab(false);
}
async function refresh(){
 doc=await api('report',{job});
 const s=doc.scope;
 $('scope').textContent=s.commit+'　·　'+s.parsers.join(' / ')+(s.parsers.length===1?'　·　單套模式，僅檢查該套未涵蓋區域':'　·　僅列所選解析器的共同缺口')+'　·　每段最多 50 行';
 $('workspace').hidden=false;render()
}
$('reload').onclick=()=>{if(!dirty||confirm('捨棄尚未儲存的設定？'))task(init)};
$('job').onchange=()=>task(load);
function filtered(){
 const q=$('search').value.trim().toLowerCase(),state=$('state').value;
 return doc.rows.filter(r=>(!state||status(r)===state)&&(!q||(r.path+' '+r.snippet).toLowerCase().includes(q)))
}
function tab(groups){
 $('groups').hidden=!groups;$('caseview').hidden=groups;
 $('all').setAttribute('aria-pressed',!groups);$('patterns').setAttribute('aria-pressed',groups)
}
$('all').onclick=()=>tab(false);$('patterns').onclick=()=>tab(true);
function render(){
 const rows=doc.rows,found=filtered(),count=s=>rows.filter(r=>status(r)===s).length;
 const n=rows.filter(r=>r.answer&&status(r)!=='rejected').reduce((sum,r)=>sum+r.answer.cards.length,0);
 $('numbers').innerHTML=[['缺口片段',rows.length],['尚未分析',count('new')],['待核對片段',count('pending')],['候選卡片（含採納）',n]].map(([k,v])=>'<div><small>'+k+'</small><b>'+v+'</b></div>').join('');
 if(!found.some(r=>r.id===active))active=found[0]?.id;
 $('list').innerHTML=found.slice(0,limit).map(r=>'<button data-id="'+r.id+'" aria-pressed="'+(r.id===active)+'">'+esc(r.path)+'<small>L'+r.start+'–'+r.end+'　·　'+states[status(r)]+'</small></button>').join('')+(found.length>limit?'<button id="more">顯示更多</button>':'');
 const r=found.find(r=>r.id===active);
 $('case').innerHTML=r?show(r):'<p>'+(rows.length?'這個篩選條件沒有資料。':'沒有共同未涵蓋區段。請回 Parser 報告檢查未判讀檔案及其他線索。')+'</p>';
 $('groups').innerHTML='<p>依語言與原因歸類，排除已退回結果。跨檔重現仍需用正反例驗證，樣本不足時列為個案。</p>'+doc.patterns.map(g=>
  '<div class="draft"><h3>'+esc(g.language)+'　·　'+esc(settings.causes[g.cause])+'　'+(g.files>1?'跨檔候選':'個案')+'</h3><small>'+g.count+' 段　'+g.files+' 個檔案　採納 '+g.accepted+' 段</small>'+
  (g.shared?.length?'<p>重複語法　'+g.shared.map(t=>esc(t)).join('、')+'</p>':'')+
  g.examples.map(x=>'<div class="card"><button data-go="'+x.id+'">'+esc(x.path)+' L'+x.line+' ↗</button>　<code>'+esc(x.anchor)+'</code><p><b>改善建議　</b>'+esc(x.rule)+'</p><p><b>回歸測試　</b>'+esc(x.test)+'</p></div>').join('')+'</div>').join('')||'';
 if(!doc.patterns.length)$('groups').innerHTML='<p>目前沒有可歸納的分析結果。</p>';
 lock()
}
function show(r){
 const a=r.answer;
 const focus=r.snippet.split('\n').map((line,i)=>({line:r.start+i,text:line}));
 const preview={language:r.language,before:r.before||[],focus,after:r.after||[]};
 return '<h3>'+esc(r.path)+'　L'+r.start+'–'+r.end+'</h3><pre>'+focus.map(v=>'<i>'+v.line+'</i>'+esc(v.text)).join('\n')+'</pre>'+
 '<details><summary>檢視送出內容與提示詞</summary><pre>'+esc(JSON.stringify(preview,null,2))+'</pre><pre>'+esc(settings.prompt)+'</pre></details>'+
 (!a||a.review==='pending'?'<button id="analyze">'+(a?'重新分析並取代草稿':'分析本段並產生草稿')+'</button>':'')+
 (a?'<div class="draft"><h3>'+esc(settings.causes[a.cause])+'　·　'+states[a.review]+'</h3><small>'+esc(a.model)+'　·　'+esc(a.host)+'　·　'+esc(a.generated.slice(0,19))+'</small><p>'+esc(a.reason)+'</p><b>原文依據　</b><code>'+esc(a.anchor)+'</code>'+
 (a.cards.map(c=>'<div class="card"><b>'+esc(c.type)+'　'+esc(c.name)+'</b>　L'+c.evidence.start_line+'–'+c.evidence.end_line+'<p>'+esc(c.summary)+'</p></div>').join('')||'<p class="hint">此段僅提供原因，未產生卡片。</p>')+
 '<p><b>改善建議　</b>'+esc(a.rule)+'</p><p><b>回歸測試　</b>'+esc(a.test)+'</p><div class="row">'+
 (a.review==='pending'?'<button data-choice="accepted" id="accept">採納本段結果</button><button data-choice="rejected">退回</button>':'<button data-choice="pending">改回待核對</button>')+'</div></div>':'')
}
$('list').onclick=e=>{if(e.target.id==='more')limit+=50;else active=e.target.closest('button')?.dataset.id;render()};
$('groups').onclick=e=>{if(e.target.dataset.go){active=e.target.dataset.go;$('state').value=$('search').value='';limit=Math.max(50,doc.rows.findIndex(r=>r.id===active)+1);render();tab(false)}};
$('search').oninput=$('state').onchange=()=>{limit=50;render()};
async function run(rows){
 if(dirty||!settings.config.url){$('setup').open=true;throw Error('請先儲存並確認模型設定。')}
 if(!rows.length||!confirm('即將逐段送出 '+rows.length+' 段原始碼及各前後最多 3 行（含可能的註解、字串與敏感資訊）。\n目的地 '+settings.config.url+'\n模型 '+settings.config.model+'\n只會產生待核對的草稿。確定送出？'))return;
 stop=false;$('stop').hidden=rows.length===1;
 let n=0;
 try{
  for(const r of rows){
   if(stop)break;
   msg('分析 '+(n+1)+' / '+rows.length+'　'+r.path+' L'+r.start);
   await api('analyze',{job,id:r.id,revision:r.answer?.revision,version:settings.version});n++
  }
 }catch(e){throw Error('完成 '+n+' 段後停止。'+e.message)}
 finally{await refresh()}
 msg('完成 '+n+' / '+rows.length+' 段。'+(stop?'已停止，先前結果保留。':'請對照原文核對。'))
}
$('case').onclick=e=>{
 const r=doc.rows.find(r=>r.id===active);
 if(e.target.id==='analyze')task(()=>run([r]));
 if(e.target.dataset.choice)task(async()=>{await api('review',{job,id:r.id,revision:r.answer.revision,decision:e.target.dataset.choice});await refresh();msg('核對結果已儲存。')})
};
$('batch').onclick=()=>task(()=>run(filtered().filter(r=>!r.answer)));
$('stop').onclick=()=>{stop=true;msg('本段完成後停止。')};
function download(file,name){
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(file,null,2)],{type:'application/json'}));
 a.download=name+doc.scope.commit.slice(0,10)+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
$('fixtures').onclick=()=>{
 const cases=doc.rows.filter(r=>status(r)==='accepted').map(r=>({
  language:r.language,path:r.path,blob:r.blob,start:r.start,end:r.end,before:r.before||[],snippet:r.snippet,after:r.after||[],
  cause:r.answer.cause,anchor:r.answer.anchor,rule:r.answer.rule,test:r.answer.test,
  proposed_cards:r.answer.cards.map(c=>({type:c.type,name:c.name,start:c.evidence.start_line,end:c.evidence.end_line}))
 }));
 download({format:'CodeCards.GapFixtures.1',scope:doc.scope,cases},'GapFixtures-')
};
function save(accepted){
 const file=accepted?{format:'CodeCards.GapCards.1',scope:doc.scope,cards:doc.rows.filter(r=>status(r)==='accepted').flatMap(r=>r.answer.cards.map(c=>({...c,model:r.answer.model,reviewed:r.answer.reviewed,source:'llm_reviewed',gap:r.id})))}:doc;
 download(file,accepted?'GapCards-':'GapReview-')
}
$('export').onclick=()=>save(false);$('approved').onclick=()=>save(true);
task(init)

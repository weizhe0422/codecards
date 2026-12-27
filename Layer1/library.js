'use strict';
const $=id=>document.getElementById(id),esc=x=>String(x??'').replace(/[&<>"']/g,v=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[v]));
const token=document.querySelector('[name=local-token]').content;
const statuses={draft:'待測試',manual:'人工建議',testing:'測試中',failed:'未通過',passed:'待核准',active:'啟用中',paused:'已停用',rejected:'已退回'};
const actions={proposed:'提出',testing:'開始回歸',failed:'回歸未通過',passed:'回歸通過',approve:'核准',pause:'停用',reject:'退回',interrupted:'中斷'};
let data,pool=[],current,waiting=false,timer,selected=new Set(),version;
const msg=(s='',bad=false)=>{$('msg').textContent=s;$('msg').className=bad?'bad':''};
async function api(action,params={}){
 const res=await fetch('/api/library',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':token},body:JSON.stringify({action,...params})});
 const v=await res.json();if(!res.ok)throw Error(v.error||'讀取失敗');return v
}
async function task(fn){
 if(waiting)return;
 waiting=true;msg();document.querySelectorAll('main button,main input[type=checkbox]').forEach(b=>b.disabled=true);
 try{await fn()}catch(e){msg(e.message,true)}
 finally{waiting=false;document.querySelectorAll('main button, main input[type=checkbox]').forEach(b=>b.disabled=false)}
}
function tab(name){
 for(const [k,id] of [['discover','sources'],['rules','workspace'],['audit','history']]){
  $(k).setAttribute('aria-pressed',k===name);$(id).hidden=k!==name
 }
}
for(const k of ['discover','rules','audit'])$(k).onclick=()=>tab(k);
function table(head,rows){
 return '<div class="scroll"><table><tr>'+head.map(x=>'<th>'+esc(x)+'</th>').join('')+'</tr>'+rows.map(arr=>'<tr>'+arr.map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>').join('')+'</table></div>'
}
function code(t){return '<pre>'+esc(t)+'</pre>'}
const btn=(name,key)=>'<button data-action="'+key+'">'+name+'</button>';
const ratio=(n,d)=>d?n+' / '+d+'　'+(100*n/d).toFixed(1)+'%':'—';
function examples(rows){
 return '<details><summary>核對原始碼 · '+rows.length+' 個樣本</summary>'+rows.map(v=>'<p>'+esc(v.system)+'　'+esc(v.path)+'　L'+v.start+'–'+v.end+'</p>'+code(v.snippet)).join('')+'</details>'
}
function reset(){
 pool=[];$('samples').innerHTML='';$('count').textContent='選取 '+selected.size+' 個快照'
}
$('runs').onchange=e=>{if(e.target.checked)selected.add(e.target.value);else selected.delete(e.target.value);reset()};
function runs(){
 $('runs').innerHTML=data.scans.map(s=>'<label><input type="checkbox" value="'+s.id+'" '+(selected.has(s.id)?'checked':'')+'><div><b>'+esc(s.system)+'</b>　'+esc(s.branch)+'<small>'+esc(s.commit.slice(0,10))+'　·　'+esc(s.started.slice(0,16))+'　·　'+esc(s.parsers.join(' / '))+'　·　'+esc(s.defines.join(', '))+'</small></div><span>未涵蓋 '+(s.coverage.pas.common+s.coverage.sql.common)+' 行</span></label>').join('')||'<p class="warning">請先回 Git 分析，分別掃描兩個 Repo，或使用練習模式建立兩個範例。</p>';
 const c=data.model.config;
 $('model').textContent=c.url?'模型　'+c.model+'　·　'+c.url:'尚未設定模型，可先用本機規則草稿驗證流程。'
}
function render(){
 const rules=[...data.rules].reverse();
 if(!rules.some(r=>r.id===current))current=rules[0]?.id;
 $('list').innerHTML=rules.map(r=>'<button data-id="'+r.id+'" aria-pressed="'+(r.id===current)+'"><small>'+esc(r.id)+' · '+statuses[r.state]+'</small><b>'+esc(r.plan.title)+'</b><small>'+r.scope.length+' 個 Repo　·　'+r.examples.length+' 個樣本</small></button>').join('');
 const r=rules.find(r=>r.id===current);
 $('detail').innerHTML=r?detail(r):'<p>尚無規則，先從跨 Repo 歸納建立草稿。</p>';
 $('history').innerHTML='<h2>異動紀錄</h2>'+table(['時間','規則','操作','記錄人'],[...data.history].reverse().map(h=>[h.time.slice(0,19),h.id,actions[h.action],h.actor]));
 $('progress').hidden=!data.progress;
 if(data.progress){const p=data.progress;$('progress').textContent=p.id+'　'+p.system+'　建卡 '+p.step+' / '+p.total+' · '+(p.step%2?'現行規則':'加入草稿')}
}
function detail(r){
 const s=r.spec,p=r.plan;
 let text='<h2>'+esc(p.title)+' <span class="pill '+(r.state==='active'?'ok':'warn')+'">'+statuses[r.state]+'</span></h2><small>'+esc(r.id)+'　·　'+esc(r.model||'本機詞序比對')+'　·　'+esc(s.language)+'　·　'+esc(s.family)+'</small>'+
 '<p>'+esc(p.reason)+'</p>'+(s.shape.length?'<code>'+esc(s.shape.map((x,i)=>new Map(s.fixed).get(i)??x).join(' '))+'</code>':'')+
 '<p><b>應排除　</b>'+esc(p.exclude)+'</p><p><b>回歸案例　</b>'+esc(p.test)+'</p>'+
 '<details><summary>套用範圍與固定 Commit</summary>'+table(['系統','Commit','編譯符號','Parser'],r.jobs.map((id,i)=>{let v=data.scans.find(s=>s.id===id);return [v?.system,v?.commit,r.scope[i].defines.join(','),r.scope[i].parsers.join(',')]}))+'</details>'+
 examples(r.examples);
 if(r.error)text+='<p class="warning">'+esc(r.error)+'</p>';
 if(r.report?.length){
  const n=k=>r.report.reduce((sum,v)=>sum+v[k],0),total=n('eligible');
  text+='<div class="metric"><small>已完成 Repo 的聯集覆蓋率　·　'+(s.language==='Delphi'?'Delphi':'PL/SQL')+'　·　未判讀 '+n('unknown')+' 檔</small><b>'+ratio(n('before'),total)+' → '+ratio(n('after'),total)+'</b><br>新增涵蓋 '+(n('after')-n('before'))+' 行</div>';
  text+=table(['Repo','加入前','加入後','正例','反例'],r.report.map(v=>[v.system,ratio(v.before,v.eligible),ratio(v.after,v.eligible),v.expected,v.negatives]));
  for(const v of r.report){
   const hits=v.metrics.flatMap(m=>m.hits.map(x=>[m.parser,x.path,x.name,x.start+'–'+x.end]));
   text+='<details><summary>'+esc(v.system)+'　'+esc(v.commit.slice(0,10))+' · 各 Parser 與命中位置</summary>'+table(['Parser','原涵蓋行','新涵蓋行','新增卡','遺失卡','其他命中'],v.metrics.map(m=>[m.parser,m.before,m.after,m.added,m.lost,m.extra]))+table(['Parser','來源','名稱','行號'],hits)+'</details>';
   const extra=new Map(v.metrics.flatMap(m=>m.hits.filter(x=>x.extra).map(x=>[x.path+' L'+x.start+'–'+x.end,x.snippet])));
   if(extra.size)text+='<details><summary>正例之外的命中 · '+extra.size+' 段（每段最多 2,400 字元）</summary>'+[...extra].map(([k,s])=>'<p>'+esc(k)+'</p>'+code(s)).join('')+'</details>';
   if(v.reasons.length)text+='<p class="warning">'+esc(v.reasons.join('、'))+'</p>'
  }
  if(!n('negatives'))text+='<p class="warning">本批沒有已標註的反例。通過表示已符合結構與覆蓋率檢查，請再抽查誤判。</p>';
 }
 if(r.state==='active')text+='<p>由 '+esc(r.actor)+' 核准，適用於範圍內的下一次掃描。</p>';
 let ops='';
 if(['draft','failed','passed','paused'].includes(r.state))ops+=btn('執行回歸','test');
 if(r.state==='passed')ops+=btn('核准並啟用','approve');
 if(r.state==='active')ops+=btn('停用','pause');
 if(!['active','testing','rejected'].includes(r.state))ops+=btn('退回','reject');
 return text+'<div class="row">'+ops+'</div>'
}
$('list').onclick=e=>{const id=e.target.closest('button')?.dataset.id;if(id){current=id;render()}};
async function load(full=false){
 clearTimeout(timer);const next=await api('list');
 if(full||next.model.version!==version){version=next.model.version;data=next;runs();reset()}else data=next;
 render();
 if(data.progress||data.rules.some(r=>r.state==='testing'))timer=setTimeout(poll,1000)
}
function poll(){if(waiting){timer=setTimeout(poll,1000);return}task(()=>load())}
$('refresh').onclick=()=>task(()=>load(true));
$('detail').onclick=e=>{
 const action=e.target.dataset.action;if(!action)return;
 task(async()=>{
  const r=data.rules.find(r=>r.id===current),actor=$('actor').value.trim();
  if(action!=='test'&&!actor)throw Error('請填寫工程師姓名或帳號。');
  if(action==='approve'&&!confirm('確認已核對原始碼、各 Repo 的回歸結果與額外命中？核准後將自動套用至範圍內的後續掃描。'))return;
  if(action==='pause'&&!confirm('確認停用此規則？下一次 Git 掃描將移除此規則。'))return;
  await api(action,{actor,id:r.id,revision:r.revision,confirm:true});await load();
  if(action!=='test')msg('已記錄操作。')
 })
};
function proposal(g,i,direct){
 const title=direct?'自由歸納 · '+g.payload.length+' 段原文':esc(g.spec.language)+' · '+esc(g.spec.family);
 return '<div class="box"><h3>'+title+'</h3>'+(direct?'':'<code>'+esc(g.spec.shape.join(' '))+'</code>')+examples(g.samples)+
 '<details><summary>檢視 LLM 輸入</summary>'+code(g.prompt||data.prompt)+code(JSON.stringify(g.payload,null,2))+'</details><div class="row"><button data-model="'+i+'">送地端 LLM 歸納</button>'+
 (direct?(g.more?'<button data-next="'+g.next+'">下一批 →</button>':''):'<button data-local="'+i+'">建立本機草稿</button>')+'</div></div>'
}
async function packet(offset){
 const g=await api('packet',{jobs:[...selected],offset});
 pool=[g];$('samples').innerHTML='<p>本批從第 '+(offset+1)+' 筆開始，共 '+g.total+' 段待選。每次由模型找出一組共同語法。</p>'+proposal(g,0,true)
}
$('packet').onclick=()=>task(()=>packet(0));
$('preview').onclick=()=>task(async()=>{
 reset();const r=await api('preview',{jobs:[...selected]});pool=r.groups;
 $('samples').innerHTML='<p>找到 '+pool.length+' 種跨 Repo 結構。另有 '+r.unsupported+' 段無法直接辨識，可改用自由歸納。</p>'+pool.map((g,i)=>proposal(g,i,false)).join('')
});
$('samples').onclick=e=>{
 const d=e.target.dataset;
 if(d.next!==undefined)return task(()=>packet(Number(d.next)));
 if(d.local===undefined&&d.model===undefined)return;
 task(async()=>{
  const g=pool[d.local??d.model],local=d.local!==undefined;
  if(!local){
   if(!data.model.config.url)throw Error('請先完成地端 LLM 設定，再按重新載入。');
   if(!confirm('送出 '+(Array.isArray(g.payload)?g.payload:g.payload.samples).length+' 份程式片段至 '+data.model.config.url+'？原文可能包含敏感資訊。'))return
  }
  msg('正在歸納…');
  const r=await api('propose',{jobs:[...selected],version,local,token:g.token,offset:g.offset});
  current=r.id;await load();tab('rules');msg('已建立 '+statuses[r.state]+'。')
 })
};
$('save').onclick=()=>{
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({rules:data.rules,history:data.history},null,2)],{type:'application/json'}));
 a.download='Parser-Patterns.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
};
tab('discover');task(()=>load(true))

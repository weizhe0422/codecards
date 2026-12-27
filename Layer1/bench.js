'use strict';
const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[<>&"']/g,x=>({'<':'&lt;','>':'&gt;','&':'&amp;',"'":'&#39;','"':'&quot;'}[x]));
const all=JSON.parse($('data').textContent),names={tree:'Tree-sitter Pascal',ast:'DelphiAST',builtin:'自製 Parser'},engines=Object.keys(all[0].results);
const token=document.querySelector('[name=local-token]').content;
const repo='https://github.com/HeidiSQL/HeidiSQL/';
let key=all[0].id,view='truth',choice=0,team=[],jobs=[];
const engine=()=>$('engine').value,query=()=>$('query').value,result=c=>c.results[engine()],hit=r=>r[query()].rank&&r[query()].rank<=5;
const state=r=>!r.lineVerified?'missing':hit(r)?'hit':'low';
const label=r=>state(r)==='missing'?'未涵蓋修復行':r[query()].rank?'第 '+r[query()].rank+' 名':'未命中詞彙';
const badge=r=>'<span class="pill '+state(r)+'">'+label(r)+'</span>';
const fileLink=(href,text)=>'<a href="'+esc(href)+'" target="_blank" rel="noopener">'+esc(text)+' ↗</a>';
function block(x){
 if(!x)return '<p class="none">這套解析器沒有產生同時符合路徑、行號與方法的程式卡。可切換解析器，或查閱實際修復差異。</p>';
 return '<div class="snippet"><div class="file"><b>'+esc(x.id)+'　'+esc(x.name)+'</b><span>'+esc(x.path)+' · L'+x.start+'–'+x.end+'</span></div><pre>'+x.snippet.split('\n').map((l,i)=>'<span class="'+(i+x.first===x.focus?'focus':'')+'"><i>'+(i+x.first)+'</i>'+esc(l)+'</span>').join('')+'</pre></div>'
}
function candidates(arr){
 return arr.length?arr.map((x,i)=>'<button class="candidate '+(x.correct?'good':'')+'" data-index="'+i+'" aria-pressed="'+(choice===i&&view==='rank')+'"><span class="no">#'+(i+1)+'</span><b>'+esc(x.name)+'</b>'+(x.correct?'<span class="pill hit">修復方法</span>':'')+'<small>'+esc(x.path.split('/').pop())+' · '+x.start+'</small></button>').join(''):'<p class="none">沒有相符詞彙。</p>'
}
function render(){
 const rows=all.map(result),m=rows.length;
 const stats=[['實測工單',m,'張'],['已核對修復行',rows.filter(x=>x.lineVerified).length,'/ '+m],['前五名命中',rows.filter(x=>hit(x)).length,'/ '+m],['有卡但未進前五',rows.filter(x=>state(x)==='low').length,'張']];
 $('metrics').innerHTML=stats.map(([t,x,b],i)=>'<div class="'+(i===2?'accent':'')+'">'+t+'<br><strong>'+x+' <small>'+b+'</small></strong></div>').join('');
 const visible=all.filter(x=>$('filter').value==='all'||state(result(x))===$('filter').value);
 if(!visible.some(c=>c.id===key))key=visible[0]?.id;
 $('list').innerHTML=visible.map(c=>'<button class="item" data-id="'+c.id+'" aria-pressed="'+(key===c.id)+'"><div class="flex"><strong>#'+c.id+'</strong><small>'+esc(c.category)+'</small><div class="grow"></div>'+badge(result(c))+'</div><b>'+esc(c.zh)+'</b></button>').join('')||'<p class="none">目前沒有這類工單。</p>';
 const c=visible.find(x=>x.id===key);
 if(!c){$('detail').innerHTML='<p class="none">請切換清單篩選條件。</p>';return}
 const r=result(c),q=r[query()],top=q.top[0],selected=q.top[choice];
 const code=view==='truth'?block(r.target):view==='rank'?block(selected)+'<p class="muted">底色標示候選方法內匹配詞較多的一行。關鍵詞　'+esc(selected?.terms.join(' · '))+'</p>':'<pre>'+c.patch.split('\n').map(l=>'<span class="'+(l.startsWith('+')?'plus':l.startsWith('-')?'minus':'')+'">'+esc(l)+'</span>').join('')+'</pre>';
 const links=fileLink(repo+'issues/'+c.id,'工單')+' '+fileLink(repo+'blob/'+c.revision+'/'+c.path+'#L'+c.line,'原始碼')+' '+fileLink(repo+'commit/'+c.fix,'修復提交');
 $('detail').innerHTML='<div class="flex"><span class="over">HEIDISQL　#'+c.id+'</span>'+badge(r)+'<span class="links">'+links+'</span></div><h2 class="caseTitle">'+esc(c.zh)+'</h2><p class="ticketText">'+esc(c.title)+'</p>'+
 (query()==='detail'?'<p class="sub">補充線索　'+esc(c.keywords)+'</p>':'')+
 '<div class="muted">修復前 '+c.revision.slice(0,8)+'　·　'+c.pas+' 個 PAS 檔　·　'+r.count.toLocaleString('en-US')+' 張程式卡　·　'+q.total+' 個相符方法</div>'+
 '<div class="result"><div class="over">維護者修改的位置　·　'+esc(c.path)+'　L'+c.line+'</div><b>'+esc(c.method)+'</b><p>'+esc(c.explanation)+'</p><small>'+(r.lineVerified?'已核對修復前的方法、行號與修改前文字。':'此解析器未涵蓋修復行。')+'　搜尋第一名　'+esc(top?.name||'無')+'</small></div>'+
 '<div class="tabs">'+[['truth','修復前原始碼'],['rank','搜尋候選'],['patch','提交差異']].map(([v,n])=>'<button data-tab="'+v+'" aria-pressed="'+(view===v)+'">'+n+'</button>').join('')+'</div>'+
 (view==='rank'?candidates(q.top):'')+code+
 '<div class="divider"></div><h3>同一張工單，切換解析器</h3><div class="sc"><table><thead><tr><th>解析器</th><th>修復行</th><th>標題排名</th><th>加入線索</th></tr></thead><tbody>'+engines.map(k=>{const x=c.results[k],f=v=>v.rank||'—';return '<tr><td>'+esc(names[k])+'</td><td>'+(x.lineVerified?'已核對':'未涵蓋')+'</td><td>'+f(x.title)+'</td><td>'+f(x.detail)+'</td></tr>'}).join('')+'</tbody></table></div><small>— 表示修復方法沒有出現在相符清單。排名只計算程式卡。修復差異只用來核對答案。</small>';
}
function reset(){view='truth';choice=0;render()}
$('engine').innerHTML=engines.map(k=>'<option value="'+k+'">'+esc(names[k])+'</option>').join('');
for(const i of ['engine','query','filter'])$(i).onchange=reset;
$('list').onclick=e=>{const b=e.target.closest('[data-id]');if(!b)return;key=b.dataset.id;reset();if(innerWidth<970)$('detail').scrollIntoView({block:'start'})};
$('detail').onclick=e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.tab){view=b.dataset.tab;choice=0}else if(b.dataset.index!==undefined){choice=+b.dataset.index;view='rank'}const scroll=$('list').scrollLeft;render();$('list').scrollLeft=scroll};
function save(name,doc){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(doc,null,2)],{type:'application/json'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)}
$('save').onclick=()=>save('IssueBench-results.json',all);
if(token){
 $('mine').hidden=false;
 $('mine').onclick=async()=>{
  $('personal').hidden=false;$('job').innerHTML='';
  try{jobs=(await (await fetch('/api/jobs')).json()).jobs.filter(j=>j.state==='done'&&j.commit&&j.schema_version);
  $('job').innerHTML=jobs.map((j,i)=>'<option value="'+i+'">'+esc(j.system+' / '+j.branch+' / '+j.commit.slice(0,10))+'</option>').join('')||'<option value="">請先從首頁完成一次 Git 建卡</option>';
  $('go').disabled=!jobs.length}catch{$('custom').textContent='無法載入本機工作。'}
 };
 $('close').onclick=()=>$('personal').hidden=true;
 $('try').onsubmit=async e=>{
  e.preventDefault();const j=jobs[+$('job').value];if(!j)return;
  const o={job:j.id,revision:j.commit,id:$('ticket').value,title:$('title').value,keywords:$('keywords').value,path:$('path').value,line:+$('line').value,method:$('method').value};
  $('go').disabled=true;$('custom').textContent='比對中…';
  try{
   const res=await fetch('/api/bench',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':token},body:JSON.stringify(o)}),a=await res.json();
   if(!res.ok)throw Error(a.error||'讀取失敗');
   const r=a.result;team.push(a);
   $('custom').innerHTML='<div class="result"><strong>'+esc(a.id)+'　標題排名 '+(r.title.rank||'—')+'　加入線索 '+(r.detail.rank||'—')+'</strong><p>目標方法　'+esc(r.target?.name||'未建卡或目標不符')+'</p><p>前五名　'+esc(r.title.top.map(x=>x.name).join('、')||'沒有相符詞彙')+'</p>'+block(r.target)+'<button id="exportTeam">匯出本頁 '+team.length+' 筆結果</button> <button id="exportSuite">匯出重跑清單</button> <button id="exportCards">下載本次卡片快照</button> <button id="clearTeam">清除暫存</button><p>匯出結果含原始碼。重跑清單需搭配對應的 layer1.json，每個快照下載一次，保留指紋檔名。重新整理會清除暫存。</p></div>';
   $('exportTeam').onclick=()=>save('team-results.json',team);
   $('exportSuite').onclick=()=>save('suite.json',team.map(({result,...x})=>({...x,layer1:result.snapshot+'.json',max_rank:5,snapshot:result.snapshot})));
   $('exportCards').onclick=async()=>{
    try{const rr=await fetch('/api/'+j.id+'/layer1');if(!rr.ok)throw Error();const cards=await rr.json();if(cards.scope.snapshot!==r.snapshot)throw Error();save(r.snapshot+'.json',cards)}
    catch{$('exportCards').textContent='快照無法讀取，請重新選擇'}
   };
   $('clearTeam').onclick=()=>{team=[];$('custom').textContent='已清除本頁暫存。';$('try').reset()}
  }catch(ex){$('custom').textContent=ex.message}finally{$('go').disabled=false}
 }
}
render()

'use strict';
const $=id=>document.getElementById(id), esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const data=JSON.parse($('scores').textContent),token=document.querySelector('[name=local-token]').content;
const names={tree:'Tree-sitter Pascal',builtin:'內建 Parser',ast:'DelphiAST'},modes=['old','offline','local'],labels=['2.2 基準','2.3 離線','2.3 地端流程'];
const options=keys=>keys.map(k=>'<option value="'+esc(k)+'">'+esc(names[k])+'</option>').join('');
const root='https://github.com/HeidiSQL/HeidiSQL/',link=(path,label)=>'<a target="_blank" rel="noopener noreferrer" href="'+root+esc(path)+'">'+esc(label)+' ↗</a>';
const tags=xs=>xs.map(t=>'<span class="tag">'+esc(t)+'</span>').join('');
let group='blind',engine=data.engines[0],ticket='',mode='local',jobs=[],settings={},busy=false;
function source(x){
 return '<pre>'+x.snippet.split('\n').map((s,i)=>'<span class="'+(x.first+i===x.focus?'lit':'')+'"><b>'+esc(x.first+i)+'</b>'+esc(s)+'</span>').join('')+'</pre>';
}
function candidates(arr,ref='',target=''){
 return arr.map((x,i)=>{
 const neural=x.dense!=null||x.logit!=null?'<p>2.3 分數 '+x.base+'　向量相似度 '+(x.dense??'—')+'　重排原始分數 '+(x.logit??'—')+'</p>':'';
 const detail=x.hybrid==null?'':`<p>混合 ${x.hybrid}　＋　圖譜 ${x.graph}　＋　重排 ${x.rerank}</p>${tags(x.reasons)}`;
 const steps=(x.trail||[]).map(a=>`<div class="trace">${esc(a.kind)}　${esc(a.src)} → ${esc(a.dst)}<br>${esc(a.why)}</div>`).join('');
 const states=(x.states||[]).map(a=>`<div class="trace">${esc(a.src)} → ${esc(a.dst)}<br>${esc(a.why)}</div>`).join('');
 return `<details class="candidate" ${i===0?'open':''}><summary><b>${i+1}. ${esc(x.name)} ${target===x.id?'<span class="tag">命中</span>':''}</b><small>${x.score.toFixed(3)}</small></summary><div class="inside">
 <small>${esc(x.path)}　L${x.start}–${x.end}</small>　${ref?'<a target="_blank" rel="noopener" href="'+ref+encodeURIComponent(x.id)+'">開啟程式卡 ↗</a>　<a target="_blank" rel="noopener" href="'+ref.replace('/study','/map')+encodeURIComponent(x.id)+'">追蹤流程 ↗</a>':''}
 ${x.semantic!=null?'<div class="trace">語意加分 '+x.semantic+'　'+esc(x.context.join(' · ')||'未匹配附加線索')+'</div>':''}${neural}${source(x)}<small>亮色行為查詢線索</small> ${tags(x.terms)}${detail}
 ${steps?'<h3>關聯路徑</h3>'+steps:''}${states?'<h3>可能的狀態傳遞</h3>'+states:''}</div></details>`;
 }).join('')||'<p>沒有符合的候選。請確認版本，或改用畫面文字與操作名稱。</p>';
}
function active(id,on){$(id).classList.toggle('active',on);$(id).setAttribute('aria-pressed',on)}
function display(live){
 $('report').hidden=live;$('live').hidden=!live;active('search',live);active('board',!live);
 if(live)loadJobs();
}
function report(){
 const rows=data.rows.filter(x=>x.group===group),summary=data.summary[group][engine];
 active('dev',group==='dev');active('blind',group==='blind');
 const row=rows.find(x=>x.id===ticket)||rows[0];ticket=row.id;
 $('metrics').innerHTML=modes.map((m,i)=>{
 const s=summary[m];return `<div class="metric"><b>${labels[i]}</b><div class="bar"><div class="num">${s.top5} / ${s.n}</div><small>前五命中</small></div>
 <div class="track">${rows.map((_,j)=>'<i class="'+(j<s.top5?'on':'')+'"></i>').join('')}</div>
 <small>第一名 ${s.top1}　前 20 名 ${s.top20}</small><small>　MRR ${s.mrr.toFixed(4)}</small></div>`;
 }).join('');
 const failed=rows.filter(r=>r.error).map(r=>'#'+r.id);
 $('take').innerHTML=`目標已建卡 <b>${summary.local.built} / ${rows.length}</b>　·　模型擴詞成功 ${rows.length-failed.length} / ${rows.length} ${failed.length?'，'+failed.join('、')+' 降級離線。':'。'}${group==='dev'?' 本組用於調整詞庫與重排規則，請另看盲測。':' #752 與舊題 #1516 涉及同一方法。僅比較未重複的方法時，前五命中 '+modes.map(m=>rows.filter(x=>x.id!=='752'&&(x.results[engine][m].rank??Infinity)<=5).length+'/4').join(' → ')+'。'}`;
 $('tickets').innerHTML='<div class="columns"><b>工單 / 名次</b><span>舊版</span><span>離線</span><span>地端</span></div>'+rows.map(x=>`<button class="ticket ${x.id===ticket?'selected':''}" data-id="${x.id}"><span><small>#${x.id}${x.error?' · 降級':''}</small>${esc(x.zh)}</span>${modes.map(m=>{let r=x.results[engine][m].rank;return '<span class="rank '+(r&&r<=5?'good':'')+'">'+(r||'—')+'</span>'}).join('')}</button>`).join('')+'<div class="legend">綠底代表進入前五。橫線代表目標未建卡或未進入候選。點選工單可查證排名。</div>';
 const r=row.results[engine],res=r[mode];
 $('detail').innerHTML=`<div class="bar">${link('issues/'+row.id,'HeidiSQL #'+row.id)}<span class="spacer"></span><small>${r.count.toLocaleString()} 張程式卡</small></div>
 <h2>${esc(row.title)}</h2><p>${esc(row.zh)}</p>
 <div class="note"><small>修復前的目標方法</small><br><b>${esc(row.method)}</b><br>${link('blob/'+row.revision+'/'+row.path+'#L'+row.line,row.path+' · L'+row.line)}</div>
 <nav>${modes.map((m,i)=>'<button data-mode="'+m+'" class="'+(m===mode?'active':'')+'">'+labels[i]+'</button>').join('')}</nav>
 ${mode==='local'?(row.error?'<div class="warn">'+esc(row.error)+' 本題使用離線名次。</div>':'<p>模型擴詞　'+tags(row.words)+'</p>'):''}
 <h3>${r.target?(res.rank?'目標排第 '+res.rank+' 名':'已建卡，未進入候選'):'目標未通過建卡與原始碼核對'}</h3>
 <small>候選前五名 · 分數用於同次查詢排序</small>${candidates(res.top,'',r.target?.id)}
 <details class="extra"><summary>查驗原始碼與修復差異</summary>${r.target?source(r.target):''}
 ${row.header&&row.header!==row.method?'<p>Git 區塊標頭為 '+esc(row.header)+'。代表行屬於區塊內另一方法，已依修復前原始碼確認。</p>':''}
 ${link('commit/'+row.fix,'修復提交 '+row.fix.slice(0,10))}<pre>${esc(row.patch)}</pre></details>`;
}
$('engine').innerHTML=options(data.engines);
$('engine').onchange=e=>{engine=e.target.value;report()};
$('method').innerHTML=`<p>HeidiSQL 修復前的父提交，僅取 source 直屬 PAS、INC、DFM。每題輸入原始英文標題，中文僅供閱讀。三種排序共用相同程式卡。檔案、方法名、代表行及修復前行內容需同時吻合。缺卡與未召回計零，MRR 是倒數排名的平均值。</p>
<p>先固定六題開發版本與演算法，再依提交日期選取 2023 年 7 月至 2024 年 6 月符合規則的前五題。限單一父提交、單一 PAS 修改、有方法標頭與可核對刪除行。單一專案、樣本小，無法排除模型曾看過公開程式碼。</p>
<p>離線使用詞頻、字元三連組與詞袋餘弦相似度，沿關聯擴展兩層，依程式結構重排。Delphi 同類別欄位的寫入與讀取僅代表靜態候選。地端流程另加入模型擴詞，遇錯退回離線。分數並非機率。</p>
<p>${esc(data.model)} · ${({live:'即時推論回測',record:'測試機實際推論紀錄',replay:'重播已儲存擴詞'})[data.mode]}。本頁檢視已產生的回測結果，外部連結需連網才可開啟。</p>`;
for(const g of ['dev','blind'])$(g).onclick=()=>{group=g;mode='local';ticket='';report()};
$('tickets').onclick=e=>{const b=e.target.closest('[data-id]');if(b){ticket=b.dataset.id;report();if(innerWidth<910)$('detail').scrollIntoView()}};
$('detail').onclick=e=>{const b=e.target.closest('[data-mode]');if(b){mode=b.dataset.mode;report()}};
$('board').onclick=()=>display(false);$('search').onclick=()=>display(true);
async function api(path,obj){
 const reply=await fetch(path,obj?{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':token},body:JSON.stringify(obj)}:{});
 const x=await reply.json();if(!reply.ok)throw Error(x.error||'載入失敗');return x;
}
function parsers(){
 $('parser').innerHTML=options(jobs.find(j=>j.id===$('job').value)?.parsers||[]);
 $('hits').innerHTML='';$('msg').textContent='';
}
async function loadJobs(){
 if(busy)return;
 $('go').disabled=true;$('llm').checked=false;$('llm').disabled=true;
 try{
 const [target,engine]=location.hash.slice(1).split('/');
 const prev=$('job').value||target;
 settings=await api('/api/gap',{action:'settings'});
 jobs=(await api('/api/jobs')).jobs.filter(j=>j.state==='done'&&j.parsers?.length);
 $('job').innerHTML=jobs.map(j=>'<option value="'+esc(j.id)+'">'+esc(j.system+' · '+j.branch+' · '+j.commit.slice(0,10)+' · '+j.started.slice(0,16))+'</option>').join('');
 if(jobs.some(j=>j.id===prev))$('job').value=prev;
 parsers();if(prev===target&&jobs.find(j=>j.id===prev)?.parsers.includes(engine))$('parser').value=engine;$('empty').hidden=!!jobs.length;
 const c=settings.config;$('llm').disabled=!c.url;$('dest').textContent=c.url?c.model+' · '+c.url:'尚未設定模型';
 $('go').disabled=!jobs.length;
 }catch(e){$('msg').textContent=e.message}
}
$('job').onchange=parsers;$('refresh').onclick=loadJobs;
$('neural').onchange=$('parser').onchange=$('text').oninput=$('llm').onchange=()=>{$('hits').innerHTML='';$('msg').textContent=''};
$('go').onclick=async()=>{
 if(busy)return;const text=$('text').value.trim();if(!text){$('text').focus();$('msg').textContent='請先輸入報案內容。';return}
 busy=true;const controls=['job','parser','refresh','llm','go','text','neural'];controls.forEach(a=>$(a).disabled=true);
 $('msg').textContent='正在比對程式卡與關聯…';$('hits').innerHTML='';
 try{
 const d=await api('/api/retrieve',{text,neural:$('neural').value,job:$('job').value,engine:$('parser').value,llm:$('llm').checked,version:settings.version});
 $('msg').textContent=names[d.engine]+' · '+d.revision.slice(0,10)+' · '+d.count+' 張程式卡 · '+(d.model||'離線搜尋');
 const armNames={semantic:'2.5 語意卡',dense:'加向量',cross:'加重排',both:'兩者併用'};
 const arms=Object.keys(armNames).filter(k=>d[k]);
 $('saved').textContent='';
 const renderLive=m=>{
  const href='/api/'+d.job+'/study'+(d.main?'':'/'+d.engine)+'#';
  const tabs=modes.slice(0,d.model?3:2).concat(arms).map((v,i)=>'<button data-live="'+v+'" class="'+(m===v?'active':'')+'">'+(armNames[v]||labels[i])+'</button>').join('');
  $('hits').innerHTML='<section class="panel pad">'+(d.warning?'<div class="warn">'+esc(d.warning)+' 已改用離線搜尋。</div>':'')+'<div class="bar"><h2>候選方法</h2><span class="spacer"></span><nav>'+tabs+'</nav></div>'+(m==='local'?'<p>模型擴詞　'+tags(d.words)+'</p>':'')+'<small>請核對原始碼。推測的關聯不代表實際執行順序。</small>'+candidates(m==='local'?d.top:d[m],href)+'</section>';
  if(d.neural_warning)$('hits').insertAdjacentHTML('afterbegin','<div class="warn">'+esc(d.neural_warning)+' 已保留原檢索結果。</div>');
  if(arms.some(k=>k!=='semantic'))$('msg').textContent=names[d.engine]+' · '+d.revision.slice(0,10)+' · '+d.count+' 張程式卡 · 本機 ONNX'+(d.model?' ＋ '+d.model:'');
  if(m==='semantic')$('hits').insertAdjacentHTML('afterbegin','<div class="note">以原始工單、靜態事實及 '+d.approvedCount+' 張已核准卡片檢索。未採用模型草稿或其他檢索模式的分數。 <a target="_blank" rel="noopener" href="/semantic#'+d.job+'/'+d.engine+'/">管理語意卡 ↗</a></div>');
  const hits=m==='local'?d.top:d[m];
  $('hits').insertAdjacentHTML('beforeend','<section class="panel pad extra"><h2>工程師查證</h2><p>核對修復位置後再選擇。同一次查詢可修正一次或多次，只保留最後結果。</p><div class="bar"><select aria-label="查證結果" id="verdict"><option value="">請選擇正確的方法</option>'+hits.map((x,i)=>'<option value="'+esc(x.id)+'">'+(i+1)+' · '+esc(x.name)+' · L'+x.start+'</option>').join('')+'<option value="miss">以上都不符合</option></select><button class="go" id="record">儲存回饋</button></div></section>');
  $('record').onclick=async()=>{
   if(!$('verdict').value){$('saved').textContent='請先選擇查證結果。';return}
   try{await api('/api/search-review',{uid:d.uid,mode:m,card:$('verdict').value});$('saved').textContent='本次回饋已儲存在本機。'}catch(e){$('saved').textContent=e.message}
  };
  $('hits').querySelectorAll('[data-live]').forEach(btn=>btn.onclick=()=>renderLive(btn.dataset.live));
 };
 renderLive(arms.filter(k=>k!=='semantic').at(-1)||(d.model?'local':'offline'));
 }catch(e){$('msg').textContent=e.message}
 finally{busy=false;controls.forEach(a=>$(a).disabled=false);$('llm').disabled=!settings.config.url}
};
$('exportReviews').onclick=async()=>{
 try{const x=await api('/api/search-review',{action:'export'});const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(x,null,2)],{type:'application/json'}));a.download='CodeCards-reviews.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)}catch(e){$('saved').textContent=e.message}
};
if(token){document.querySelectorAll('.live').forEach(x=>x.hidden=false);$('status').textContent='本機模式'}
report();display(Boolean(token));$('fallback').hidden=true;

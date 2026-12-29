'use strict';
const $=id=>document.getElementById(id);
const esc=x=>String(x??'').replace(/[&<>"']/g,v=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[v]));
const state={ok:'完成',partial:'有警告',skipped:'略過',failed:'失敗',same:'一致',missing:'部分未列出',different:'內容不同',single:'已擷取'};
const tr=(v,head=false)=>'<tr>'+v.map(x=>head?'<th>'+esc(x)+'</th>':'<td>'+esc(x)+'</td>').join('')+'</tr>';
function download(name,text,type){
 const a=document.createElement('a');a.download=name;a.href=URL.createObjectURL(new Blob([text],{type}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
function mount(d){
 const ids=d.parsers, multi=ids.length>1,labels=d.metrics.map(m=>m.label),files=new Map(d.files.map(f=>[f.path,f]));
 const opts={all:multi?'全部方法':'方法',...(multi?{diff:'全部差異',missing:'部分未列出',different:'內容不同',same:'一致'}:{}),files:'檔案',issue:'警告與略過'};
 const rows=d.rows.map((r,i)=>({...r,i})),filelist=d.files.map((f,i)=>({...f,i}));
 const pools={all:rows,files:filelist,issue:filelist.filter(f=>f.issues||ids.some(k=>!f.runs[k].count))};
 if(multi){for(const k of ['same','different','missing'])pools[k]=rows.filter(r=>r.state===k);pools.diff=rows.filter(r=>r.state!=='same')}
 let key=multi&&pools.diff.length?'diff':'all',pos=0,shown=[],answers={},size=30;
 $('title').textContent=d.system+'　／　'+(multi?'解析器比較':'單一解析器');
 $('scope').textContent=d.branch+'　·　'+d.commit+'　·　'+(d.preprocess?'編譯符號 '+(d.defines.join(', ')||'無'):'未套用共同前處理');
 $('mode').textContent=(d.coverage?.totals.pas.files??d.files.length)+' 份 .pas　·　'+(multi?'卡片頁採用 ':'')+labels[0];
 if(d.language_files?.cs){
   $('scope').textContent+=' · C# / Roslyn × '+d.language_files.cs;
   if(!d.files.length)$('title').textContent=d.system+' · Roslyn'+(d.language_files.sql?' + PL/SQL':'')
 }
 $('help').textContent=(d.parser_demo?'內建範例僅對 24 份核心程式計算 53 個預期方法，其他檔案另供條件編譯和容錯測試。':'本專案沒有預設標準答案。方法數和工具間的一致程度無法直接換算為正確率。')+' 預覽保留原始碼，可能包含未啟用的分支。'+(!(d.coverage?.totals.pas.files??d.files.length)?' 這個版本沒有 .pas 檔。':'');
 if(d.extensions?.length){
  $('help').textContent+=' 已啟用 '+d.extensions.map(x=>x.id+' ('+x.spec.family+')').join('、')+'。方法比較保留原生結果，行覆蓋率包含規則補卡。';
  const hits=document.createElement('details');
  hits.innerHTML='<summary>查看規則新增的卡片及來源</summary><div class="scroll"><table>'+tr(['解析器','規則','名稱','檔案','行號'],true)+d.metrics.map(m=>m.extension_hits.map(v=>tr([m.label,v.rule,v.name,v.path,v.start+'–'+v.end])).join('')).join('')+'</table></div>';
  $('help').after(hits)
 }
 function scores(){
  const marks=Object.entries(answers);
  let body=tr(['比較項目',...labels],true);
  const metric=(name,fn)=>body+=tr([name,...d.metrics.map((m,i)=>fn(m.metrics,m,i))]);
  metric('版本',(_,m)=>m.build);metric('方法數',v=>v.methods||0);metric('有參數 / 有回傳型別',v=>(v.params||0)+' / '+(v.returns||0));
  metric('宣告未完整還原',v=>v.unknown||0);
  metric('警告 / 略過 / 失敗',v=>[v.partial||0,v.skipped||0,v.failed||0].join(' / '));
  metric('未擷取方法的檔案',v=>v.empty||0);
  metric('程式 / 資料 / 錯誤卡',(_,m)=>['CODE','DATA','ERROR'].map(k=>m.cards[k]||0).join(' / '));
  if(d.extensions?.length)metric('Pattern 補建 CODE 卡',(_,m)=>m.extension_hits?.length||0);
  metric('關聯 / 建卡缺口',(_,m)=>m.edges+' / '+m.gaps);
  metric('方法擷取耗時',v=>v.ms+' ms');metric('建卡總耗時',(_,m)=>m.total_ms+' ms');
  if(d.parser_demo)metric('範例核心完整命中',v=>(v.correct||0)+' / '+(v.expected||0));
  metric('人工核對符合數',(_,m)=>marks.length?marks.filter(([i,k])=>k!=='none'&&rows[i].runs[m.id]&&JSON.stringify(rows[i].runs[m.id])===JSON.stringify(rows[i].runs[k])).length+' / '+marks.length:'尚未核對');
  $('scores').innerHTML='<table>'+body+'</table>';
  $('reviewed').textContent='已核對 '+marks.length+' / '+rows.length;
 }
 function render(){
  const fmode=['issue','files'].includes(key),q=$('search').value.trim().toLowerCase();
  $('chips').innerHTML=Object.entries(opts).map(([k,name])=>'<button data-key="'+k+'" aria-pressed="'+(k===key)+'">'+name+'　'+pools[k].length+'</button>').join('');
  $('filter').hidden=fmode;
  shown=pools[key].filter(r=>(fmode||!$('filter').value||Boolean(answers[r.i])===($('filter').value==='done'))&&(!q||[r.path,r.name,JSON.stringify(r.runs)].join(' ').toLowerCase().includes(q)));
  pos=Math.min(pos,Math.max(0,Math.ceil(shown.length/size)-1));
  $('count').textContent=shown.length+' 筆';
  $('rows').innerHTML=shown.slice(pos*size,(pos+1)*size).map(r=>{
   if(fmode){
    const badge=r.issues?'警告或略過':ids.some(k=>!r.runs[k].count)?'含零方法':'完成';
    return '<details class="entry"><summary><span class="pill '+(badge==='完成'?'ok':'warn')+'">'+badge+'</span>'+esc(r.path)+'<small>'+ids.map((k,i)=>labels[i]+'　'+r.runs[k].count).join('　／　')+'</small></summary><small>SHA-256　'+esc(r.sha)+'</small><table>'+tr(['解析器','方法','診斷','耗時 ms'],true)+ids.map((k,i)=>{const f=r.runs[k];return tr([labels[i],f.count,[state[f.state],...f.notes].join(' · '),f.ms])}).join('')+'</table></details>';
   }
   const a=answers[r.i],warn=['missing','different'].includes(r.state);
   return '<details class="entry"><summary><span class="pill '+(warn?'warn':'ok')+'">'+state[r.state]+'</span><span class="pill" id="mark'+r.i+'">'+(a?'已核對':'待核對')+'</span>'+esc(r.name)+'<small>'+esc(r.path)+'　L'+r.start+'　·　'+ids.filter(k=>r.runs[k]).map(k=>labels[ids.indexOf(k)]).join(' / ')+'</small></summary>'+
    '<table>'+tr(['解析器','結束行','參數','回傳'],true)+ids.map((k,i)=>tr([labels[i],...(r.runs[k]?r.runs[k].map(x=>x||'—'):['—','未列出',state[files.get(r.path).runs[k].state]])])).join('')+'</table>'+
    '<pre>'+r.snippet.split('\n').map((l,j)=>'<i>'+(r.start+j)+'</i>'+esc(l)).join('\n')+(r.cut?'\n　…':'')+'</pre>'+
    '<label>符合原始碼的結果　<select data-row="'+r.i+'">'+['',...ids.filter(k=>r.runs[k]),'none'].map(k=>'<option value="'+k+'" '+(k===a?'selected':'')+'>'+(!k?'待核對':k==='none'?'都不符':labels[ids.indexOf(k)])+'</option>').join('')+'</select></label></details>';
  }).join('')||'<p class="msg">這個篩選條件下沒有資料。可切換到「檔案」查看所有檔案。</p>';
  $('back').disabled=!pos;$('next').disabled=(pos+1)*size>=shown.length;
  $('page').textContent=(pos+1)+' / '+Math.max(1,Math.ceil(shown.length/size));
 }
 $('rows').onchange=e=>{let n=e.target.dataset.row;if(n===undefined)return;const k=e.target.value;if(k)answers[n]=k;else delete answers[n];$('mark'+n).textContent=k?'已核對':'待核對';scores();if($('filter').value)render()};
 $('chips').onclick=e=>{if(e.target.dataset.key){key=e.target.dataset.key;pos=0;render()}};
 $('search').oninput=$('filter').onchange=()=>{pos=0;render()};
 for(const [k,delta] of [['back',-1],['next',1]])$(k).onclick=()=>{pos+=delta;render();$('chips').scrollIntoView()};
 $('save').onclick=()=>download('Review-'+d.commit.slice(0,10)+'.json',JSON.stringify({fingerprint:d.fingerprint,answers},null,2),'application/json');
 $('load').onclick=()=>$('upload').click();
 $('upload').onchange=async e=>{
  const f=e.target.files[0];if(!f)return;
  try{
   const j=JSON.parse(await f.text());
   if(j.fingerprint!==d.fingerprint||!j.answers||Array.isArray(j.answers)||typeof j.answers!=='object'||Object.entries(j.answers).some(([i,k])=>!/^\d+$/.test(i)||!rows[i]||!(k==='none'||ids.includes(k)&&rows[i].runs[k])))throw Error();
   if(!Object.keys(answers).length||confirm('以匯入檔取代這一頁的核對紀錄？')){answers=j.answers;scores();render()}
  }catch{alert('核對檔格式錯誤，或與本報告的版本、設定或方法不相符。')}
  e.target.value='';
 };
 $('csv').onclick=()=>{
  const csv=[['commit','path','method','start','status','parser','end','params','return','review','file_status','notes']];
  for(const r of shown)ids.forEach((k,i)=>{
    const f=files.get(r.path).runs[k];
    csv.push([d.commit,r.path,r.name||'',r.start||'',r.state||'',labels[i],...(r.name?(r.runs[k]||['','','']):['','','']),r.name?answers[r.i]||'':'',f.state,f.notes.join(' / ')])
  });
  const quote=x=>'"'+String(x).replace(/^([\s]*[+=@-])/,"'$1").replace(/"/g,'""')+'"';
  download('Review.csv','\ufeff'+csv.map(r=>r.map(quote).join(',')).join('\r\n'),'text/csv;charset=utf-8')
 };
 if(d.coverage)mountCoverage(d);scores();render();$('body').hidden=false;
}
(async()=>{
 try{
 const el=$('doc'),id=location.hash.slice(1);
 if(!el&&!/^[a-f0-9]{32}$/.test(id))throw Error();
 mount(el?JSON.parse(el.textContent):await (await fetch('/api/'+id+'/parser')).json())
 }catch{$('title').textContent='無法讀取報告。請確認本機服務仍在執行，或解壓 ZIP 內的 Parser.html。'}
})();

function mountCoverage(d){
 if(!$('doc')&&/^[a-f0-9]{32}$/.test(location.hash.slice(1))){
  const a=document.createElement('a');a.href='/gap.html'+location.hash;a.target='_blank';a.rel='noopener';
  a.textContent='地端 LLM 補卡 ↗';$('cvCsv').before(a)
 }
 const c=d.coverage,ids=d.parsers,multi=ids.length>1,labels=new Map(d.metrics.map(m=>[m.id,m.label]));
 const pct=(a,b)=>b?(100*a/b).toFixed(1)+'%':'—';
 const names=a=>a.map(k=>labels.get(k)).join('、');
 const filemap=new Map(c.files.map(f=>[f.path,f]));
 const number=(s,n)=>'<pre>'+s.split('\n').map((v,i)=>'<i>'+(i+n)+'</i>'+esc(v)).join('\n')+'</pre>';
 const sel=$('cvKind'),engine=$('cvEngine'),query=$('cvQuery');
 const tabs={common:multi?'共同未涵蓋':'未涵蓋',...(multi?{partial:'部分未涵蓋'}:{}),method:'疑似缺方法卡',data:'SQL 待核對',error:'疑似缺錯誤卡',unknown:'未判讀',files:'檔案清冊',outside:'其他來源'};
 let key='common',page=0,pools={},shown=[],size=15;
 if(c.totals.cs)sel.add(new Option('C# · Roslyn','cs'));
 if(!c.totals.pas.files)sel.value=c.totals.cs?'cs':c.totals.sql.files?'sql':'pas';
 engine.innerHTML='<option value="">所有解析器</option>'+ids.map(k=>'<option value="'+esc(k)+'">缺少 '+esc(labels.get(k))+'</option>').join('');
 function change(){
  const kind=sel.value,t=c.totals[kind],group=c.files.filter(f=>f.kind===kind);
  const blocks=[['有效程式行',t.eligible],[multi?'聯集覆蓋率':'程式卡覆蓋率',pct(t.union,t.eligible)],[tabs.common+'行數',t.common],['未判讀 / 來源檔',t.unknown+' / '+t.files]];
  $('cvStats').innerHTML=blocks.map(([x,v])=>'<div><small>'+x+'</small><b>'+v+'</b></div>').join('');
  $('cvBars').innerHTML=ids.map((k,i)=>'<div><span>'+esc(labels.get(k))+(i===0&&multi?' · 主':'')+'</span><progress aria-label="'+esc(labels.get(k))+'" value="'+t.counts[k]+'" max="'+(t.eligible||1)+'"></progress><b>'+pct(t.counts[k],t.eligible)+'</b><small>'+t.counts[k]+' / '+t.eligible+' 行　缺 '+(t.eligible-t.counts[k])+' 行</small></div>').join('');
  $('cvInfo').textContent=(kind==='sql'?'PL/SQL 共用同一個分析模組。':'')+(t.eligible?(multi?'至少一套涵蓋 ':'已涵蓋 ')+t.union+' 行。':'沒有可計算的有效行。')+'行數只衡量程式卡範圍，範圍內也可能缺少方法、資料或錯誤卡。'+(t.unknown?'另有 '+t.unknown+' 份檔案未計入，請先檢查。':'');
  $('cvBase').textContent='已判讀來源共 '+t.lines+' 行，扣除空白、註解與指令 '+t.blank+' 行、未啟用 '+t.inactive+' 行、結構與宣告 '+t.structure+' 行，剩下 '+t.eligible+' 行。';
  $('cvOther').textContent='「其他來源」跨語言列出專案入口、Include、表單、其他語言或未展開的連結。其餘 Git 檔案依副檔名統計　'+(Object.entries(c.other).map(([k,n])=>k+' × '+n).join('、')||'無');
  if(kind==='cs'){
   $('cvBars').innerHTML='<div><span>Roslyn</span><progress aria-label="Roslyn" value="'+t.union+'" max="'+(t.eligible||1)+'"></progress><b>'+pct(t.union,t.eligible)+'</b></div>';
   $('cvInfo').textContent='C# · Roslyn · 非空白行落在程式卡內的比例，包含註解及宣告。';
   $('cvBase').textContent='C# · '+t.lines+' / '+t.eligible+' / '+t.union+'  (total / nonblank / covered)';
  }
  pools=Object.fromEntries(Object.keys(tabs).map(k=>[k,[]]));
  for(const r of c.regions)if(filemap.get(r.path).kind===kind)pools[r.tag].push(r);
  pools.files=group.sort((a,b)=>(b.common??-1)-(a.common??-1));pools.unknown=group.filter(f=>f.state==='unknown');pools.outside=c.files.filter(f=>f.kind==='other');
  key=['common','unknown','partial','method','error','data','files','outside'].find(k=>pools[k]?.length)||'files';
  query.value='';engine.value='';page=0;render()
 }
 function render(){
  const listing=['unknown','outside','files'].includes(key);
  engine.hidden=sel.value==='cs'||listing||!multi;
  $('cvTabs').innerHTML=Object.entries(tabs).map(([k,v])=>'<button data-cv="'+k+'" aria-pressed="'+(key===k)+'">'+v+'　'+pools[k].length+'</button>').join('');
  const q=query.value.trim().toLowerCase();
  shown=pools[key].filter(r=>(listing||!engine.value||r.missing.includes(engine.value))&&(!q||[r.path,r.why,r.snippet||r.preview].join(' ').toLowerCase().includes(q)));
  $('cvCount').textContent=shown.length+(listing?' 份檔案':' 筆片段');
  $('cvList').innerHTML=shown.slice(page*size,(page+1)*size).map((r,i)=>{
   const status=listing?(r.state==='ok'?pct(r.union,r.eligible):r.state==='outside'?'範圍外':'未判讀'):(r.missing.length===ids.length?(multi?'全數缺少':'缺少'):'部分缺少');
   const ok=r.state==='ok'&&!r.common&&r.eligible;
   const start='<details class="entry"'+(!i?' open':'')+'><summary><span class="pill '+(ok?'ok':'warn')+'">'+status+'</span>'+esc(r.path);
   if(listing){
    const valid=r.state==='ok';
    const jump=valid?Object.keys(pools).filter(k=>!['unknown','files','outside'].includes(k)&&pools[k].some(v=>v.path===r.path)).map(k=>'<button data-jump="'+k+'" data-index="'+(page*size+i)+'">'+tabs[k]+' ↗</button>').join(''):'';
    return start+'<small>'+esc(valid?'涵蓋 '+r.union+' / '+r.eligible+' 行　'+tabs.common+' '+r.common+' 行　'+r.why:r.why)+'</small></summary>'+
     (valid?'<p>'+ids.map(k=>esc(labels.get(k))+'　'+r.counts[k]+' / '+r.eligible).join('　·　')+'</p><p>原始 '+r.lines+' 行　空白、註解與指令 '+r.blank+' 行　停用 '+r.inactive+' 行　結構 '+r.structure+' 行</p>':'')+
     (jump?'<div class="row">'+jump+'</div>':'')+'<small>Git　'+esc(r.oid)+'</small>'+(r.preview?'<p>原始檔開頭預覽，最多 12 行或 1,400 字元</p>'+number(r.preview,1):'')+'</details>'
   }
   return start+'　L'+r.start+(r.start===r.end?'':'–'+r.end)+'<small>'+esc(r.why)+'　·　'+esc(names(r.missing))+'</small></summary>'+number(r.snippet,r.start)+'</details>'
  }).join('')||'<p class="msg">目前條件沒有項目，仍可從檔案清冊抽樣核對。</p>';
  $('cvPager').hidden=shown.length<=size;$('cvPrev').disabled=!page;$('cvNext').disabled=(page+1)*size>=shown.length;
  $('cvPage').textContent=(page+1)+' / '+Math.ceil(shown.length/size);
 }
 $('cvList').onclick=e=>{
  const {jump,index}=e.target.dataset;
  if(jump){query.value=shown[index].path;key=jump;engine.value='';page=0;render();$('cvTabs').scrollIntoView()}
 };
 $('cvTabs').onclick=e=>{if(e.target.dataset.cv){key=e.target.dataset.cv;page=0;render()}};
 query.oninput=engine.onchange=()=>{page=0;render()};sel.onchange=change;
 for(const [id,n] of [['cvPrev',-1],['cvNext',1]])$(id).onclick=()=>{page+=n;render();$('cvTabs').scrollIntoView()};
 $('cvCsv').onclick=()=>{
  const csv=[['commit','path','kind','type','first','last','missing','reason','source','eligible','union','uncovered',...ids]];
  for(const r of shown){
   const f=filemap.get(r.path);
   csv.push([d.commit,r.path,f.kind,r.tag||r.state,r.start,r.end,r.missing?.join(','),r.why,r.snippet||r.preview,f.eligible,f.union,f.common,...ids.map(k=>f.counts[k])])
  }
  const quote=x=>'"'+String(x??'').replace(/^([\s]*[+=@-])/,"'$1").replace(/"/g,'""')+'"';
  download('Coverage-'+key+'.csv','\ufeff'+csv.map(r=>r.map(quote).join(',')).join('\r\n'),'text/csv;charset=utf-8')
 };
 change();$('coverage').hidden=false
}

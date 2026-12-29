// Full text stays local. It is never converted into a card, vote or agent answer.
(()=>{
'use strict';
const el=id=>document.getElementById(id);
const data=JSON.parse(el('sourceIndex').textContent);
const input=el('find')||el('q');
if(!input)return;
const box=document.createElement('section');
box.className='cc-source';
box.id='sourcePanel';
box.innerHTML='<div id="sourceMatches"></div><div id="sqlReport"></div>';
(document.querySelector('main .toolbar')||document.querySelector('main .intro')).after(box);
if(data.knowledge&&window.ccKnowledge)window.ccKnowledge(box,data.knowledge,input);
const esc=v=>String(v??'').replace(/[<>"'&]/g,c=>'&#'+c.charCodeAt(0)+';');
const chips={parsed:'已解析',candidate:'候選',unresolved:'未解析'};
const mark=(line,needle)=>{
 const at=line.toLowerCase().indexOf(needle);
 if(at<0)return esc(line);
 return esc(line.slice(0,at))+'<mark>'+esc(line.slice(at,at+needle.length))+'</mark>'+esc(line.slice(at+needle.length))
};
const pageSize=20;
function pager(i,n,act){
 return '<div class="cc-tools">'+(i?'<button data-'+act+'="'+(i-pageSize)+'">上一頁</button>':'')+
 '<small>'+(n?i+1:0)+'–'+Math.min(n,i+pageSize)+' / '+n+'</small>'+
 (i+pageSize<n?'<button data-'+act+'="'+(i+pageSize)+'">下一頁</button>':'')+'</div>'
}
let lines=null, query='', found=[], group='';
function lookup(i=0){
 const target=el('sourceMatches');
 const q=input.value.trim().toLowerCase();
 if(!q){query='';target.replaceChildren();return}
 if(q!==query){
  lines ||=Object.entries(data.files).map(([p,t])=>[p,t.split(/\r\n?|\n/)]);
  query=q;found=[];
  for(const [file,body] of lines)for(let j=0;j<body.length;j++){
   if(body[j].toLowerCase().includes(q))found.push([file,body,j])
  }
 }
 const matches=found.slice(i,i+pageSize).map(([file,body,j])=>{
  const at=body[j].toLowerCase().indexOf(q);
  const part=body[j].slice(Math.max(0,at-60),at+q.length+100);
  const first=Math.max(0,j-3);
  return '<details class="cc-entry"><summary><b>'+esc(file)+' · L'+(j+1)+'</b><span class="cc-line">'+mark(part,q)+'</span></summary><pre>'+
    body.slice(first,j+4).map((v,k)=>'L'+(first+k+1)+'   '+mark(v,q)).join('\n')+'</pre></details>'
 }).join('');
 target.innerHTML='<details '+(found.length?'open':'')+'><summary><span class="cc-primary">原文命中 · '+found.length+' 行</span><span class="cc-meta">僅表示文字出現，含註解與未建卡區段</span></summary>'+
 (found.length?pager(i,found.length,'lines')+'<div class="cc-list">'+matches+'</div>':'<small>找不到連續文字。請另查已還原的資料表卡片。</small>')+'</details>'
}
function coverage(open=false,i=0){
 const d=data.sql, t=d.summary;
 const flags={parsed:'cc-ok',candidate:'cc-note',unresolved:'cc-warn'};
 const entries=d.sites.filter(r=>!group||r.status===group);
 const f=(k,name)=>'<button data-filter="'+k+'" aria-pressed="'+(k===group)+'">'+name+'</button>';
 const rows=entries.slice(i,i+pageSize).map(r=>{
  const refs=r.refs.map(a=>esc(a.kind)+' '+esc(a.name)+(a.alias?' ('+esc(a.alias)+')':'')).join(' · ');
  const code=data.files[r.file]?.split('\n')[r.line-1]||'';
  return '<details class="cc-entry"><summary><span class="'+flags[r.status]+'">'+chips[r.status]+'</span>'+
    esc(r.file)+' · L'+r.line+'　'+esc(r.method)+' <small>'+refs+'</small></summary>'+
    '<p>'+esc(r.reasons.join(' · ')||'已建立靜態資料表關聯')+'</p><small>'+
    r.trace.map(t=>esc(t.method)+' ('+esc(t.file)+' L'+t.line+')').join(' → ')+'</small>'+
    '<pre>'+esc(code)+'</pre><b>還原的 SQL</b><pre>'+esc(r.sql)+'</pre></details>'
 }).join('');
 el('sqlReport').innerHTML='<details id="sqlDetails" '+(open?'open':'')+'><summary>C# SQL 解析覆蓋率　'+
 (t.percent===null?'—':t.percent+'%')+'<span class="cc-ok">已解析 '+t.parsed+'</span><span class="cc-note">候選 '+t.candidate+'</span><span class="cc-warn">未解析 '+t.unresolved+'</span></summary>'+
 '<p>完整解析 '+t.parsed+' / '+t.total+' 組 SQL 呼叫與路徑。只計入已偵測的 SQL，不含程序名稱。點選資料列可查看原因與來源。</p>'+
 '<div class="cc-tools">'+f('','全部')+Object.keys(chips).map(k=>f(k,chips[k])).join('')+'</div>'+pager(i,entries.length,'sqlpage')+'<div class="cc-list">'+rows+'</div></details>'
}
box.addEventListener('click',e=>{
 const k=e.target.dataset;
 if(k.lines!==undefined)lookup(+k.lines);
 if(k.filter!==undefined){group=k.filter;coverage(true)}
 if(k.sqlpage!==undefined)coverage(true,+k.sqlpage)
});
let timer;
input.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>lookup(),100)});
document.addEventListener('click',()=>{if(query&&!input.value)lookup()});
window.addEventListener('cc-snapshot',e=>{box.hidden=e.detail!==data.snapshot});
coverage()
})();

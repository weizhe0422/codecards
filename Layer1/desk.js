'use strict';
const $=id=>document.getElementById(id),esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icons={
 CODE:'M7 6l-6 6 6 6m10-12 6 6-6 6M14 3l-4 18',
 DATA:'M3 6c0-5 18-5 18 0s-18 5-18 0v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0',
 ERROR:'M10.2 4a2 2 0 0 1 3.6 0l8 14a2 2 0 0 1-1.8 3H4a2 2 0 0 1-1.8-3zM12 9v4m0 4h.01',
 GAP:'M3 3h7m4 0h7v7m0 4v7h-7m-4 0H3v-7m0-4V3m9 5v5m0 3h.01',
 graph:'M3 8h6v6H3zM15 2h6v6h-6zM15 16h6v6h-6zM9 11h3V5h3m-3 6v8h3',
 arrow:'M5 12h14m-6-6 6 6-6 6',back:'M19 12H5m6-6-6 6 6 6',check:'M4 13l5 5L20 6',down:'M6 9l6 6 6-6',right:'M9 5l7 7-7 7',
 search:'M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5',file:'M5 3h9l5 5v13H5zM14 3v6h5M8 13h8m-8 4h6',
 copy:'M9 9h12v12H9zM15 5V3H3v12h2',pin:'M8 12a4 4 0 1 0 8 0 4 4 0 1 0-8 0M2 12h6m8 0h6',
 save:'M12 3v12m-5-5 5 5 5-5M3 15v6h18v-6',list:'M8 5h13M8 12h13M8 19h13M3 5h.2M3 12h.2M3 19h.2',help:'M4 12a8 8 0 1 0 16 0 8 8 0 1 0-16 0m8-1v5m0-9h.01'
};
const icon=(name,size=16)=>`<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
const bench=$('measured')?JSON.parse($('measured').textContent):null;
const fixed=Boolean(bench && location.hash==='#fixed');
const d=JSON.parse($(fixed?'fixedData':'data').textContent),s=d.scope;
const types={CODE:'程式卡',DATA:'資料卡',ERROR:'錯誤卡',GAP:'解析缺口'};
const verbs={LOOKUP:'查設定',TRUNCATES:'清空',READS:'讀取',UPDATES:'更新',DELETES:'刪除',INSERTS:'新增',CALLS:'呼叫',DB_CALL:'呼叫程序',RAISES:'拋錯',BIND:'畫面事件'};
const kinds={method:'方法',function:'函式',procedure:'預存程序',trigger:'觸發器',view:'檢視表',component:'表單元件'};
const evidence=new Map(d.evidence.map(v=>[v.id,v])),sql=new Map(d.sql_calls.map(v=>[v.edge_id,v]));
const gaps=d.gap.map((g,i)=>({...g,id:'G'+(i+1),name:g.reason,type:'GAP',fields:{}}));
const all=[...d.cards,...gaps],catalog=new Map(all.map(c=>[c.id,c])),links=new Map(all.map(c=>[c.id,[]]));
for(const e of d.edge){links.get(e.src).push(e);if(e.dst!==e.src)links.get(e.dst).push(e)}
d.binding.forEach((b,i)=>links.get(b.target).push({...b,src:null,dst:b.target,id:'B'+(i+1),kind:'BIND',resolution:'STATIC'}));
const loc=v=>v?esc(v.path)+' · L'+v.start_line+(v.end_line>v.start_line?'–'+v.end_line:''):'無行號';
const allOf=k=>all.filter(c=>c.type===k);
const narrow=()=>matchMedia('(max-width:920px)').matches;
const captions=new Map(),routes=d.sql_route||[];
for(const x of d.ui_label||[]){if(!captions.has(x.target))captions.set(x.target,[]);captions.get(x.target).push(x.caption)}
const best=catalog.get(routes[0]?.entry)||d.cards.find(c=>links.get(c.id).some(e=>e.kind==='RAISES')&&links.get(c.id).some(e=>['READS','INSERTS','UPDATES','DELETES'].includes(e.kind)))||d.cards.find(c=>c.fields.language==='PL/SQL')||all[0];
let id=best?.id,stack=[],mode='graph',view='source',page=0,focus=null,part=null,collapsed=new Set(),limit=80,visibleCode='',notice;
let records={},persist=true;
const key='CodeCards.review.v2.'+s.snapshot;
const get=()=>catalog.get(id),rows=()=>links.get(id)||[],ev=c=>evidence.get(c.evidence_id),here=()=>ev(get());
const other=e=>catalog.get(e.src===id?e.dst:e.src);
const blank=()=>({source:false,votes:{},author:'',decision:'',note:'',saved:''});
function record(){return records[id]??(records[id]=blank())}
function validate(rec){
 if(!rec||typeof rec!=='object'||Array.isArray(rec))throw Error();
 for(const [i,r] of Object.entries(rec)){
  if(!catalog.has(i)||catalog.get(i).type==='GAP'||!r||!r.votes||typeof r.votes!=='object'||Array.isArray(r.votes)||typeof r.source!=='boolean'||!['','ok','issue'].includes(r.decision)||typeof r.author!=='string'||r.author.length>80||typeof r.note!=='string'||r.note.length>1200||typeof r.saved!=='string')throw Error();
  if(Object.entries(r.votes).some(([k,v])=>!links.get(i).some(e=>e.id===k)||!['ok','issue'].includes(v)))throw Error();
  if(r.saved&&(!r.source||!r.author.trim()||!r.decision||links.get(i).some(e=>!r.votes[e.id])||(r.decision==='ok'&&Object.values(r.votes).includes('issue'))||(r.decision==='issue'&&!r.note.trim())))throw Error()
 }
 return rec
}
function storageLabel(){$('storage').textContent=(persist?'本機紀錄':'分頁暫存')+' · 已核對 '+Object.values(records).filter(r=>r.saved).length+' / '+d.cards.length}
try{records=validate(JSON.parse(localStorage.getItem(key)||'{}'));localStorage.setItem(key,JSON.stringify(records))}catch{persist=false}
function store(){if(persist)try{localStorage.setItem(key,JSON.stringify(records))}catch{persist=false}storageLabel()}
function say(text){clearTimeout(notice);$('toast').textContent=text;$('toast').hidden=false;notice=setTimeout(()=>$('toast').hidden=true,4100)}
function header(){
 $('title').textContent=s.system;
 $('scope').innerHTML=`<span class="env">${esc(s.environment)}</span>${esc(s.fab)}　${icon('pin',15)}<code title="${esc(s.revision)}">${esc(s.revision.slice(0,12))}</code>`;
 $('stats').innerHTML=['CODE','DATA','ERROR','graph'].map(k=>`<button data-stat="${k}" class="${k==='graph'?'connections':k}">${icon(k,17)}${types[k]||'關聯'} <b>${k==='graph'?d.edge.length:allOf(k).length}</b></button>`).join('');
 for(const [k,n] of Object.entries({back:'back',glass:'search',copy:'copy',export:'save',graphBtn:'graph',tableBtn:'list'}))$(k).innerHTML=icon(n,k==='back'?18:15)+$(k).innerHTML;
 $('copy').innerHTML+='複製';storageLabel();fold(narrow())
}
function fold(hide){$('catalogBody').hidden=hide;$('fold').setAttribute('aria-expanded',String(!hide));$('fold').textContent=hide?'展開索引　'+d.cards.length:'收合'}
const cleanText=x=>x.toLowerCase().replace(/[&.()\s…]/g,'');
const aliases=new Map([...captions].map(([k,v])=>[k,v.map(cleanText).join('|')]));
const indexText=new Map(all.map(c=>[c.id,[c.name,c.id,c.uid,c.path,ev(c)?.path,ev(c)?.snippet,...Object.values(c.fields),...(captions.get(c.id)||[]),...links.get(c.id).flatMap(e=>[e.event,e.literal])].join(' ').toLowerCase()]));
for(const x of routes)for(const k of [x.entry,x.getter,x.config,x.executor,x.ref])indexText.set(k,indexText.get(k)+' '+[x.branch,x.setting,x.prefix].join(' ').toLowerCase());
const rank=(c,q)=>aliases.get(c.id)?.split('|').includes(cleanText(q))?4:routes.some(x=>x.entry===c.id&&[x.setting,x.prefix.trim()].some(y=>y.toLowerCase()===q))?3:c.id.toLowerCase()===q?2:1;
function index(){
 const q=$('find').value.toLowerCase().trim();
 const found=all.filter(c=>!q||indexText.get(c.id).includes(q)||cleanText(q)&&aliases.get(c.id)?.includes(cleanText(q)));
 if(q)found.sort((a,b)=>rank(b,q)-rank(a,q));
 $('list').innerHTML=found.length?Object.keys(types).map(k=>{
  const items=found.filter(c=>c.type===k),hide=collapsed.has(k);
  if(!items.length)return '';
  const pos=items.findIndex(c=>c.id===id),show=items.slice(0,limit);if(pos>=limit)show.unshift(items[pos]);
  return `<div class="group ${k}"><button class="gtitle" data-toggle="${k}" aria-expanded="${!hide}">${icon(k,17)}${types[k]}<span>${items.length}</span><span class="right">${icon(hide?'right':'down',14)}</span></button>`+(hide?'':show.map(c=>{
   const v=ev(c)||c;
   return `<button class="entry" data-card="${c.id}" aria-current="${id===c.id}"><div><b>${esc(c.name)}</b>${captions.has(c.id)?'<small>'+esc(captions.get(c.id)[0])+'</small>':''}<small>${c.id}　${esc(v.path.split('/').pop())} · ${v.start_line}</small></div>${records[c.id]?.saved?icon('check',14):''}</button>`
  }).join('')+(items.length>limit?'<button class="flat" data-more>顯示更多</button>':''))+'</div>'
 }).join(''):'<div class="info">沒有符合條件的卡片。</div>'
}
function node(c,main){
 const v=ev(c)||c,f=c.fields;
 let line=c.type==='CODE'?f.language+' · '+(c.name.includes('.$')?'生命週期':kinds[f.kind]):c.type==='DATA'?(f.object_type==='DYNAMIC'?'動態物件 · 表名未知':'SQL 物件 · 類型待核對'):c.type==='ERROR'?errorLabel(f):'待判讀';
 const summary=c.type==='ERROR'?f.guard_raw||'無已知條件':loc(v);
 const meta=c.type==='ERROR'?(main?esc(line):esc(errorLabel(f))+' · '+esc(f.guard_raw||'無已知條件')):summary;
 return `<button class="node ${c.type}" ${main?'data-view="fields"':'data-card="'+c.id+'"'} title="${esc(c.name)}"><span class="nhead"><span class="icon">${icon(c.type,main?20:16)}</span>${types[c.type]}<strong>${c.id}</strong></span><span class="nname">${esc(c.name)}</span>${main?'<span class="mini">'+esc(line)+'</span>':''}<span class="meta">${main?icon('file',14):''}${main?loc(v):meta}</span></button>`
}
function status(e){return e.resolution==='STATIC'?'靜態證據':'候選關聯'}
function edgeRow(e){
 const c=other(e),r=record(),vote=r.votes[e.id];
 return `<button class="logrow ${c?.type||'CODE'}" data-edge="${e.id}" aria-pressed="${e.id===focus}"><span class="tag">${e.src===id?'→ ':'← '}${verbs[e.kind]}</span><span class="linkname">${esc(c?.name||e.event)}<small>${loc(ev(e))}</small></span><span class="tag ${vote==='issue'||!vote&&e.resolution!=='STATIC'?'caution':'verified'}">${vote?(vote==='issue'?'有疑義':'已核對'):status(e)}</span>${icon('right',13)}</button>`
}
function network(){
 $('back').disabled=!stack.length;
 $('graphBtn').setAttribute('aria-pressed',String(mode==='graph'));$('tableBtn').setAttribute('aria-pressed',String(mode==='table'));
 const c=get(),es=rows(),network=$('network');
 if(!c){network.innerHTML='<p class="info">目前沒有可查看的卡片。</p>';return}
 if(mode==='table'&&es.length){
  network.innerHTML=`<div class="info"><strong>${esc(c.name)}</strong> · ${es.length} 筆證據</div><div class="edgeTable">${es.map(edgeRow).join('')}</div>`;return
 }
 const groups=new Map(),hasOut=es.some(e=>e.src===id),up=[];
 for(const e of es){
  if(!e.src||hasOut&&e.src!==id){up.push(e);continue}
  const k=other(e).id;
  if(!groups.has(k))groups.set(k,[]);
  groups.get(k).push(e)
 }
 let html=up.length?`<div class="incoming">${icon('graph',14)}上游　${up.slice(0,2).map(e=>`${e.src?'<button data-card="'+e.src+'">'+esc(other(e).name)+'</button>':esc(e.event)}<button class="evLink ${e.resolution==='STATIC'?'static':''}" data-edge="${e.id}">${verbs[e.kind]} · ${status(e)}</button>`).join(' ')}${up.length>2?'<button data-mode="table">全部 '+up.length+' 筆</button>':''}</div>`:'';
 const total=groups.size;
 if(!total){network.innerHTML=html+'<div class="solo">'+node(c,true)+'<p class="quiet">'+(up.length?'點選上方事件查看證據':'目前沒有擷取到直接關聯')+'</p></div>';return}
 const visible=[...groups.values()].slice(page*3,page*3+3);
 html+=`<div class="graph"><svg aria-hidden="true" class="wire" id="wires"></svg><div class="hub">${node(c,true)}</div><div class="others">${visible.map(arr=>{
  const e=arr[0],c=other(e),ops=[...new Set(arr.map(t=>verbs[t.kind]))];
  return `<div class="leaf ${c.type}" data-in="${e.src!==id}" data-dash="${e.resolution!=='STATIC'}"><button class="relbtn" data-edge="${e.id}" title="檢視關聯證據">${ops.slice(0,2).join(' · ')}${ops.length>2?' +':''}</button>${node(c,false)}</div>`
 }).join('')}</div></div>`;
 if(total>3)html+=`<div class="pager"><button data-page="-1" ${page?'':'disabled'}>上一組</button>${page+1} / ${Math.ceil(total/3)}<button data-page="1" ${(page+1)*3>=total?'disabled':''}>下一組</button></div>`;
 network.innerHTML=html;
 draw()
}
function draw(){
 const svg=$('wires');if(!svg)return;
 const root=svg.getBoundingClientRect(),a=document.querySelector('.hub .node').getBoundingClientRect(),mobile=matchMedia('(max-width:620px)').matches;
 const x=mobile?18:a.right-root.left,y=mobile?a.bottom-root.top:(a.top+a.bottom)/2-root.top;
 svg.innerHTML=Array.from(document.querySelectorAll('.leaf')).map((el,i)=>{
  const b=el.querySelector('.node').getBoundingClientRect(),end=b.left-root.left-3,ey=(b.top+b.bottom)/2-root.top;
  const color=getComputedStyle(el).getPropertyValue('--t').trim(),incoming=el.dataset.in==='true';
  const path=mobile?`M${x} ${y} V${ey-14} Q${x} ${ey} ${x+14} ${ey} H${end}`:`M${x} ${y} C${x+30} ${y},${x+8} ${ey},${x+(end-x)*.43} ${ey} H${end}`;
  const arrow=incoming?(mobile?`M${x} ${y}l-4 7h8z`:`M${x} ${y}l7 -4v8z`):`M${end} ${ey}l-7 -4v8z`;
  return `<path d="${path}" stroke="${color}" stroke-opacity=".67" stroke-width="1.7" fill="none" ${el.dataset.dash==='true'?'stroke-dasharray="4 4"':''}/><path d="${arrow}" fill="${color}"/>`
 }).join('')
}

function high(text){
 return text.split(/('(?:''|[^'])*'|--.*|\/\/.*|\b(?:CREATE|OR|REPLACE|PROCEDURE|FUNCTION|BEGIN|END|IS|NUMBER|INTEGER|SELECT|INTO|FROM|IN|WHERE|UPDATE|SET|INSERT|DELETE|FOR|IF|THEN|ELSE|VALUES|raise_application_error|exception|return)\b|-?\b\d+\b)/ig).map((v,i)=>{
  if(i%2===0)return esc(v);
  const e=/^(--|\/\/)/.test(v)?'s':v.startsWith("'")?'u':/^-?\d/.test(v)?'em':'b';
  return '<'+e+'>'+esc(v)+'</'+e+'>'
 }).join('')
}
function code(v,marks=[]){
 if(!v)return '';
 visibleCode=v.snippet;
 return `<div class="codebar">${icon('file',14)}${esc(v.path)}<span class="right">L${v.start_line}${v.end_line>v.start_line?'–'+v.end_line:''}</span></div><pre>${v.snippet.split('\n').map((l,i)=>'<span class="'+(marks.some(m=>m.path===v.path&&m.start_line<=v.start_line+i&&m.end_line>=v.start_line+i)?'mark':'')+'"><i>'+(v.start_line+i)+'</i>'+high(l)+'</span>').join('')}</pre>`
}
function errorLabel(f){return f.mechanism==='DELPHI_RAISE'?'Delphi · '+(f.message_literal||'訊息由執行期提供'):'Oracle '+f.error_number}
function fields(c,v){
 const f=c.fields;
 let arr=c.type==='CODE'?[['限定名稱',c.name],['語言',f.language],['實作類型',c.name.includes('.$')?'生命週期區段':kinds[f.kind]],['宣告',f.signature_raw]]:
 c.type==='DATA'?[['物件名稱',f.raw_name],['引用範圍',f.reference_scope],['Owner',f.owner],['資料庫物件類型',f.object_type],['解析狀態',f.resolution]]:
 f.mechanism==='DELPHI_RAISE'?[['例外及訊息來源',c.name],['實際訊息',f.message_literal||'需執行期日誌'],['可能觸發條件',f.guard_raw]]:[['訊息',f.message_literal],['Oracle 錯誤碼',f.error_number],['觸發條件',f.guard_raw],['拋錯方式',f.mechanism],['出現序號',f.site_no]];
 const dl=a=>'<dl>'+a.map(([k,t])=>'<div><dt>'+k+'</dt><dd>'+esc(t??'未確認')+'</dd></div>').join('')+'</dl>';
 return '<div class="info">'+dl(arr)+'<details><summary>識別碼與來源指紋</summary>'+dl([['卡片 UID',c.uid],['比對鍵',c.match_key],['檔案 SHA-256',v.sha256],['版本',s.revision],['快照',s.snapshot],['Schema',d.schema_version]])+'</details></div>'
}
function relation(e){
 const peer=other(e),r=record(),v=ev(e),a=sql.get(e.id);
 const line=`<strong>${esc(catalog.get(e.src)?.name||e.event)}</strong>　${verbs[e.kind]} → <strong>${esc(catalog.get(e.dst).name)}</strong>`;
 return `<div class="info"><div class="pair"><span class="tag ${e.resolution==='STATIC'?'verified':'caution'}">${status(e)}</span><span>${line}</span></div>${e.literal?'<code>'+esc(e.literal)+'</code>':''}${e.resolution!=='STATIC'?'<p class="quiet">請核對服務、Schema 及實際路由，名稱符合仍不足以證明正式環境的呼叫對象。</p>':''}${a?'<p>'+esc(a.method)+' · 參數 '+a.sql_arg+' · '+esc(a.service)+' · '+esc(a.rule_id)+'</p><code>'+esc(a.sql_text)+'</code>':''}</div>${code(v)}
 <div class="review"><small>${r.source?'這段證據符合關聯嗎？':'先完成右側的來源核對，再記錄判斷。'}</small>
 <button data-vote="ok" aria-pressed="${r.votes[e.id]==='ok'}" ${r.source?'':'disabled'}>符合</button>
 <button data-vote="issue" aria-pressed="${r.votes[e.id]==='issue'}" ${r.source?'':'disabled'}>有疑義</button>
 ${peer?'<button class="flat right" data-card="'+peer.id+'">開啟 '+peer.id+' '+icon('arrow',14)+'</button>':''}</div>`
}
function inspect(){
 const c=get(),el=$('inspector');
 visibleCode='';
 $('views').innerHTML=Object.entries({source:'原始碼',links:'關聯證據 '+rows().length,fields:'卡片欄位'}).map(([k,t])=>`<button data-view="${k}" aria-pressed="${k===view}">${t}</button>`).join('');
 if(!c||c.type==='GAP'){el.innerHTML='<div class="info">'+(c?loc(c)+'<p>'+esc(c.name)+'</p>':'沒有卡片。')+'</div>';$('copy').hidden=true;$('views').innerHTML='缺口與來源';return}
 const v=here(),es=rows();
 if(view==='fields')el.innerHTML=fields(c,v);
 if(view==='source'){
  const f=c.fields;
  const tip=c.type==='DATA'?(f.object_type==='DYNAMIC'?'資料卡代表動態運算式，表名與實際使用分支待執行期核對。':'這是 SQL 引用的名稱，Owner 和物件類型仍待確認。可在關聯證據查看各次讀寫。'):c.type==='ERROR'?esc(errorLabel(f))+'　·　觸發條件　'+esc(f.guard_raw||'未辨識'):'底色標示此卡片的直接關聯證據。';
  el.innerHTML=code(v,es.map(ev))+'<div class="tip">'+tip+'</div>'
 }
 if(view==='links'){
  const current=es.find(x=>x.id===focus)||es[0];focus=current?.id;
  el.innerHTML=current?'<div class="edgeTable">'+es.map(edgeRow).join('')+'</div>'+relation(current):'<div class="info">沒有直接關聯可核對。確認來源後可以留下結論。</div>';
  const cur=el.querySelector('[aria-pressed=true]');if(cur)cur.parentNode.scrollTop=cur.offsetTop-cur.parentNode.offsetTop
 }
 $('copy').hidden=!visibleCode
}
function sop(){
 const c=get(),box=$('sop');
 const title='<div class="taskhead"><strong>卡片核對</strong><span class="tag">SOP</span></div>';
 if(!c||c.type==='GAP'){box.innerHTML=title+'<p>解析缺口需回到原始檔或 Parser 報告檢查，這裡不列為已完成卡片。</p>';return}
 const r=record(),es=rows(),n=es.filter(v=>r.votes[v.id]).length,issue=Object.values(r.votes).includes('issue');
 const step=!r.source?0:n<es.length?1:!r.saved?2:3;
 const unit=(i,label,desc,html)=>`<button class="step ${step>i?'ok':step===i?'on':''}" data-step="${i}"><span class="num">${step>i?icon('check',15):'0'+(i+1)}</span>${label}<span class="right">${i===1?n+' / '+es.length:step>i?'已完成':step===i?'進行中':'待處理'}</span></button><div class="sbody ${i===2?'last':''}">${desc}${html}</div>`;
 const summary=c.type==='CODE'?'比對宣告、實作範圍和來源行號。':c.type==='DATA'?'比對 SQL 中的名稱，另查實際物件與 Owner。':'確認錯誤碼、訊息及拋錯條件。';
 const wait=es.filter(e=>e.resolution!=='STATIC').length;
 const notes=`<input id="author" maxlength="80" placeholder="核對人姓名或帳號" aria-label="核對人" value="${esc(r.author)}"><select id="decision" aria-label="結論"><option value="">選擇核對結果</option><option value="ok" ${issue?'disabled':''} ${r.decision==='ok'?'selected':''}>符合原始碼</option><option value="issue" ${r.decision==='issue'?'selected':''}>需要追查</option></select><textarea maxlength="1200" id="note" aria-label="核對說明" placeholder="需要追查時請補充原因">${esc(r.note)}</textarea><button class="solid" id="finish">完成核對</button>`;
 box.innerHTML=title+'<p>'+c.id+'　·　'+esc(c.name)+'</p><div class="track">'+[0,1,2].map(i=>'<i class="'+(step>i?'done':'')+'"></i>').join('')+'</div>'+
 unit(0,'比對原始碼',summary,!r.source?(view==='source'?'<button class="solid" id="verify">已查看來源 '+icon('check',15)+'</button>':'<button data-view="source">查看原始碼</button>'):'')+
 unit(1,'確認關聯',es.length?'逐筆確認方向與操作。'+(wait?'含 '+wait+' 筆候選關聯。':''):'此卡沒有直接關聯。',step===1?'<button id="verifyNext" class="solid">核對下一筆 '+icon('arrow',14)+'</button>':'')+
 unit(2,'記錄結論',step===3?esc(r.author)+' · '+(r.decision==='ok'?'符合原始碼':'需要追查')+'<br>'+esc(r.note):issue?'已有疑義，請記錄需追查的原因。':'保留核對結果和待追查事項。',step===2?notes:step===3?'<button id="edit">編輯紀錄</button><button id="nextCard" class="solid">下一張未核對卡</button>':'')+
 '<div class="hint">'+icon('help',16)+'<div><b>'+({CODE:'追查呼叫路徑',DATA:'辨識存取行為',ERROR:'回查觸發點'}[c.type])+'</b>'+({CODE:'點連線上的動作查看證據，點卡片切換到該物件。',DATA:'同一名稱可能屬於不同 Schema。讀取與更新須分別核對。',ERROR:'沿著拋錯連線回到程式卡，可查看同一段程序中的資料操作。'}[c.type])+'</div></div>'+
 '<div class="info"><small>'+(persist?'紀錄留在目前瀏覽器。':'目前僅暫存於分頁。')+'換機或重啟前請匯出核對檔。</small><div class="mobile"><button class="flat" data-tool="load">載入核對檔</button><button class="flat" data-tool="save">匯出卡片</button></div></div>';
 for(const k of ['note','author','decision'])if($(k))$(k).oninput=()=>{r[k]=$(k).value;store()}
}
let routeChoice=bench?routes.find(x=>x.branch==='ngSQLite'&&x.setting==='spEmptyTable'):null;
function showRoutes(){
 const panel=$('routePanel');
 const list=routes.filter(x=>[x.entry,x.getter,x.config,x.executor,x.ref].includes(id)||links.get(x.executor).some(e=>e.kind==='RAISES'&&e.dst===id));
 panel.hidden=!list.length;
 if(!list.length)return;
 if(!list.includes(routeChoice))routeChoice=list.find(x=>x.branch===routeChoice?.branch)||list[0];
 const r=routeChoice,at=k=>evidence.get(r[k]),cs=k=>catalog.get(r[k]);
 const tile=(label,c,pos)=>'<button data-trace="'+c.id+'" class="'+c.type+'" aria-pressed="'+(id===c.id)+'"><small>'+label+' · '+c.id+'</small><strong>'+esc(c.name)+'</strong><small>'+loc(pos)+'</small></button>';
 const errors=links.get(r.executor).filter(e=>e.src===r.executor&&e.kind==='RAISES');
 const proof=(label,v)=>'<div class="routeLine"><span>'+esc(label)+' · '+v.start_line+'</span><code>'+esc(v.snippet.trim())+'</code></div>';
 panel.innerHTML='<div class="pair"><strong>SQL 來源追蹤</strong><span class="tag caution">候選路徑</span><select class="right" id="chooseRoute" aria-label="切換候選分支">'+list.map((x,i)=>'<option value="'+i+'" '+(x===r?'selected':'')+'>'+esc(x.branch+' · '+x.setting)+' L'+evidence.get(x.call_ev).start_line+'</option>').join('')+'</select></div>'+
 '<div class="rTitle">'+esc(captions.get(r.entry)?.[0]||cs('entry').name)+'　→　<code>'+esc(r.prefix+cs('ref').name.split(' · ')[0])+'</code></div>'+
 '<div class="routeRows">'+tile('畫面操作',cs('entry'),at('call_ev'))+tile('取設定值',cs('getter'),ev(cs('getter')))+tile('分支賦值',cs('config'),at('assignment_ev'))+tile('執行 SQL',cs('executor'),ev(cs('executor')))+tile('動態物件',cs('ref'),at('call_ev'))+errors.map(e=>tile('拋出例外',otherOf(e),ev(e))).join('')+'</div>'+
 '<p class="quiet">分支由你選擇，實際連線與表名需查日誌。下方關聯圖保留全部分支。</p>'+
 '<details id="proof"><summary>核對原始碼與例外條件</summary>'+proof('組合 SQL',at('call_ev'))+proof('設定值',at('assignment_ev'))+proof('建立連線',at('factory_ev'))+errors.map(e=>proof(otherOf(e).fields.guard_raw||'條件待確認',ev(e))).join('')+'</details>';
 $('chooseRoute').onchange=e=>{routeChoice=list[+e.target.value];showRoutes()}
}
function otherOf(e){return catalog.get(e.dst)}

function render(){
 const route=location.pathname.match(/^\/api\/([a-f0-9]{32})\/study(?:\/(tree|ast|builtin))?$/);
 if(route&&location.protocol!=='file:'){
  let a=$('semLink');
  if(!a){a=document.createElement('a');a.id='semLink';a.textContent='語意卡與證據 ↗';a.target='_blank';a.rel='noopener';$('scope').append(a)}
  let flow=$('visualLink');
  if(!flow){flow=document.createElement('a');flow.id='visualLink';flow.textContent='互動流程圖 ↗';flow.target='_blank';flow.rel='noopener';$('scope').append(flow)}
  flow.hidden=!get()||get().type==='GAP';flow.href='/api/'+route[1]+'/map/'+(route[2]||'primary')+'#'+encodeURIComponent(id);
  a.hidden=!get()||get().type==='GAP';a.href='/semantic#'+route[1]+'/'+(route[2]||'primary')+'/'+encodeURIComponent(id);
 }
 showRoutes();
 $('mobileReview').hidden=!get()||get().type==='GAP';index();network();inspect();sop();storageLabel()
}
function choose(key,remember=true){
 if(!catalog.has(key))return;
 if(remember&&id&&id!==key)stack.push(id);
 id=key;page=0;view='source';focus=null;collapsed.delete(get().type);$('find').value='';if(narrow())fold(true);
 render();
 const active=$('list').querySelector('[aria-current=true]');
 if(active)active.scrollIntoView({block:'nearest'});
 if(narrow()||$('middle').getBoundingClientRect().top<0)$('middle').scrollIntoView({block:'start'})
}
function openView(v,k,jump=true){
 view=v;focus=k??null;inspect();sop();
 if(jump)$('viewer').scrollIntoView({block:'nearest'})
}
function next(){
 const r=record(),todo=rows().find(e=>!r.votes[e.id]);
 if(todo)openView('links',todo.id);
 else{inspect();sop();$('sop').scrollIntoView({block:'nearest'});say('已核對全部關聯，請記錄結論。')}
}
function download(name,data){
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('button');if(!b||b.disabled)return;
 const a=b.dataset;
 if(a.trace){choose(a.trace);$('routePanel').scrollIntoView({block:'nearest'});return}
 if(a.version){if((a.version==='fixed')!==fixed){location.hash=a.version;location.reload()}return}
 if(a.tool)return $(a.tool).click();
 if(a.card)return choose(a.card);
 if(a.view)return openView(a.view);
 if(a.edge)return openView('links',a.edge);
 if(a.page){page+=Number(a.page);network();return}
 if(a.stat==='graph'||a.mode||['tableBtn','graphBtn'].includes(b.id)){mode=b.id==='graphBtn'?'graph':'table';network();return}
 if(a.stat){
  if(!allOf(a.stat).length)return say('這次掃描沒有此類卡片。');
  collapsed=new Set(Object.keys(types).filter(k=>k!==a.stat));choose(allOf(a.stat)[0].id);return
 }
 if(a.toggle){if(collapsed.has(a.toggle))collapsed.delete(a.toggle);else collapsed.add(a.toggle);index();return}
 if(a.more!==undefined){limit+=80;index();return}
 if(a.vote&&record().source&&focus){
  const r=record();r.votes[focus]=a.vote;r.saved='';
  if(a.vote==='issue')r.decision='issue';
  store();index();network();next();return
 }
 if(a.step==='0')return openView('source');
 if(a.step==='1')return openView('links');
 if(b.id==='mobileReview'){$('sop').scrollIntoView({block:'start'});return}
 if(a.step==='2'){if($('author'))$('author').focus();else if(!record().saved)say('請先完成來源和關聯核對。');return}
 switch(b.id){
  case 'verify':record().source=true;store();next();break;
  case 'verifyNext':next();break;
  case 'finish':{
   const r=record();
   if(!r.author.trim()||!r.decision||r.decision==='issue'&&!r.note.trim())return say('請填寫核對人、結論與需要追查的原因。');
   if(!r.source||rows().some(x=>!r.votes[x.id])||r.decision==='ok'&&Object.values(r.votes).includes('issue'))return say('請檢查來源和關聯紀錄。');
   r.saved=new Date().toISOString();store();render();say('已記錄本卡核對結果。');break
  }
  case 'edit':record().saved='';store();render();break;
  case 'nextCard':{const item=d.cards.find(c=>!records[c.id]?.saved);if(item)choose(item.id);else say('所有卡片都已完成核對。');break}
  case 'back':if(stack.length)choose(stack.pop(),false);break;
  case 'fold':fold(!$('catalogBody').hidden);break;
  case 'save':download('layer1.json',d);break;
  case 'load':$('file').click();break;
  case 'export':download('Review-'+s.snapshot.slice(0,10)+'.json',{format:'CodeCards.Review.1',scope:s,records});break;
  case 'copy':
   try{await navigator.clipboard.writeText(visibleCode);say('已複製原始碼。')}
   catch{const rng=document.createRange();rng.selectNodeContents($('inspector').querySelector('pre'));getSelection().removeAllRanges();getSelection().addRange(rng);say('已選取內容，請使用系統複製。')}
 }
});
$('file').onchange=async e=>{
 const f=e.target.files[0];if(!f)return;
 try{
  const x=JSON.parse(await f.text());if(x.format!=='CodeCards.Review.1'||x.scope.snapshot!==s.snapshot)throw Error();
  const v=validate(x.records);
  if(confirm('載入同一快照的核對檔，會取代目前的核對結果。')){records=v;store();render();say('核對檔已載入。')}
 }catch{say('無法載入，請確認核對檔格式與來源快照一致。')}
 e.target.value=''
};
$('find').oninput=()=>{collapsed.clear();limit=80;index();$('list').scrollTop=0};
if(bench){
 const r=$('bench'), fmt=n=>n.toLocaleString('en-US'),idx=Number(fixed);
 const rows=bench.sides[idx],m=rows[0],a=m.old,b=m.new;
 const tile=(t,x,y)=>'<div><small>'+t+'</small><div><b>'+fmt(x)+'</b> → <strong>'+fmt(y)+'</strong></div></div>';
 r.hidden=false;
 r.innerHTML='<div class="benchTop"><div><small>HEIDISQL　 /　#1557　 ·　離線回歸實測</small><h2>SQLite 清空資料表失敗</h2></div><div class="pair"><button data-version="original" aria-pressed="'+!fixed+'">修復前 2101c73b</button><button data-version="fixed" aria-pressed="'+fixed+'">修復後 8bab9bfa</button></div></div>'+
 '<div class="benchTiles">'+tile('可判讀 Pascal 檔 / 212',212-a.unknown,212-b.unknown)+tile('程式卡',a.code,b.code)+tile('動態資料引用',a.data,b.data)+tile('Delphi 錯誤卡',a.error,b.error)+tile('本案 SQL 分支',a.branches,b.branches)+'</div>'+
 '<div class="benchFoot"><span>CodeCards 2.0 → 2.1　·　兩版均開啟前處理，主結果為 Tree-sitter Pascal。</span><details><summary>三套 Parser 與 SQL 實測</summary><div class="benchScroll"><table><thead><tr><th>解析器</th><th>程式卡</th><th>關聯</th><th>本案方法</th><th>SQL 分支</th></tr></thead><tbody>'+rows.map(x=>'<tr><td>'+esc(x.label)+'</td>'+['code','edges','methods','branches'].map(k=>'<td>'+fmt(x.old[k])+' → '+fmt(x.new[k])+'</td>').join('')+'</tr>').join('')+'</tbody></table></div><p>舊版因 const.inc 略過兩個核心 Unit。新版共 '+b.unknown+' 個 Pascal 檔仍無法判定覆蓋率。資料卡是各分支的動態引用，並非已確認的實體表。三套 Parser 共用關聯分析。</p><p><b>SQLite '+esc(m.sql.sqlite)+' 記憶體實測</b>　測試表各 3 筆，另外比對表結構及對照表。未啟動 Windows 客戶端。</p>'+m.sql.tests.map(x=>'<p><code>'+esc(x.sql)+'</code>　'+x.rows.join(' → ')+' 筆　'+esc(x.error||'成功')+'</p>').join('')+'<p>這是已儲存的測試紀錄。重跑請在 Layer1 執行 <code>sh Start-Ubuntu.sh --issue-1557</code>。</p><a href="https://github.com/HeidiSQL/HeidiSQL/issues/1557" target="_blank" rel="noopener">工單 ↗</a>　<a href="https://github.com/HeidiSQL/HeidiSQL/commit/8bab9bfa76ad4d6e1ac9ee6b38a375df598d4e52" target="_blank" rel="noopener">修復提交 ↗</a></details></div>'+
 '<div class="sqlResult"><b>SQLite 實測</b>　<code>'+esc(m.sql.tests[0].sql)+'</code>　<b>'+m.sql.tests[0].rows.join(' → ')+' 筆</b>　'+esc(m.sql.tests[0].error||'成功清空，表結構保留')+'</div>';
 id=m.sql.route.entry;
}

if(!bench && catalog.has(location.hash.slice(1)))id=location.hash.slice(1);
header();render();window.addEventListener('resize',draw);if(window.ResizeObserver)new ResizeObserver(draw).observe($('network'));


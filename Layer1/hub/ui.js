'use strict';
const $=id=>document.getElementById(id), esc=v=>String(v??'').replace(/[<>"'&]/g,c=>'&#'+c.charCodeAt(0)+';');
let s={},sid=0,snap=0,tab='cards',q='',uid='',kind='',start=0,poll,timer,last=0,consent;
const roles={owner:'管理員',editor:'編輯者',reviewer:'審核者',reader:'讀者'};
const live=()=>s.systems.find(x=>x.id===sid)?.live;
const admin=()=>s.role==='owner', edit=()=>admin()||s.role==='editor', review=()=>s.role!=='reader'&&latest(), latest=()=>!snap||snap===s.history[0]?.id;
const b=(a,t,k='',cls='quiet')=>'<button type="button" class="'+cls+'" data-act="'+a+'" data-key="'+esc(k)+'">'+esc(t)+'</button>';
const button=t=>'<button class="primary">'+t+'</button>';
const input=(k,p,attr='required')=>'<input name="'+k+'" aria-label="'+p+'" placeholder="'+p+'" '+attr+'>';
const card=(title,body)=>'<article><h2>'+title+'</h2>'+body+'</article>';
const row=html=>'<div class="row">'+html+'</div>';
const form=(a,html)=>'<form data-action="'+a+'">'+html+'</form>';
const options=(pairs,selected)=>pairs.map(([v,t])=>'<option value="'+esc(v)+'" '+(v==selected?'selected':'')+'>'+esc(t)+'</option>').join('');
const table=(head,lines)=>lines.length?'<table><thead><tr>'+head.map(t=>'<th>'+t+'</th>').join('')+'</tr></thead><tbody>'+lines.map(l=>'<tr>'+l.map(t=>'<td>'+t+'</td>').join('')+'</tr>').join('')+'</tbody></table>':'<p>目前沒有資料</p>';
const pre=v=>'<pre>'+esc(v)+'</pre>',badge=(t,cls='')=>'<span class="tag '+cls+'">'+esc(t)+'</span>';
const link=d=>'<a target="_blank" rel="noopener noreferrer" href="'+esc(d.url)+'">'+esc(d.title)+' ↗</a>';
const show=html=>{$('body').innerHTML=html;$('dialog').showModal()};
function note(t){clearTimeout(timer);$('status').hidden=false;$('status').textContent=t;timer=setTimeout(()=>$('status').hidden=true,6000)}
async function api(action,params={}){
 const r=await fetch('/api/hub',{method:'POST',headers:{'Content-Type':'application/json','X-Hub-Token':document.querySelector('meta[name=hub]').content},body:JSON.stringify({action,sid,...params})});
 const d=await r.json();
 if(r.status===403&&action==='state'){login();return null}
 if(!r.ok)throw Error(d.error||'請求失敗');
 return d
}
function login(){
 $('top').innerHTML=$('tabs').innerHTML=$('who').innerHTML='';
 $('view').innerHTML='<article class="login"><h1>登入團隊工作區</h1><p>使用管理員發給你的本機帳號與登入金鑰。管理員請由 Studio 首頁登入。</p>'+form('login',input('name','帳號')+input('secret','登入金鑰','type="password" required')+button('登入'))+'</article>'
}
let sqlGroup='',sqlOffset=0,textOffset=0;
function clearPaging(){sqlGroup='';sqlOffset=textOffset=0}
function sourceSection(){
 const page=s.sourceMatches;
 if(!q||uid||kind)return '';
 if(!s.source_ready)return card('原文搜尋','此快照尚無全文索引，請重新索引分支或重新分析並匯入。');
 if(!page||!page.items.length)return '';
 return '<article class="rawMatches"><details '+(s.total?'':'open')+'><summary>原文命中 · '+(page.offset+1)+'–'+(page.offset+page.items.length)+(page.more?'＋':'')+' 行</summary>'+
 '<p>同一版本的原始碼文字，包含註解和未建卡的行。這些文字不構成資料表關聯。</p>'+
 page.items.map(r=>'<section><strong>'+esc(r.file)+' · L'+r.line+'</strong>'+pre(r.text)+'</section>').join('')+
 row((page.offset?b('textOffset','上一頁',page.offset-30):'')+(page.more?b('textOffset','下一頁',page.offset+30):''))+'</details></article>'
}
function sqlPanel(){
 const data=s.sqlCoverage;
 if(!data)return card('C# SQL 解析覆蓋率','此快照尚無 SQL 報告，請重新索引或重新分析並匯入。');
 const t=data.summary,labels={parsed:'已解析',candidate:'候選',unresolved:'未解析'};
 const filters=[['','全部',t.total],...Object.entries(labels).map(([k,v])=>[k,v,t[k]])];
 return card('C# SQL 解析覆蓋率　'+(t.percent===null?'—':t.percent+'%'),
  '<p>完整解析 '+t.parsed+' / '+t.total+' 組 SQL 呼叫與路徑。分母是已偵測的 SQL，不含程序名稱。展開可核對來源、靜態推導與原因。</p>'+
  row(filters.map(([k,v,n])=>b('sqlGroup',v+' '+n,k,k===sqlGroup?'primary':'quiet')).join(''))+
  '<div class="sqlSites">'+data.sites.map(r=>'<details><summary>'+badge(labels[r.status],r.status==='parsed'?'pass':r.status==='unresolved'?'fail':'')+
  ' <b>'+esc(r.file)+' · L'+r.line+'</b>　'+esc(r.method)+'　<small>'+esc(r.refs.map(a=>a.kind+' '+a.name+(a.alias?' ('+a.alias+')':'')).join(' · '))+
  '</small></summary><p>'+esc(r.reasons.join(' · ')||'已建立靜態關聯')+'</p><small>'+
  r.trace.map(t=>esc(t.method)+' · '+esc(t.file)+' L'+t.line).join(' → ')+'</small>'+pre(r.sql)+
  row(r.refs.map(a=>b('lookupTable','查詢 '+a.name,a.name)).join(''))+'</details>').join('')+'</div>'+
  row((sqlOffset?b('sqlOffset','上一頁',sqlOffset-30):'')+(sqlOffset+30<data.total?b('sqlOffset','下一頁',sqlOffset+30):'')))
}

function reset(){clearPaging();snap=start=0;q=kind=uid=''}
async function load(){
 clearTimeout(poll);let n=++last;
 const data=await api('state',{snap,q,uid,kind,start,textOffset,sqlPanel:tab==='quality',group:sqlGroup,offset:sqlOffset,patterns:tab==='patterns',summaryOnly:['fleet','agents','systems','users'].includes(tab)});
 if(!data||n!==last)return;
 s=data;sid=s.sid;
 if(!s.systems.length&&tab!=='fleet')tab='systems';
 if(tab==='fleet'){
  fleetPage=await api('fleet',filters);
  if(n!==last)return
 }
 $('who').innerHTML=badge(roles[s.role])+' '+esc(s.actor)+(admin()?'<a href="/">回 Studio</a>':b('logout','登出'));
 $('top').innerHTML='<div class="row ocean"><div><small>CODECARDS　/　TEAM</small><h1>團隊工作區</h1></div><div class="row">'+
 (sid?'<select id="system" aria-label="選擇系統">'+options(s.systems.map(x=>[x.id,x.name+' · '+x.site+' / '+x.branch]),sid)+'</select>':'')+
 (s.history.length?'<select id="version" aria-label="檢視版本">'+options(s.history.map((x,i)=>[i?x.id:0,(i?'#'+x.id:'最新')+' · '+x.rev.slice(0,8)+' · '+x.created.slice(5,16)]),snap)+'</select>':'')+
 (edit()&&live()?b('sync','重新索引','','primary'):'')+'</div></div>';
 const tabs={cards:'工單與卡片',...(s.knowledge_summary?{knowledge:'Code → Card'}:{}),quality:'建卡品質',docs:'文件對應',patterns:'共用規則',systems:'系統與佇列',fleet:'系統總覽',...(admin()&&sid?{agents:'Expert Agent'}:{}),...(s.role!=='reader'&&sid?{guard:'安全與接手'}:{}),...(admin()?{users:'帳號權限'}:{})};
 if(!(tab in tabs))tab='cards';
 $('tabs').innerHTML=Object.entries(tabs).map(([k,v])=>b('tab',v,k,k===tab?'on':'')).join('');
 $('tabs').querySelector('.on').setAttribute('aria-current','page');
 $('view').innerHTML=(s.busy?'<p>正在建立索引，完成前保留上次結果。 '+b('refresh','更新狀態')+'</p>':'')+
 (!s.snap&&['quality','cards'].includes(tab)?card('尚無索引','請至「系統與佇列」登錄 Git 專案或查看進度。'):{knowledge:()=>'<article id="knowledgeView"></article>',cards,quality,docs,patterns,systems,users,guard,fleet,agents}[tab]());
 if(tab==='knowledge'){
  const report=await api('knowledge',{snap:s.snap});
  if(n!==last)return;
  if(report.summary)window.ccKnowledge($('knowledgeView'),report,null,true)
 }
 if(s.busy)poll=setTimeout(function tick(){if(document.querySelector('input:focus,textarea:focus,select:focus,dialog[open]')||Array.from(document.forms).some(f=>Array.from(f.elements).some(x=>x.value!==x.defaultValue&&['INPUT','TEXTAREA'].includes(x.tagName))))poll=setTimeout(tick,2500);else load().catch(e=>note(e.message))},2500)
}
const modeLabel=g=>({locked:'待驗證',ready:'唯讀問答已啟用',paused:'已暫停'})[g.status];
function guardBar(){
 const g=s.guard;
 return '<div class="guardBar '+g.status+'">'+badge(modeLabel(g))+
 '<span class="grow">模型僅能提供判讀草稿。查卡不需模型。</span>'+
 b('tab','安全與接手'+(g.open?' · '+g.open:''),'guard')+
 (admin()&&g.status==='ready'?b('pause','暫停問答','','stop'):'')+'</div>'
}
function auditRows(events){
 return table(['時間與人員','決策與原因','追蹤資訊'],events.map(x=>[
 esc(x.created.slice(0,19).replace('T',' '))+'<br>'+esc(x.actor),
 badge(esc(x.event))+' '+esc(x.reason),
 '<details><summary>#'+x.snap+' · '+esc(x.rev.slice(0,10))+'</summary>'+esc(x.model||'本機')+' · v'+esc(x.policy)+'<br><code>'+esc(x.trace)+'</code>'+
 x.refs.map(r=>'<br>'+esc(r.file)+' · L'+r.line+' · '+esc(r.id)).join('')+'</details>']))
}
function guard(){
 const g=s.guard;
 const controls=admin()?'<p>問答只適用於這個系統的最新快照。重新啟動、換版、變更模型或修改評卡、正解與文件對應後要重新驗證。</p>'+
 '<div class="checks"><div><strong>01　工單回歸</strong><p>'+g.cases+' 筆標註。至少一筆，全部正解須進入前五名。</p>'+(g.cases?b('evaluate','檢視回歸'):b('tab','前往搜尋並標註','cards'))+'</div>'+
 '<div><strong>02　合成測試</strong><p>只送出虛構範例。答案與引用皆須符合預期。</p>'+(g.url?'<code>'+esc(g.model)+'</code>':'<a href="/">先到工作區設定連接模型 ↗</a>')+'</div>'+
 '<div><strong>03　逐次確認</strong><p>每次送出前預覽證據。確認效期五分鐘，只能使用一次。</p>'+b('tab','回工單查卡','cards')+'</div></div>'+
 row((g.url&&g.snap&&latest()?b('qualify','驗證並啟用','','primary'):'')+b('pause','暫停問答','','stop'))+
 '<small>暫停會阻止後續送出並丟棄晚到的回覆。已傳送的內容無法撤回。此開關僅適用於團隊問答。</small>':'<p>可依下方證據接手處理。只有管理員可以啟用或暫停團隊問答。</p>';
 return card('團隊問答　'+badge(modeLabel(g)),controls)+card('人工接手　'+g.open+' 件未結案',
 '<p>顯示本系統所有未結案與最近 15 筆已結案紀錄。點擊檔名查看交接當下的卡片。</p>'+b('refresh','更新清單')+
 (g.tasks.map(t=>{
 const canView=s.history.some(h=>h.id===t.snap);
 const controls=t.status==='open'?b('claim','認領',t.id,'primary'):t.status==='claimed'&&(admin()||s.actor===t.assignee)?b('finish','填寫處理結果',t.id):'';
 return '<section class="handoff">'+row(badge(({open:'待接手',claimed:'處理中',closed:'已結案'})[t.status],t.status==='open'?'ERROR':'')+
 '<strong class="grow">#'+t.id+'　'+esc(t.summary||t.reason)+'</strong>'+esc(t.assignee)+controls)+
 (t.summary?'<p>'+esc(t.reason)+'</p>':'')+'<small>'+esc(t.created.slice(0,19).replace('T',' '))+'　版本 '+esc(t.rev.slice(0,10))+'　追蹤碼 '+esc(t.trace)+'</small>'+
 row(t.refs.map(r=>canView?b('evidence',r.file+' · L'+r.line,t.snap+':'+r.id):esc(r.file)+' · L'+r.line+'（超出近期清單）').join(''))+
 (t.note?'<p>處理結果　'+esc(t.note)+' · '+esc(t.closed.slice(0,19))+'</p>':'')+'</section>'
 }).join('')||'<p>還沒有接手單。</p>'))+
 (admin()?card('問答決策紀錄',auditRows(g.events)+(g.events.length===40?b('older','查看更早紀錄',g.events.at(-1).id):'')):'')
}
function decision(d){
 const human=d.outcome==='handoff';
 const html='<h2>'+(human?'已交由人工判讀 · #'+d.task:d.outcome==='ready'?'已通過驗證':'未放行')+'</h2><p>'+
 esc(d.reason||'請回工單檢查要送出的證據。')+'</p>'+(human?'<p>追蹤碼　'+esc(d.trace)+'</p>':'')+b('queue','查看安全與接手','','primary');
 if($('dialog').open)$('body').innerHTML=html;else show(html)
}
let pendingCall=0;
$('dialog').addEventListener('close',()=>{pendingCall++;consent=null;pendingCsv=null;$('body').replaceChildren()});
async function guarded(action,params){
 const request=++pendingCall;
 $('body').innerHTML='<h2>等待模型回覆…</h2><p>可以暫停本系統的團隊問答並丟棄尚未顯示的回覆。</p>'+b('pause','暫停問答','','stop');
 try{
   const d=await api(action,params);
   if(request!==pendingCall||!$('dialog').open)return;
   if(d.outcome!=='draft')decision(d);
   else $('body').innerHTML='<h2>判讀草稿 · 需人工確認</h2><p>僅核對引用 ID，請對照原始碼。沒有執行任何系統操作。</p>'+pre(d.answer)+row(d.citations.map(i=>b('open',i,i)).join('')+b('manual','交給人工'))+'<small>追蹤碼　'+esc(d.trace)+'</small>';
   await load()
 }catch(e){if(request===pendingCall)$('body').textContent=e.message}
}

function cards(){
 let html=card('從工單追查程式',(s.role!=='reader'?guardBar():'')+form('search',input('q','輸入錯誤碼、方法、資料表、按鈕標題或工單關鍵字','maxlength="500" value="'+esc(q)+'"')+'<select aria-label="類別" name="kind">'+options([['','全部類別'],['CODE','程式卡'],['DATA','資料卡'],['ERROR','錯誤卡'],['orphan','無關聯'],['fail','人工判錯'],['pass','人工通過'],['open','尚未審核']],kind)+'</select>'+button('搜尋')+b('all','清除'))+
 row('<span class="grow">'+(uid?'關聯卡片 '+b('back','返回清單'):q?'相關結果 · 最多 20 筆':'共 '+s.total+' 張')+'　<small>'+esc(s.rev.slice(0,12))+'</small></span>'+(review()&&q?b('manual','交給人工'):'')+(admin()&&q&&latest()&&!uid&&!kind?'<input id="ticket" aria-label="工單編號" placeholder="INC-123（選填）" maxlength="60">'+b('preview','預覽地端 LLM 提問'):'')+(s.cases?b('evaluate','測試 Top 5 · '+s.cases):''))+
 s.docs.filter(d=>!d.uid).map(link).join('　'));
 html+=sourceSection();
 if(!s.total&&s.sourceMatches?.items?.length)return html;
 if(!s.total)return html+card('找不到符合條件的卡片','請換個關鍵字，或到建卡品質查看未涵蓋的候選行。');
 for(const c of s.cards){
 const id=c.id;
 html+='<article class="evidence" data-kind="'+esc(c.kind)+'">'+row(badge(c.kind,c.kind)+'<strong class="grow">'+esc(c.name)+'</strong>'+(c.status?badge((c.status==='pass'?'正確':'有誤')+' · '+c.by,c.status):'')+
 (review()?b('pass','正確',id)+b('fail','有誤',id):''))+
 row('<small class="grow">'+esc(c.file)+' · L'+c.line+'–'+c.end+'　<code>'+esc(id)+'</code></small>'+b('copy','複製片段',id)).replace('class="row"','class="row location"')+
 (c.why?'<p class="match">'+esc(c.why.join('　·　'))+'</p>':'')+(c.titles||[]).map(formTitle).join('')+pre(c.text)+
 row(b('trace','資料流與影響',id,'primary')+b('feedback','審核履歷',id))+
 row(c.links.slice(0,40).map(l=>b('open',l.rel+' '+l.name,l.id)).join('')+(c.links.length>40?'另有 '+(c.links.length-40)+' 條關聯':'')+s.docs.filter(d=>d.uid===id).map(link).join('')+(edit()&&latest()?b('map','＋ 對應文件',id):'')+(review()&&q?b('case','設為此工單正解',id):''))+'</article>'
 }
 return html+row((start?b('prev','上一頁'):'')+(start+25<s.total?b('next','下一頁'):''))
}
function quality(){
 const ratio=([a,n])=>n?Math.round(a/n*100)+'%':'—', pass=s.review.pass||0, reviewed=pass+(s.review.fail||0);
 return '<div class="stats">'+Object.entries(s.coverage).map(([k,v])=>card(({CODE:'方法',DATA:'SQL',ERROR:'錯誤',LINK:'有關聯卡片'})[k],'<strong>'+ratio(v)+'</strong><progress max="'+(v[1]||1)+'" value="'+v[0]+'"></progress>'+v.join(' / '))).join('')+card('人工判正確','<strong>'+ratio([pass,reviewed])+'</strong>'+pass+' / '+reviewed+' 已審')+'</div>'+
 '<p>前三項以解析結果與候選行規則合併計算，不代表全部程式行或語意正確率。'+s.files+' 個檔案，重用 '+s.reused+' 個，'+s.edges+' 條關聯。'+b('orphans','查看無關聯卡片')+'</p>'+
 sqlPanel()+auditPanel()+card('解析器比較',table(['解析器','符號數','累計 ms','診斷數'],Object.entries(s.parsers).map(([k,v])=>[esc(k),...(v||['未就緒','—','—'])]))+'<small>跨檔加總，含快取初次解析所需時間。SQL 文字規則另計。</small>')+
 card('版本趨勢',table(['版本','卡片','異動','缺口','方法','SQL','錯誤','規則數'],s.history.map(x=>[b('snap','#'+x.id+' · '+x.rev.slice(0,8),x.id),x.cards,x.changes,x.gaps,...['CODE','DATA','ERROR'].map(k=>ratio(x.coverage[k])),Object.keys(x.rules).length])))+
 card('未涵蓋與診斷 · '+s.gaps+'（前 250 筆）',table(['位置','原因','片段'],s.missing.map(x=>[esc(x.file)+':'+x.line,esc(x.reason),esc(x.text)])))+
 card('與上次索引比較 · '+s.changes+'（前 250 筆）',table(['變更','卡片','位置'],s.delta.map(x=>[x.op,x.op==='-'?esc(x.name):b('open',x.name,x.id),esc(x.file)+':'+x.line])))
}
function docs(){
 return (edit()&&sid?card('新增文件對應','<p>留空卡片 ID 即對應整個系統。只記錄網址，不下載文件。請勿放入含金鑰的網址。</p>'+mapForm('')+
 '<details><summary>從對應表批次匯入</summary><p>貼上最多 1,000 筆 CSV，同系統、同卡片與網址將更新標題。</p>'+form('docs','<textarea name="csv" required rows="5" placeholder="title,url,card_id&#10;操作指南,https://docs.example.org/guide,"></textarea>'+button('整批匯入'))+'</details>'):'')+
 card('文件對應表',table(['文件標題','卡片或範圍',''],s.docs.map(d=>[link(d),d.uid?b('open',d.uid,d.uid):'整個系統',edit()?b('unlink','解除',d.id):''])))
}
function mapForm(id){return form('docs',input('title','文件標題')+input('url','文件網址','type="url" required')+input('card_id','卡片 ID（選填）','value="'+esc(id)+'"')+button('儲存對應'))}
function patterns(){
 return card('跨系統候選呼叫','<p>統計各系統最新索引中未分類的可疑呼叫。只匹配完整方法短名，核准或停用將重新索引所有系統，請在「建卡品質」比較前後差異。</p>'+
 (admin()?form('rule',input('name','方法短名','required id="ruleName" pattern="[A-Za-z_][A-Za-z0-9_]*"')+'<select name="kind" aria-label="卡片種類"><option>ERROR</option><option>DATA</option></select>'+button('核准並套用')):'')+
 table(['方法','呼叫數',''],s.suggestions.map(([name,n])=>[esc(name),n,admin()?b('fill','填入',name):''])))+
 card('已啟用規則',table(['方法','類別','審核者',''],s.patterns.map(p=>[esc(p.name),p.kind,esc(p.actor),admin()?b('disable','停用',p.name):''])))
}
function jobCard(title,group,more=''){
 const names={done:'完成',failed:'失敗',queued:'等候',running:'執行中',cancelled:'已取消'};
 const list=s.queue.filter(x=>group==='ended'?!['queued','running'].includes(x.status):x.status===group);
 return card(title+'　'+b('refresh','更新'),table(['序號','系統','排入時間','狀態','訊息'],list.map(x=>[x.id,esc(x.name||x.sid),esc(x.created.slice(0,19)),names[x.status]+
  (edit()&&group!=='ended'?' '+b('cancel','取消',x.id,'stop'):''),esc(x.detail)]))+more)
}
function systems(){
 return (admin()?card('登錄系統','<p>所有團隊帳號均可查詢此系統已索引的完整原始碼。</p>'+form('register',input('name','系統名稱')+input('site','站點或環境')+input('repo','Git HTTPS、SSH 或絕對路徑')+input('branch','Branch','required value="main"')+button('加入並索引'))+'<small>只讀取指定分支。每次在暫存目錄淺層複製，結束後清除。請勿在網址中加入密碼。</small>'):'')+
 (admin()&&s.jobs.length?card('匯入既有 Studio 分析','<p>選擇已完成的工作，複製主解析器的卡片與關聯，5.1 起包括已索引檔案的完整原始碼。所有團隊帳號均可讀取。匯入的是固定快照，不重新同步或套用規則。</p>'+form('import','<select aria-label="分析工作" name="job">'+options(s.jobs.map(j=>[j.id,j.name+' · '+j.branch+' · '+j.rev.slice(0,10)+' · '+j.id]),'')+'</select>'+button('匯入團隊'))):'')+
 card('系統清單 · '+s.systems.length+'　'+(admin()&&sid?b('batch','全部排程'):'') ,row(b('tab','系統總覽與批次登錄','fleet'))+table(['編號','系統','站點','分支'],s.systems.slice(0,25).map(x=>[x.id,b('select',x.name,x.id),esc(x.site),esc(x.branch)])))+
 (admin()&&live()?card('GitLab Push Hook',row('<code>'+esc(location.origin)+'/api/gitlab/'+sid+'</code>'+b('hook','產生或輪替金鑰')+b('unhook','停用'))+'<small>僅限本機。遠端 GitLab 需另設受控轉送，僅允許這個路徑。</small>'):'')+
 jobCard('執行中','running')+jobCard('等候中 · '+s.waiting,'queued',s.waiting>30?row('<span class="grow">僅列出前 30 筆。其餘請到系統總覽搜尋、翻頁與取消。</span>'+b('tab','系統總覽','fleet')):'')+jobCard('近期完成與失敗','ended')
}
function users(){
 return card('建立本機帳號',form('user',input('name','帳號')+'<select name="role" aria-label="角色">'+options([['reader','讀者'],['reviewer','審核者'],['editor','編輯者']],'reader')+'</select>'+button('建立並顯示金鑰'))+
 '<p>所有帳號可查閱全部系統。審核者可評卡與標註工單，編輯者另可維護對應表、重建索引。請用獨立瀏覽器工作階段開啟 /hub。</p>'+
 table(['帳號','角色',''],s.users.map(u=>[esc(u.name),roles[u.role],b('revoke','撤銷',u.name)])))+
 card('近期操作',table(['時間','帳號','動作','系統'],s.audit.map(a=>[esc(a.created.slice(0,19)),esc(a.actor),esc(a.action),a.sid||'—'])))
}

function secret(d){show('<h2>請立即保存金鑰</h2><p>僅顯示一次。請以安全方式交付使用者。</p>'+pre(d.secret))}
async function click(a,k){
 switch(a){
 case 'copy':{
   const text=s.cards.find(c=>String(c.id)===k)?.text;
   if(!text)return note('沒有可複製的片段');
   try{await navigator.clipboard.writeText(text);note('已複製卡片片段')}
   catch{note('瀏覽器未允許複製，請直接選取片段。')}
   return}
 case 'tab':clearPaging();tab=k;break;
 case 'sqlGroup':sqlGroup=k;sqlOffset=0;break;
 case 'sqlOffset':sqlOffset=+k;break;
 case 'textOffset':textOffset=+k;break;
 case 'lookupTable':clearPaging();q=k;uid='';kind='DATA';start=0;tab='cards';break;
 case 'all':case 'select':case 'orphans':q=uid=kind='';start=0;tab='cards';if(a==='select'){sid=+k;reset()}if(a==='orphans')kind='orphan';break;
 case 'logout':await api(a);reset();sid=0;s={};break;
 case 'next':start+=25;break;
 case 'prev':start=Math.max(0,start-25);break;
 case 'snap':clearPaging();snap=+k;break;
 case 'open':tab='cards';uid=k;kind='';start=0;break;
 case 'back':uid='';break;
 case 'fill':$('ruleName').value=k;$('ruleName').focus();return;
 case 'map':show('<h2>新增卡片對應</h2>'+mapForm(k));return;
 case 'pass':case 'fail':case 'feedback':return showFeedback(k,a);
 case 'trace':return displayTrace(k);
 case 'reviewList':reset();kind=k;tab='cards';break;
 case 'agent_revoke':if(!confirm('撤銷此金鑰？現有客戶端將無法繼續讀取。'))return;await api(a,{id:k});break;
 case 'fleetPage':filters.offset=+k;break;
 case 'resetFleet':filters={filter:'',site:'',status:'',offset:0};break;
 case 'choose':{
  const boxes=[...document.querySelectorAll('input.check')];
  const value=boxes.some(el=>!el.checked);
  boxes.forEach(el=>el.checked=value);return}
 case 'schedule':{
  const ids=[...document.querySelectorAll('input.check:checked')].map(x=>+x.value);
  if(!ids.length)return note('請先勾選系統');
  if(!confirm('將選取的 '+ids.length+' 個系統加入索引佇列？'))return;
  const r=await api(a,{ids});note('已排程 '+r.queued+'，略過 '+r.skipped);break}
 case 'bulk_register':{
  if(!pendingCsv)return;
  const r=await api(a,pendingCsv);pendingCsv=null;$('dialog').close();
  note('新增 '+r.added+' 個系統，略過 '+r.skipped+' 列');filters.offset=0;break}
 case 'case':if(!confirm('將這張卡設為此查詢的唯一正解？'))return;await api('case',{q,uid:k});break;
 case 'hook':case 'unhook':case 'revoke':case 'disable':case 'unlink':case 'batch':{
   if(!confirm('確認執行「'+({hook:'產生或輪替金鑰',unhook:'停用 Webhook',revoke:'撤銷帳號',disable:'停用規則並重建',unlink:'解除對應',batch:'全部排程'})[a]+'」？'))return;
   const d=await api(a==='unhook'?'hook':a,{name:k,id:k,disable:a==='unhook'});if(d.secret)secret(d);break}
 case 'sync':{const r=await api('sync');note(r.added?'已排入工作 #'+r.job:'工作 #'+r.job+' 尚未開始，會一併處理');break}
 case 'cancel':if(!confirm('取消這次索引？前次完成的版本會保留。'))return;await api(a,{id:+k});note('已取消索引');break;
 case 'evaluate':{
   const r=(await api('state',{snap,evaluate:true})).evaluation;
   show('<h2>工單回歸測試</h2><p>Top 1 命中 '+r.filter(x=>x.rank===1).length+' / '+r.length+'　Top 5 命中 '+r.filter(x=>x.rank).length+' / '+r.length+'</p>'+table(['工單查詢','預期卡片','排名'],r.map(x=>[esc(x.q),esc(x.uid),x.rank||'未命中'])));return}
 case 'queue':$('dialog').close();tab='guard';break;
 case 'older':{
   const rows=(await api('trail',{before:+k})).events;
   show('<h2>問答決策紀錄</h2>'+auditRows(rows)+(rows.length===100?b('older','更早紀錄',rows.at(-1).id):''));return}
 case 'evidence':{
   const [version,card]=k.split(':');reset();snap=+version;uid=card;tab='cards';break}
 case 'claim':await api('claim',{id:+k});break;
 case 'finish':
   show('<h2>結案 · #'+esc(k)+'</h2><p>請填寫確認結果，勿貼上密碼、金鑰或完整原始碼。</p>'+form('resolve','<input type="hidden" name="id" value="'+esc(k)+'">'+input('note','處理結果','required maxlength="300"')+button('確認結案')));return;
 case 'pause':
   pendingCall++;await api('pause');$('dialog').close();note('已暫停本系統的團隊問答');break;
 case 'qualify':
   consent={confirm:true,url:s.guard.url,model:s.guard.model,snap:s.guard.snap};
   show('<h2>驗證並啟用團隊問答</h2><p>先在本機回放標註工單。全部通過後，送出一筆合成問題，核對模型答案與引用。不傳送工單及專案程式碼。</p>'+pre(s.guard.model+' · '+s.guard.url+'\nT1　RetryCount := 7;')+b('testGuard','同意測試並於通過後啟用','','primary'));return;
 case 'testGuard':return guarded('qualify',consent);
 case 'manual':
   show('<h2>交給人工</h2><p>交接摘要與卡片位置會留在本機，供審核者、編輯者及管理員查看。勿貼上敏感資料。</p>'+form('handoff',input('summary','工單編號或交接摘要','required maxlength="200"')+button('建立接手單')));return;
 case 'preview':{
   const d=await api('preview',{q,snap:s.snap,ticket:$('ticket')?.value.trim()||''});
   if(d.outcome!=='preview'){decision(d);await load();return}
   consent={token:d.token,q};
   show('<h2>確認送出以下證據</h2><p>'+esc(d.model)+' · '+esc(d.url)+'</p><p>限本次使用，五分鐘內有效。請先檢查是否含有機敏資訊。</p>'+pre(JSON.stringify(d.data,null,2))+row(b('answer','同意送到此模型','','primary')+b('manual','改由人工處理')));return}
 case 'answer':return guarded('answer',consent);

 }
 $('dialog').open&&a==='open'&&$('dialog').close();
 await load()
}
document.addEventListener('click',e=>{const x=e.target.closest('[data-act]');if(x)click(x.dataset.act,x.dataset.key).catch(e=>note(e.message))});
document.addEventListener('change',e=>{if(e.target.id==='system'){sid=+e.target.value;reset()}else if(e.target.id==='version'){clearPaging();snap=+e.target.value;uid='';start=0}else return;load().catch(e=>note(e.message))});
document.addEventListener('submit',async e=>{
 const f=e.target,a=f.dataset.action;if(!a)return;
 e.preventDefault();
 const d=Object.fromEntries(new FormData(f));const btn=f.querySelector('button');btn.disabled=true;
 try{
   if(a==='search'){clearPaging();q=d.q.trim();kind=d.kind;uid='';start=0}
   else if(a==='filter'){filters={...d,offset:0}}
   else if(a==='trace'){await displayTrace(d.uid,d.mode,+d.depth);return}
   else if(a==='bulk_preview'){
    const r=await api(a,d);
    pendingCsv={csv:d.csv,digest:r.digest};
    show('<h2>確認批次登錄</h2><p>共 '+r.total+' 列，將登錄並排程 '+r.added+' 個系統，略過 '+r.skipped+' 列。所有團隊帳號均可讀取建卡結果和已索引的完整原始碼。</p>'+
     '<small>前八筆新增項目</small>'+table(['系統','站點','分支'],r.sample.map(i=>[esc(i.name),esc(i.site),esc(i.branch)]))+
     (r.added?b('bulk_register','確認登錄並排程','','primary'):''));return}
   else{
    if(a==='agent_create'){
     d.snippets=d.snippets==='on';
     if(d.snippets&&!confirm('允許讀取已通過審核的程式片段？請先確認服務位於受信任的地端環境。'))return
    }
    if(a==='review')d.snap=+d.snap;
    if(a==='import'&&!confirm('5.1 起建卡結果包含完整已索引原始碼。確認開放給此工作區所有團隊帳號？'))return;
    if(a==='rule'&&!confirm('確認套用此規則並重新索引全部系統？'))return;
    if(a==='handoff')Object.assign(d,{q,uid,snap:s.snap});
    const r=await api(a,d);
    if(a==='handoff'||a==='resolve'){$('dialog').close();tab='guard';note(a==='handoff'?'已建立接手單 #'+r.task:'已結案')}
    if(a==='register'||a==='import'){sid=r.sid;reset();if(a==='import')tab='cards'}
    if(a==='login'){tab='cards';reset()}
    if(a==='docs'){$('dialog').close();note('已儲存 '+r.count+' 筆對應')}
    if(a==='review'){$('dialog').close();note('已儲存審核紀錄')}
    if(r.secret)secret(r)
   }
   await load()
 }catch(e){if($('dialog').open)alert(e.message);else note(e.message)}finally{btn.disabled=false}
});
load().catch(e=>note(e.message));

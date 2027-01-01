'use strict';
const $=id=>document.getElementById(id),app=$('app'),pop=$('pop'),snap=$('snapshot')?JSON.parse($('snapshot').textContent):null;
const esc=s=>String(s??'').replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]));
const names={builtin:'CodeCards',ast:'DelphiAST',tree:'Tree-sitter Pascal'},labels={desk:'工作台',jobs:'建卡紀錄',cards:'卡片工作台',tools:'工程工具',settings:'工作區設定',install:'安裝指南'};
const icon={
 desk:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 jobs:'M3 5v5h5 M3 10a9 9 0 1 1 2 8 M12 7v5l3 2',
 cards:'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
 tools:'M14 7a5 5 0 0 0 0 2l2 2 2 0 4-4a6 6 0 0 1-8 7l-7 7a3 3 0 0 1-4-4l7-7a6 6 0 0 1 7-8z',
 settings:'M3 6h5m4 0h9M3 12h10m4 0h4M3 18h3m4 0h11M8 4h4v4H8z M13 10h4v4h-4z M6 16h4v4H6z',
 install:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5'
};
const logo=document.querySelector('.brand .mark svg').outerHTML;
let ws,c,parsers,jobs=[],git=true,view='desk',mode,sel,tid,busy=false;
const title=(s,tag='私人工作區')=>'<div class="ocean mast"><span class="stack" aria-hidden="true"><i></i><i></i><i></i></span><div class="eyebrow">'+esc(c.name)+'　/　'+(snap?'互動預覽':tag)+'</div><h1>'+s+'</h1>'+(['desk','jobs'].includes(view)?'<div id="status"></div>':'')+'</div>';
const b=(act,label,cls='')=>'<button type="button" data-act="'+act+'" class="'+cls+'">'+label+'</button>';
const link=(href,label,cls='')=>'<a class="btn '+cls+'" href="'+esc(href)+'" target="_blank" rel="noopener">'+label+'</a>';
const checked=x=>x?' checked':'';
const field=(id,label,v='',hint='',max=255)=>'<label>'+label+'<input autocomplete="off" maxlength="'+max+'" id="'+id+'" value="'+esc(v)+'" placeholder="'+esc(hint)+'"></label>';
function say(t){if(pop.open){$('err').textContent=t;return}clearTimeout(tid);$('message').textContent=t;$('message').hidden=false;tid=setTimeout(()=>$('message').hidden=true,5500)}
async function api(path,data){
 if(snap)throw Error('此操作需要啟動本機 Studio。');
 const r=await fetch('/api/'+path,data?{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':document.querySelector('[name=local-token]').content},body:JSON.stringify(data)}:{});
 if(r.status===401){location.replace('/');throw Error('請重新登入')}
 const v=await r.json();if(!r.ok)throw Error(v.error||'操作失敗');return v
}
function modal(name,content,wide=false){
 pop.className=wide?'wide':'';
 pop.innerHTML='<div class="head"><h2>'+name+'</h2>'+b('close','關閉 ×')+'</div>'+content+'<div class="bad" id="err" role="alert"></div>';
 if(!pop.open)pop.showModal()
}
function openSample(k){
 modal(k==='cards'?'圖書預約 · 卡片關聯':k==='parser'?'三套解析器 · 解析覆蓋率':'語意卡 · 獨立六卡樣本','<iframe title="樣本工作台" sandbox="allow-scripts allow-downloads"></iframe>',true);
 pop.querySelector('iframe').srcdoc=snap[k]
}
function picker(keys){
 return '<div class="row">'+Object.entries(names).map(([k,v])=>'<label class="parser"><input type="checkbox" data-key="'+k+'"'+checked(keys.includes(k))+(parsers[k]?'':' disabled')+'>'+v+(parsers[k]?'':' · 未就緒')+'</label>').join('')+'</div><p id="order">'+order(keys)+'</p>'
}
function order(keys){return keys.length?'主卡片採用 '+names[keys[0]]+(keys.length>1?'，另比對 '+keys.slice(1).map(k=>names[k]).join('、'):''):'請至少選一套解析器'}
function bindPicker(container,keys){
 container.querySelectorAll('[data-key]').forEach(x=>x.onchange=()=>{
 const k=x.dataset.key;if(x.checked)keys.push(k);else keys.splice(keys.indexOf(k),1);
 container.querySelector('#order').textContent=order(keys)
 })
}
function banner(){
 const nums=[['可用解析器',Object.values(parsers).filter(Boolean).length+1+Number(!!ws.roslyn)],['建卡紀錄',jobs.length],['執行中',jobs.filter(j=>j.state==='running').length]];
 return '<section class="banner"><div class="runtime"><strong>'+(snap?'離線預覽 · 內建實測快照':(git?'本機建卡':'找不到 Git')+' · '+(ws.model?'已設定 '+esc(ws.model):'未設定模型'))+'</strong></div><div class="metrics">'+nums.map(([k,v])=>'<div><small>'+k+'</small><b>'+v+'</b></div>').join('')+'</div></section>'
}
function task(j){
 const state=j.state,n=j.counts||{},key=j.id,done=state==='done',running=state==='running',cov=j.coverage||{};
 const count=Object.values(cov).reduce((s,v)=>s+(v.common||0),0);
 const quality=n.sqlQuality;
 const summary=quality&&Number.isInteger(quality.queries)?'<div class="numbers"><span>SQL · '+Number(quality.queries)+'</span><span>未解析位置 · '+Number(quality.unresolvedLocations)+'</span><span>僅文字證據 · '+Number(quality.textOnly)+'</span></div>':'';
 const a=snap?b('sample','卡片關聯','primary')+b('parser','解析覆蓋率'):
 link('/api/'+key+'/map','互動流程圖 ↗','primary')+link('/api/'+key+'/study','卡片關聯 ↗')+link('/parser.html#'+key,'解析覆蓋率 ↗')+link('/semantic#'+key,'語意卡 ↗')+link('/api/'+key+'/download','下載 ZIP')+'<small>結果含已索引的原始碼，請妥善保管。</small>'+(j.schema_version==='1.2.0'?'<small>此結果含新卡片種類，請先將團隊工作區升級至 6.1 再匯入。</small>':'');
 return '<article class="task"><div class="head"><h3>'+esc(j.system)+'</h3><span class="pill '+(done?'ok':running?'':'bad')+'">'+(done?'✓ 已完成':running?'建卡中':'失敗')+'</span></div><p>'+esc(j.branch)+'　·　'+esc(j.commit?.slice(0,8)||'等待 Git')+'　·　'+esc(j.started.slice(0,16).replace('T',' '))+'</p><p>'+esc(j.language_files?Object.entries(j.language_files).map(([k,n])=>langNames[k]+' × '+n+(k==='pas'?' · '+j.parsers.map(v=>names[v]).join(' / '):'')).join('　'):(j.parsers||[]).map(k=>names[k]).join('  /  '))+'</p>'+
 (done?summary+'<div class="numbers"><span>程式卡 '+(n.CODE||0)+'</span><span>資料卡 '+(n.DATA||0)+'</span><span>錯誤卡 '+(n.ERROR||0)+'</span><span>關聯 '+(n.edges||0)+'</span></div><p>'+(j.coverage&&(cov.pas?.files||cov.sql?.files||cov.cs?.files)?'未涵蓋 '+count+' 行　·　':'')+'　'+(n.gaps||0)+' · 解析缺口　'+(j.work==='cleaned'?'已清除暫存':j.work==='warning'?'清除異常':'保留暫存')+'</p><div class="row">'+a+'</div>':(running?'<progress max="5" value="'+(Number(j.step)+1)+'"></progress>':'')+'<p>'+esc(j.note)+'</p>')+
 (!snap&&['warning','kept'].includes(j.work)?'<div class="row">'+b('clean-'+key,'清除暫存')+'</div>':'')+'</article>'
}
function historyBox(){return '<section class="panel"><div class="head"><h2>'+(view==='desk'?'近期任務':'所有任務')+'</h2>'+b('refresh','更新')+'</div><div id="list"></div></section>'}
function update(){
 if($('status')&&$('status').innerHTML!==banner())$('status').innerHTML=banner();
 if($('list')){const html=jobs.length?jobs.slice(0,view==='desk'?3:jobs.length).map(task).join('')+(jobs.length>3&&view==='desk'?'<div class="actions">'+b('jobs','檢視全部紀錄 →')+'</div>':''):'<div class="empty"><div class="emptyArt" aria-hidden="true">'+logo+'</div><h3>尚無建卡任務</h3><p>先試跑圖書預約範例，完成後就能查看卡片與原始碼的關聯。</p></div>';
 if($('list').lastMarkup!==html){$('list').innerHTML=html;$('list').lastMarkup=html}}
 if($('start'))$('start').disabled=!git||jobs.some(j=>j.state==='running')||busy
}
const langNames={cs:'C# · Roslyn',pas:'Delphi',sql:'PL/SQL'};
function languages(){
 return '<section class="languages"><div class="head"><h3>程式語言</h3><label class="check"><input id="detect" type="checkbox" checked>自動偵測</label></div>'+
 '<div class="row">'+Object.entries(langNames).map(([id,name])=>'<label class="parser"><input type="checkbox" data-lang="'+id+'" checked>'+name+(id==='cs'&&!ws.roslyn?' · 未就緒':'')+'</label>').join('')+'</div>'+
 '<small id="langHelp"></small></section>'
}
function selected(){return Array.from(app.querySelectorAll('[data-lang]:checked'),el=>el.dataset.lang)}
function languageState(){
 const keys=selected(),auto=$('detect').checked;
 $('pasOptions').hidden=!keys.includes('pas');
 $('langHelp').textContent=auto?'依分支檔案選用解析器，可取消勾選以限定範圍。':'只處理勾選的語言。跨語言呼叫請一併選取目標語言。'
}
function desk(){
 sel=c.parsers.filter(k=>parsers[k]);if(!sel.length)sel=['builtin'];
 app.innerHTML=title('工作台')+'<div class="cols"><section class="panel"><div class="head"><h2>新增建卡任務</h2><code class="layer">LAYER 01</code></div><div class="tabs row" role="group" aria-label="建卡來源">'+(snap?'':b('demo','圖書範例'))+b('mixed','混合範例')+b('git','Git 儲存庫')+'</div>'+
 '<div id="intro"><h3>圖書預約系統</h3><p>由 Delphi 按鈕事件追到 PL/SQL 預約程序，核對資料表與錯誤訊息的來源。</p></div>'+
 '<div id="source">'+field('repo','Git repo 路徑','','/srv/git/book 或內部 GitLab URL',2048)+'<div class="pair">'+field('branch','Branch',c.branch)+field('system','系統名稱','','依儲存庫命名',160)+'</div><details><summary>站點、環境與公用元件</summary><div class="pair">'+field('fab','站點','','選填',160)+field('environment','環境','','TEST',160)+'</div>'+field('wrappers','SQL 元件名稱','Db.Call, Db.ExecProc','',1200)+field('defines','Delphi 條件編譯','VER150,WIN32','',2048)+'</details></div>'+
 languages()+'<div id="pasOptions"><div class="spacer">Delphi 解析器 <small>　依勾選順序比對</small></div>'+picker(sel)+'</div>'+
 '<label class="check"><input id="auto" type="checkbox"'+checked(c.auto)+'>完成後清除暫存副本，保留卡片與報告</label><div class="actions"><button class="primary" id="start" data-act="run">預覽建卡　→</button>'+(snap?b('install','安裝指南'):link('/advanced','進階模式 ↗'))+'</div><div class="hint">'+(snap?'預覽不會讀取你的儲存庫或執行 Git。':'建卡只執行靜態解析，不呼叫模型。')+'</div></section><div>'+historyBox()+'</div></div>';
 $('detect').onchange=()=>{if($('detect').checked)app.querySelectorAll('[data-lang]').forEach(x=>x.checked=true);languageState()};
 app.querySelectorAll('[data-lang]').forEach(x=>x.onchange=()=>{$('detect').checked=false;languageState()});
 bindPicker(app,sel);source(snap&&mode==='demo'?'mixed':mode);languageState();update()
}
function source(k){
 mode=k;$('source').hidden=k!=='git';$('intro').hidden=k==='git';
 $('intro').querySelector('p').textContent=k==='mixed'?'從兩個用戶端追到同一支預約程序，檢查庫存與錯誤卡。':'由 Delphi 按鈕事件追到 PL/SQL 預約程序，核對資料表與錯誤訊息的來源。';
 app.querySelectorAll('.tabs button').forEach(el=>el.setAttribute('aria-pressed',el.classList.toggle('on',el.dataset.act===k)))
}
let pending;
function review(){
 const keys=selected();
 if(!keys.length)throw Error('請至少選擇一種語言');
 if(keys.includes('pas')&&!sel.length)throw Error('請選擇解析器');
 pending={demo:mode!=='git',mixedDemo:mode==='mixed',languages:$('detect').checked?'auto':keys,parsers:keys.includes('pas')?[...sel]:[],auto:$('auto').checked,cards_only:true};
 if(!pending.demo){
 for(let id of ['repo','branch','system','fab','environment','wrappers','defines'])pending[id]=$(id).value.trim();
 if(!pending.repo||!pending.branch)throw Error('請填入 Git 路徑和分支。');
 if(/https?:\/\/[^/]*@|[?#]/i.test(pending.repo))throw Error('請移除網址內的憑證或查詢參數。')
 }
 modal('確認建卡',summary([['來源',pending.mixedDemo?'混合範例':pending.demo?'內建圖書範例':pending.repo],['分支',pending.branch||'demo/main'],['程式語言',(pending.languages==='auto'?'自動偵測 · ':'')+keys.map(k=>langNames[k]).join(' / ')],...(keys.includes('pas')?[['Delphi',sel.map(k=>names[k]).join(' → ')]]:[]),['暫存',pending.auto?'完成後清除':'手動清除']])+'<p>'+(snap?'預覽只開啟先前使用三套解析器完成的範例快照，欄位變更不影響結果。':'結果 ZIP 與離線檢視器會保留已索引檔案的完整原始碼。請限制存取與分享。')+'</p>'+b('confirm',snap?'開啟實測卡片':'確認並開始','primary'))
}
function summary(values){return '<dl>'+values.map(([k,v])=>'<dt>'+k+'</dt><dd>'+esc(v)+'</dd>').join('')+'</dl>'}
function settings(){
 app.innerHTML=title('工作區設定')+'<div class="grid"><section class="panel"><h2>啟動偏好</h2>'+summary([['工作區',c.name],['預設分支',c.branch],['解析器',c.parsers.map(k=>names[k]).join(' → ')],['自動清除',c.auto?'開啟':'關閉'],['下次啟動埠',c.port||'自動'],['本次連接埠',ws.port||'僅預覽']])+b('setup','四步設定','primary')+'</section><section class="panel"><h2>地端模型</h2><p>'+esc(ws.model||'尚未設定')+'</p><p>可使用內網 OpenAI 相容 API。可選 Authorization: Bearer 或 api-key，並設定端點、模型與 CA 憑證及測試連線。金鑰只保留在本次服務的記憶體。團隊問答另須於「安全與接手」驗證。</p>'+(snap?'<small>安裝後可設定連線。</small>':link('/gap.html','設定並測試 LLM ↗')+b('reload','更新'))+'</section></div>'
}
let draft,step;
function wizard(i){
 step=i;
 let t='<div class="steps">'+['工作區','解析器','服務','確認'].map((s,k)=>'<span class="'+(k===i?'selected':'')+'">'+(k<i?'✓':'0'+(k+1))+' '+s+'</span>').join('')+'</div>';
 if(i===0)t+=field('name','工作區名稱',draft.name,'',60)+field('defaultBranch','預設 Git 分支',draft.branch)+'<label>建卡來源<select id="defaultMode"><option value="demo">內建圖書範例</option><option value="git">Git 儲存庫</option></select></label>';
 if(i===1)t+='<p>可選一套或多套。取消後重新勾選可調整順序。</p>'+picker(draft.parsers);
 if(i===2)t+=field('port','本機連接埠',draft.port,'8867',5)+'<p>只監聽 127.0.0.1。填 0 可自動分配，重啟後生效。</p><label class="check"><input id="cleanup" type="checkbox"'+checked(draft.auto)+'>建卡後清除暫存副本</label><p>地端 LLM 為選用功能，稍後可在工作區設定連線。</p>';
 if(i===3)t+=summary([['工作區',draft.name],['分支',draft.branch],['建卡來源',draft.mode==='git'?'Git 儲存庫':'內建圖書範例'],['解析器',draft.parsers.map(k=>names[k]).join(' → ')],['連接埠',draft.port||'自動'],['副本',draft.auto?'自動清除':'手動清除']])+(snap?'<p>預覽只暫存於本頁，重新整理即還原。</p>':'');
 modal('設定 CodeCards',t+'<div class="actions">'+(i?b('back','上一步'):'')+b('next',i===3?'儲存並進入工作台':'下一步　→','primary')+'</div>');
 if(i===0)$('defaultMode').value=draft.mode;
 if(i===1)bindPicker(pop,draft.parsers)
}
async function next(back=false){
 if(step===0){draft.name=$('name').value.trim();draft.branch=$('defaultBranch').value.trim();draft.mode=$('defaultMode').value;if(!draft.name||!draft.branch)throw Error('請填寫工作區及分支')}
 if(step===1&&!draft.parsers.length&&!back)throw Error('至少選一套解析器。');
 if(step===2){draft.port=Number($('port').value);draft.auto=$('cleanup').checked;if(!back&&(!Number.isInteger(draft.port)||draft.port!==0&&(draft.port<1024||draft.port>65535)))throw Error('請填 1024 到 65535 或 0')}
 if(back||step<3)return wizard(step+(back?-1:1));
 c=snap?draft:await api('workspace',draft);mode=c.mode;pop.close();show('desk');say(snap?'已套用預覽設定':'已儲存。連接埠於下次啟動生效。')
}
function show(k){
 view=k;
 document.querySelectorAll('nav button').forEach(x=>x.setAttribute('aria-current',x.classList.toggle('active',x.dataset.act===k)?'page':'false'));
 if(k==='desk')desk();
 if(k==='jobs'){app.innerHTML=title(labels.jobs)+historyBox();update()}
 if(k==='settings')settings();
 if(k==='cards'){
 app.innerHTML=title(labels.cards)+'<section class="panel"><h2>程式卡、資料卡與錯誤卡</h2><p>選擇任務查看關聯，或切換到語意卡核對用途、條件與異常情境。</p><div class="row">'+(snap?b('sample','混合範例','primary')+b('semantic','語意卡 · 六卡樣本'):link('/map-demo','互動流程圖範例 ↗','primary')+link('/sample','範例關聯 ↗')+link('/semantic','語意卡工作台 ↗'))+'</div>'+jobs.filter(j=>j.state==='done').map(task).join('')+'</section>'
 }
 if(k==='tools'){
 const tools=[['/map-demo','互動流程圖','從 E042 反查呼叫路徑，核對原始碼並匯出工作流程。'],['/gap.html','地端 LLM 補卡','設定模型、檢視遺漏片段，核對候選卡。'],['/library.html','Parser Pattern Library','審查共通規則，驗證套用前後差異。'],['/retrieval','工單找程式','以工單描述尋找程式卡、資料與狀態線索。'],['/advanced','進階建卡','設定元件規則，執行跨方法追蹤及變更影響分析。'],['/bench','工單案例庫','查看 HeidiSQL 六張歷史工單的測試結果。'],['/neural','離線檢索評估','檢視離線 CPU 模型的回歸報告。']];
 app.innerHTML=title('工程工具')+(snap?'<p>以下工具需安裝後使用。此處可先查看解析覆蓋率或語意卡範例。</p><div class="tabs row">'+b('parser','解析覆蓋率')+b('semantic','語意卡')+'</div>':'')+'<div class="grid">'+tools.map(([url,t,d])=>'<section class="panel"><h3>'+t+'</h3><p>'+d+'</p>'+(snap?'':link(url,'開啟 ↗'))+'</section>').join('')+'</div>'
 }
 if(k==='install'){
 app.innerHTML=title('安裝指南','MAC / UBUNTU')+'<section class="panel"><h2>01　安裝到個人目錄</h2><p>Ubuntu 22.04 / 24.04 x86-64 隨附 Python、SQLite、OpenSSL 和 Git。Mac 需 Python 3.9 以上與 Git。Apple Silicon 編譯外部解析器需 Apple 開發工具和 ARM64 Free Pascal。選擇符合系統的指令。</p><pre># macOS\npython3 -I CodeCards-6.2.0-Mac.zip\n# Ubuntu · main 根目錄\nsh offline/install.sh\n# 或解壓 Ubuntu Release ZIP 後\nsh install.sh</pre><p>互動終端機會開啟四步設定。可用方向鍵移動、空白鍵複選及 Enter 確認。也能啟動後在網頁完成。</p>'+b('setup','開啟四步設定')+'</section><section class="panel"><h2>02　檢查並啟動</h2><pre>~/.local/bin/codecards doctor\n~/.local/bin/codecards start</pre><p>預設使用 127.0.0.1 與 8867 埠。若未自動開啟，請使用終端顯示的網址及登入碼。Ctrl+C 停止服務。</p><h3>其他常用指令</h3><pre>~/.local/bin/codecards console\n~/.local/bin/codecards status\n~/.local/bin/codecards token\n~/.local/bin/codecards start --port 0 --no-browser</pre><p>沿用 ~/.codecards-layer1。獨立試用時請先設定 CODECARDS_HOME。</p></section>'
 }
 window.scrollTo(0,0)
}
async function refresh(){
 if(!snap){const r=await api('jobs');jobs=r.jobs;git=r.git}
 update()
}
async function action(id){
 if(id in labels)return show(id);
 if(['demo','mixed','git'].includes(id))return source(id);
 if(id==='close')return pop.close();
 if(id==='setup'){draft={...c,parsers:c.parsers.filter(k=>parsers[k])};return wizard(0)}
 if(id==='next'||id==='back')return next(id==='back');
 if(id==='sample'||id==='semantic'||id==='parser')return openSample(id==='sample'?'cards':id);
 if(id==='run')return review();
 if(id==='confirm'){
 if(snap)return openSample('cards');
 if(busy)return;busy=true;
 try{await api('start',pending);pop.close();await refresh()}finally{busy=false;update()}
 }
 if(id==='refresh'){await refresh();say(snap?'預覽使用固定實測快照':'已更新')}
 if(id==='reload'){ws=await api('workspace');settings()}
 if(id.startsWith('clean-')&&confirm('確認清除本次暫存副本？保留原始 Git 儲存庫及結果。')){await api(id.slice(6)+'/clean',{});await refresh()}
}
document.addEventListener('click',e=>{const a=e.target.closest('[data-act]');if(a)action(a.dataset.act).catch(e=>say(e.message))});
async function init(){
 $('nav').innerHTML=Object.entries(labels).map(([k,v])=>b(k,'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.6" aria-hidden="true"><path d="'+icon[k]+'"/></svg>'+v)).join('');
 if(!snap){const hub=document.createElement('button');hub.className='teamLink';hub.innerHTML='<svg width="18" height="18" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="9" cy="8" r="3.5"/><path d="M2 21v-2q0-5 7-5t7 5v2M16 5q6 3 0 6m2 3q4 1 4 6"/></svg>團隊工作區　↗';hub.onclick=()=>location.assign('/hub');$('nav').prepend(hub)}
 if(snap){ws=snap.workspace;parsers={builtin:true,ast:true,tree:true};jobs=[snap.job]}
 else{[ws,parsers]=await Promise.all([api('workspace'),api('parser-options')]);await refresh()}
 c=ws.config;mode=c.mode;
 $('env').innerHTML='<small>'+(snap?'OFFLINE PREVIEW':'127.0.0.1 · '+ws.port)+'</small>';
 $('logout').hidden=!ws.private;
 $('logout').onclick=async()=>{await api('logout',{});location.replace('/')};
 show('desk');if(!ws.ready)action('setup');
 if(!snap)setInterval(()=>{if(!pop.open&&['desk','jobs'].includes(view))refresh().catch(e=>say(e.message))},3200)
}
init().catch(e=>{app.textContent='無法載入工作區。'+e.message})

'use strict';
const comparisons=(()=>{
 let timer,seq=0,id='',loaded='',submitting=false;
 const $=k=>document.getElementById('cmp-'+k);
 const select=(prefix,value)=>'<select name="'+prefix+'Type" aria-label="版本類型">'+['branch','tag','commit'].map(t=>'<option value="'+t+'" '+(value===t?'selected':'')+'>'+{branch:'Branch',tag:'Tag',commit:'Commit'}[t]+'</option>').join('')+'</select>';
 function init(){
  const root=document.getElementById('compare');
  root.innerHTML='<div class="row heading"><div><h1>版本比較</h1><p>比對兩個 Git 版本，列出跨系統影響與建議回歸測試。</p></div><button class="secondary push" id="cmp-demo">試跑跨站點範例</button></div>'+
   '<section class="ch-form"><form id="cmp-form"><div class="row"><h2>選擇比較版本</h2><button type="button" class="link push" id="cmp-copy">帶入 Git 分析設定</button></div>'+
   '<label>Git Repo 路徑<input name="repo" required maxlength="2048" placeholder="HTTPS、SSH 或本機絕對路徑"></label>'+
   '<div class="ch-pair"><label>基準版本<div>'+select('base','tag')+'<input required name="base" placeholder="例如 v1.0" maxlength="255"></div></label>'+
   '<label>目標版本<div>'+select('target','branch')+'<input required name="target" value="main" maxlength="255"></div></label></div>'+
   '<small>名稱請使用短分支或標籤名。建議輸入完整 Commit SHA，短 SHA 需要複製所有分支歷史。</small>'+
   '<div class="ch-fields"><label>系統<input name="system" placeholder="預設取 Repo 名稱"></label><label>站點<input name="fab" placeholder="SITE_A"></label>'+
   '<label>環境<select name="environment"><option value="">未核對</option><option>TEST</option><option>PROD</option><option>DEV</option></select></label><label>資料庫別名<input name="db_service" placeholder="LIBRARY.BOOK"></label></div>'+
   '<details><summary>元件與規則設定</summary><div class="ch-pair"><label>程序元件<input name="wrappers" value="Db.Call, Db.ExecProc"></label><label>套用已覆核規則的分支<input name="rulesBranch" placeholder="留空不套用"></label></div>'+
   '<label class="check"><input type="checkbox" id="cmp-use">使用 Git 分析頁目前手填的 SQL 規則</label><small>覆核規則依 Repo、系統、站點、環境與指定分支比對。兩個版本使用相同設定。</small></details>'+
   '<div class="row"><button class="primary" type="submit" id="cmp-start">比較並產生報告</button><small>完成後自動清理本次擷取的 Git 物件與中間索引。</small></div></form></section>'+
   '<div id="cmp-error" role="alert" hidden></div><div class="row ch-history"><label>比較紀錄<select id="cmp-history" aria-label="比較紀錄"></select></label><div id="cmp-action"></div></div><div id="cmp-state" role="status"></div><div id="cmp-report" hidden></div>';
  $('demo').onclick=()=>start(true);
  $('form').onsubmit=e=>{e.preventDefault();start(false)};
  $('copy').onclick=()=>{
    const src=new FormData(document.getElementById('form')),form=$('form').elements;
    for(const k of ['repo','system','fab','environment','db_service','wrappers'])form.namedItem(k).value=src.get(k)||'';
    form.namedItem('rulesBranch').value=src.get('branch')||'';
    $('use').checked=!!document.querySelector('.rule')
  };
  $('history').onchange=()=>{id=$('history').value;loaded='';refreshList()};
  $('action').onclick=async e=>{
    if(!e.target.closest('[data-retry]'))return;
    try{await api('compare/'+id+'/clean',{});refreshList()}catch(err){error(err.message)}
  }
 }
 function error(msg=''){$('error').hidden=!msg;$('error').textContent=msg}
 function disable(b){$('start').disabled=$('demo').disabled=b}
 async function start(demo){
  if(submitting)return;
  submitting=true;disable(true);error();
  try{
    const body=demo?{demo:true}:{...Object.fromEntries(new FormData($('form'))),patterns:$('use').checked?readPatterns():[]};
    const res=await api('compare',body);id=res.id;loaded=''
  }catch(e){error(e.message)}
  finally{submitting=false;refreshList()}
 }
 async function refreshList(){
   const n=++seq;clearTimeout(timer);
   try{
     const all=await api('comparisons');if(n!==seq)return;
     const busy=all.some(s=>s.state==='running');
     disable(busy||submitting);
     if(busy)timer=setTimeout(refreshList,900);
     const row=all.find(s=>s.id===id)||all[0];
     $('history').innerHTML=all.map(s=>'<option value="'+s.id+'">'+esc(s.system+' · '+s.base+' → '+s.target+' · '+s.started.slice(0,19).replace('T',' '))+'</option>').join('')||'<option>尚無紀錄</option>';
     if(!row)return;
     id=row.id;$('history').value=id;
     $('action').innerHTML=(row.state==='done'?'<a class="secondary" href="/api/compare/'+id+'/download">下載原始報告 ZIP</a>':'')+(row.work==='warning'?'<button class="link" data-retry="1">重試清理暫存</button>':'');
     $('state').textContent=row.note+(row.work==='cleaned'?' · 暫存已清理':row.work==='warning'?' · 暫存清理未完成':'');
     if(row.state!=='done'){$('report').hidden=true;loaded='';return}
     if(loaded===id)return;
     $('report').hidden=true;
     const doc=await api('compare/'+id+'/report');if(n!==seq)return;
     mountChange($('report'),doc,id);loaded=id;$('report').hidden=false
   }catch(e){error(e.message);disable(false)}
 }
 return ()=>{if(!$('form'))init();refreshList()}
})();
function openComparisons(){comparisons()}

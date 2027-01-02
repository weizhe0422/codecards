'use strict';
const feedbackNames={verified:'已核對',wrong_target:'關聯錯誤',missing:'缺少證據',stale:'內容過時',other:'其他'};
// What the button says, and where the form has it. The rows are shown as they are, with the codes that Delphi writes.
const formTitle=t=>'<section class="formTitle"><strong>表單標題「'+esc(t.text)+'」</strong>　<small>'+esc(t.file)+' · L'+t.line+(t.end>t.line?'–'+t.end:'')+'</small>'+pre(t.source)+'</section>';
const jobNames={import:'固定快照',new:'未排程',queued:'等候',running:'索引中',done:'完成',failed:'失敗',cancelled:'已取消',indexed:'有索引',gaps:'有缺口'};
const directionNames={up:'上游影響',down:'下游依賴',flow:'資料流'};
const kinds={CODE:'程式卡',DATA:'資料卡',ERROR:'錯誤卡'};
const fieldHidden=(name,value)=>'<input type="hidden" name="'+name+'" value="'+esc(value)+'">';
let fleetPage,filters={filter:'',site:'',status:'',offset:0}, pendingCsv;
function metric(label,n){return card(label,'<strong>'+esc(n||0)+'</strong>')}
function fleet(){
 const page=fleetPage,stats=page.counts;
 const blocked=(stats.running||0)+(stats.queued||0);
 const columns=['系統與站點','分支與版本','索引狀態','卡片','缺口','異動'];
 if(admin())columns.unshift('排程');
 const items=page.items.map(item=>{
  const busy=['running','queued'].includes(item.status);
  const job=id=>' 工作 #'+id+(edit()?' '+b('cancel','取消',id,'stop'):'');
  const line=[b('select',item.name,item.id)+'<br><small>'+esc(item.site)+' · #'+item.id+'</small>',
   esc(item.branch)+'<br><code>'+esc(item.rev?.slice(0,10)||'—')+'</code>',
   badge(jobNames[item.status],item.status==='failed'?'fail':'')+(busy?job(item.job):'')+
   '<br><small>'+esc(item.detail||item.created?.slice(0,16).replace('T',' '))+'</small>'+
   (item.waiting?'<br>'+badge(jobNames.queued)+job(item.waiting):''),
   item.cards??'—',item.gaps?badge(item.gaps,'ERROR'):item.gaps??'—',item.changes??'—'];
  if(admin())line.unshift(item.live&&!busy?'<input class="check" type="checkbox" aria-label="排程 '+esc(item.name)+'" value="'+item.id+'">':'—');
  return line
 });
 const actions=admin()?row(b('choose','選取本頁可排程項目')+b('schedule','排入佇列','','primary')):'';
 const end=Math.min(page.total,page.offset+page.items.length);
 return '<div class="stats">'+metric('符合站點及關鍵字',stats.all)+metric('有索引',stats.indexed)+metric('等候與執行中',blocked)+metric('索引失敗',stats.failed)+metric('有缺口',stats.gaps)+'</div>'+
 card('跨系統總覽',form('filter',input('filter','搜尋系統、分支或編號','value="'+esc(filters.filter)+'"')+
  input('site','完整站點名稱','value="'+esc(filters.site)+'"')+
  '<select name="status" aria-label="索引狀態">'+options([['','所有狀態'],...Object.entries(jobNames)],filters.status)+'</select>'+button('篩選')+b('resetFleet','重設'))+
  actions+table(columns,items)+row('<span class="grow">'+(page.total?page.offset+1:0)+'–'+end+' / '+page.total+'</span>'+
  (page.offset?b('fleetPage','上一頁',page.offset-25):'')+(end<page.total?b('fleetPage','下一頁',page.offset+25):'')+b('refresh','更新')))+
  (admin()?card('批次登錄 Git 分支','<p>每列一個系統，最多 1,000 列。相同資料會略過，來源衝突會停止整批。確認後才排程。</p>'+
  form('bulk_preview','<textarea name="csv" aria-label="系統 CSV" rows="5" required maxlength="900000" placeholder="name,site,repo,branch&#10;Library,TEST,https://git.example.org/team/library.git,main"></textarea>'+button('預覽匯入'))):'')
}
function auditPanel(){
 const quality=s.quality;
 return card('人工審核與待修正項目',table(['類別','未審','正確','有誤','內容不同，待重審'],
 Object.entries(quality.by_kind).map(([k,r])=>[kinds[k]||esc(k),r.open||0,r.pass||0,r.fail||0,r.changed||0]))+
 '<p>內容不同的卡片已列入未審。舊版評語留在卡片履歷，審核結果只套用於相同內容。</p>'+
 row(b('reviewList','查看未審','open')+b('reviewList','查看有誤','fail')+b('reviewList','查看已通過','pass'))+
 (quality.flagged.length?row(quality.flagged.map(x=>b('open',x.name+' · L'+x.line,x.id)).join('')):'')+
 (quality.recent.length?'<details><summary>此版本內容的近期審核</summary>'+table(['卡片','審核人','原因','備註'],quality.recent.map(x=>[
 b('open',x.uid,x.uid),esc(x.actor),esc(feedbackNames[x.category]),esc(x.note)]))+'</details>':''))
}
async function showFeedback(id,action){
 const snap=s.snap, c=s.cards.find(x=>x.id===id);
 const r=await api('feedback',{snap,uid:id});
 const passing=action==='pass';
 const verdict=passing?'正確':'有誤';
 const fields=passing?fieldHidden('category','verified'):'<select aria-label="評卡原因" name="category">'+options(Object.entries(feedbackNames).slice(1))+'</select>';
 const writer=action==='feedback'?'':form('review',fieldHidden('uid',id)+fieldHidden('fp',c.fp)+fieldHidden('snap',snap)+
  fieldHidden('status',action)+fields+input('note','審核備註（勿填敏感資料）','maxlength="300" '+(passing?'':'required'))+button('確認標記'+verdict));
 show('<h2>'+esc(c.name)+'　審核履歷</h2><p>'+esc(c.file)+' · L'+c.line+' · #'+snap+'</p>'+writer+
 table(['版本','審核人','結果','備註'],r.items.map(x=>['#'+x.snap+(x.same?'':' · 內容不同'),esc(x.actor)+'<br>'+esc(x.created.slice(0,16)),badge(feedbackNames[x.category],x.status),esc(x.note)])))
}
function agents(){
 const d=s.agents;
 return card('Expert Agent　唯讀查詢','<p>每把金鑰只限目前系統，僅回傳最新快照中人工核對正確的卡片。未審或有誤的卡片會中斷路徑。金鑰不授予團隊登入、寫入或模型問答權限。</p>'+
 form('agent_create',input('label','用途或服務名稱','required maxlength="60"')+
 '<label>有效天數 '+input('days','有效天數','type="number" min="1" max="90" required value="7"')+'</label>'+
 '<label><input class="check" type="checkbox" name="snippets"> 允許傳回程式片段</label>'+button('建立金鑰'))+
 '<small>請只授權受信任的地端客戶端，並妥善保管金鑰。程式片段最多 500 字元，傳出前請先核對內容。</small>'+
 table(['用途','範圍','到期時間','狀態'],d.keys.map(x=>[
 '#'+x.id+' '+esc(x.label),x.snippets?'含片段':'位置與關聯',esc(new Date(x.expires*1000).toLocaleString()),x.revoked?'已撤銷':x.expires<=d.now?'已到期':b('agent_revoke','撤銷',x.id,'stop')])))+
 card('在同一台電腦串接',row(badge('MCP · stdio')+'<code>~/.local/bin/codecards mcp</code>')+
 '<p>使用客戶端的密鑰管理功能設定 CODECARDS_EXPERT_KEY 和 CODECARDS_PORT（目前為 '+esc(location.port)+'）。可用工具為 codecards_search、codecards_card 和 codecards_trace。</p>'+
 row(badge('HTTP · POST')+'<code>'+esc(location.origin)+'/api/expert/v1</code>')+
 pre('Authorization: Bearer <KEY>\nContent-Type: application/json\n\n{"op":"search","query":"E042","limit":5}')+
 '<p>查詢後使用回傳的 snap 和卡片 ID 讀取詳情及路徑。結果包含版本和證據位置，仍需人工判讀。</p>')+
 card('最近成功查詢',table(['時間','金鑰','版本','操作','回傳筆數','追蹤碼'],d.log.map(x=>[esc(x.created.slice(0,19)),'#'+x.kid,'#'+x.snap,esc(x.operation),x.hits,esc(x.trace)])))
}
let traceNumber=0;
async function displayTrace(id,mode='up',depth=4){
 const request=++traceNumber;
 const snap=s.snap;
 const d=await api('trace',{uid:id,mode,depth,snap});
 if(request!==traceNumber||snap!==s.snap)return;
 const nodes=new Map(d.nodes.map(c=>[c.id,c]));
 const byNode=new Map();
 for(const edge of d.edges){
  if(!byNode.has(edge.dst))byNode.set(edge.dst,[]);
  byNode.get(edge.dst).push(edge)
 }
 const links=c=>(byNode.get(c.id)||[]).map(e=>{
  const u=nodes.get(e.src);
  return '<div class="crumb">'+esc(u.name)+' '+(e.direction==='reverse'?'←':'→')+' '+badge(e.relation.split(' ')[0],e.candidate?'maybe':'')+(e.candidate?' 候選':'')+'</div>'
 }).join('');
 const lines=d.nodes.map(c=>'<div class="step"><span class="hop">'+c.hop+'</span><div>'+links(c)+
  row(b('open',c.name,c.id)+badge(c.language)+badge(c.kind,c.kind)+(c.change==='+'?badge('新出現'):c.change==='~'?badge('內容異動','maybe'):''))+
  '<small>'+esc(c.file)+' · L'+c.line+'–'+c.end+'</small></div></div>').join('');
 const old=d.comparison;
 const compare=old?'<details><summary>比較 #'+old.snap+'　新增 '+old.added_links+' 條關聯，移出 '+old.removed_links+' 條</summary>'+
 '<p>比較本次查詢範圍，移出可能是呼叫路徑改變或版本已刪除。'+(old.truncated?'兩版中至少一版受顯示上限影響。':'')+'</p>'+
 row(old.removed.map(c=>b('evidence','舊版 · '+c.name,old.snap+':'+c.id)).join(''))+'</details>':'';
 const html='<h2>'+esc(d.nodes[0].name)+'</h2><p>快照 #'+snap+' · '+esc(d.rev.slice(0,12))+'　'+d.nodes.length+' 張卡片，'+d.edges.length+' 條關聯</p>'+
 form('trace',fieldHidden('uid',id)+'<select aria-label="追蹤方向" name="mode">'+options(Object.entries(directionNames),mode)+'</select>'+
 '<select aria-label="追蹤深度" name="depth">'+options(Array.from({length:8},(_,i)=>[i+1,(i+1)+' 層']),depth)+'</select>'+button('重新追蹤'))+
 '<small>'+(mode==='flow'?'沿呼叫、寫入與資料表流向讀取端，同名表須核對 Schema。':mode==='up'?'找出可能受這張卡片影響的呼叫端。':'查看可能呼叫的方法、存取的資料表和觸發的錯誤。')+' 箭頭表示原始關聯方向，靜態分析無法證明實際執行。'+(d.truncated?'已達層數或顯示上限。':'')+'</small>'+
 compare+'<div class="traceSteps">'+lines+'</div>';
 if($('dialog').open)$('body').innerHTML=html;else show(html)
}

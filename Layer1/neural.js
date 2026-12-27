'use strict';
const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const rows=JSON.parse($('data').textContent),modes=['offline','dense','cross','both'],labels=['2.3 離線','加 Embedding','加 Cross-Encoder','兩者併用'];
let group='blind',ticket='',mode='both';
function render(){
 const sub=rows.filter(x=>x.group===group),r=sub.find(x=>x.id===ticket)||sub[0];ticket=r.id;
 for(const g of ['blind','regression'])$(g).classList.toggle('on',g===group);
 $('scores').innerHTML=modes.map((k,i)=>{
  const ranks=sub.map(x=>x.ranks[k]||Infinity),hit=n=>ranks.filter(u=>u<=n).length,mrr=ranks.reduce((a,u)=>a+1/u,0)/sub.length;
  return '<div class="metric">'+labels[i]+'<b>'+hit(5)+' / '+sub.length+'</b><small>前五名命中</small><div class="track">'+ranks.map((u,j)=>'<i class="'+(j<hit(5)?'h':'')+'"></i>').join('')+'</div><small>首位 '+hit(1)+'　前二十 '+hit(20)+'　MRR '+mrr.toFixed(3)+'</small></div>'
 }).join('');
 $('finding').textContent='目標已建卡 '+sub.filter(x=>x.target).length+' / '+sub.length+'。'+(group==='blind'?'唯一新增命中是 Double Commander #2651。單加重排從第 7 升到第 4，兩者併用升到第 2。SynEdit #112 則從第 13 退到第 22。':'前五命中總數相同，但首位從 6 題降到 3 題。#1918 進入前五，#1537 退出前五。');
 $('cases').innerHTML='<div class="head"><b>工單與排名</b><span>基準</span><span>向量</span><span>重排</span><span>併用</span></div>'+sub.map(x=>'<button class="ticket '+(x.id===ticket?'active':'')+'" data-id="'+esc(x.id)+'"><div><small>'+esc(x.project.split('/')[1]+' #'+x.number)+'</small>'+esc(x.zh)+'</div>'+modes.map(k=>'<span class="'+(x.ranks[k]&&x.ranks[k]<=5?'hit':'')+'">'+(x.ranks[k]||(x.target?'—':'缺'))+'</span>').join('')+'</button>').join('')+'<div class="legend">綠底表示前五名。「—」表示已建卡但未召回，「缺」表示沒有吻合的目標卡片。名次愈小愈好。</div>';
 const url='https://github.com/'+r.project+'/',link=(path,label)=>'<a href="'+esc(url+path)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+' ↗</a>';
 $('details').innerHTML='<div>'+link('issues/'+r.number,r.project+' #'+r.number)+'</div><h2>'+esc(r.title)+'</h2><small>'+r.count.toLocaleString()+' 張程式卡　·　'+esc(r.scope.join('、'))+'</small><div class="target"><small>核對的修復方法</small><h3>'+esc(r.method)+'</h3>'+link('blob/'+r.revision+'/'+r.path+'#L'+r.line,r.path+' · L'+r.line)+'　'+link('commit/'+r.fix,'修復差異')+'</div><div class="row"><h3>'+(r.ranks[mode]?'目標第 '+r.ranks[mode]+' 名':r.target?'已建卡，未進候選':'未建立相符程式卡')+'</h3><select id="mode" aria-label="檢索方式">'+modes.map((k,i)=>'<option value="'+k+'" '+(mode===k?'selected':'')+'>'+labels[i]+'</option>').join('')+'</select></div><small>排名前五的候選方法。各模式分數只供當次排序。</small>'+r.top[mode].map((x,i)=>'<article class="item '+(x.id===r.target?'ok':'')+'"><strong>'+(i+1)+'</strong><div><b>'+esc(x.name)+(x.id===r.target?'　✓ 命中':'')+'</b><small>'+esc(x.path)+' · L'+x.line+'</small><small>排序分數 '+x.score.toFixed(3)+(x.dense!=null?'　向量 '+x.dense.toFixed(3):'')+(x.logit!=null?'　重排 '+x.logit.toFixed(3):'')+'</small></div></article>').join('');
 $('mode').onchange=e=>{mode=e.target.value;render()};
}
for(const g of ['blind','regression'])$(g).onclick=()=>{group=g;ticket='';render()};
$('cases').onclick=e=>{const el=e.target.closest('[data-id]');if(el){ticket=el.dataset.id;render();if(innerWidth<940)$('details').scrollIntoView()}};
render();$('fallback').hidden=true;

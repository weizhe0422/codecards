// Exercise the actual explorer embedded in both generated previews without external packages.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const path=require('node:path');
class Element {
 constructor(tag){this.tag=tag;this.children=[];this.value='';this.dataset={};this.classList={toggle(){}}}
 setAttribute(key,value){this[key]=value}
 appendChild(child){this.children.push(child)}
 replaceChildren(...args){this.children=args}
 querySelectorAll(selector){assert.equal(selector,'[data-key]');return this.children.filter(c=>c.dataset.key)}
}
function data(html,id){
 const scripts=html.matchAll(/<script ([^>]+)>(.*?)<\/script>/gs);
 for(const [,attrs,text] of scripts)if(attrs.includes('id="'+id+'"'))return JSON.parse(text);
 throw Error('Missing embedded '+id);
}
for(const lang of ['zh-Hant','en']){
 const base=path.join(__dirname,'../docs',lang==='en'?'en':'');
 const index=fs.readFileSync(path.join(base,'index.html'),'utf8');
 const rows=data(index,'sql51data');
 assert.equal(rows.length,19);
 for(const row of rows)for(const variant of [row,row.delphi,row.plsql]){
  assert(variant.refs.some(([,name])=>name.includes('ZX_LOT_EVT')));
  assert(variant.source.length>10);
 }
 const html=data(fs.readFileSync(path.join(base,'studio.html'),'utf8'),'snapshot').cards;
 const graph=data(html,'sourceIndex').knowledge;
 assert(graph.nodes.length>10&&graph.issues.length);
 const script=html.match(/<script id="sourceScript">(.*?)<\/script>/s)[1].split('// Full text stays local.')[0];
 const window={},document={documentElement:{lang},createElement:tag=>new Element(tag)};
 vm.runInNewContext(script,{window,document});
 const root=new Element('div');
 window.ccKnowledge(root,graph,null,true);
 const [head,bar,hint,main]=root.children[0].children;
 const [filter,kind,toggle,language]=bar.children;
 const [list,detail]=main.children;
 const initial=head.textContent;
 assert.equal(initial.startsWith('Knowledge'),lang==='en');
 assert(hint.textContent.length);
 kind.value='DATA';kind.onchange();
 filter.value='book_inventory';filter.oninput();
 assert(list.children.length>1);
 assert.equal(detail.children[1].textContent,'BOOK_INVENTORY');
 const edge=detail.children.find(x=>x.className==='k6edge');
 assert(edge);edge.onclick();
 assert.notEqual(detail.children[1].textContent,'BOOK_INVENTORY');
 filter.value='';filter.oninput();toggle.onclick();
 assert.equal(kind.disabled,true);
 assert.equal(detail.children[1].textContent,graph.issues[0].reason);
 language.onclick();assert.notEqual(initial,head.textContent);
 toggle.onclick();assert.equal(kind.disabled,false);
 console.log(lang,'57 tour fixtures + card search, links, audit and language switch OK');
}

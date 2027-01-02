// The overview names the job that runs and the job that waits behind it, each with its own button to cancel it.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../Layer1/hub',name+'.js'),'utf8');
const source=read('ui').split("document.addEventListener('click'")[0]+read('insights').split('function auditPanel(')[0];
const system={id:1,name:'Catalog',site:'Demo',branch:'main',live:1,rev:'0123456789abcdef',created:'2027-01-02T03:04:05',detail:'',cards:9,gaps:0,changes:0,job:2,waiting:null};
function state(role,values){
 const page={counts:{all:1},items:[{...system,...values}],total:1,offset:0};
 const html=vm.runInNewContext(source+'\ns=state;fleetPage=page;fleet()',{state:{role,systems:[]},page,document:{getElementById:()=>({addEventListener(){}})}});
 return [...html.matchAll(/<td>(.*?)<\/td>/gs)].map(m=>m[1]).find(cell=>cell.includes('class="tag'));
}
const stops=html=>[...html.matchAll(/data-act="cancel" data-key="(\d+)"/g)].map(m=>Number(m[1]));
const words=html=>html.replace(/<[^>]*>/g,' ').replace(/\s+/g,' ').trim();
for(const role of ['owner','editor']){
 const both=state(role,{status:'running',detail:'解析檔案',waiting:3});
 assert.deepEqual(stops(both),[2,3]);
 assert.equal(words(both),'索引中 工作 #2 取消 解析檔案 等候 工作 #3 取消');
 assert.deepEqual(stops(state(role,{status:'running'})),[2]);
 assert.deepEqual(stops(state(role,{status:'queued',job:3})),[3]);
 for(const status of ['done','failed','cancelled'])assert.deepEqual(stops(state(role,{status})),[]);
}
for(const role of ['reviewer','reader']){
 const both=state(role,{status:'running',waiting:3});
 assert.deepEqual(stops(both),[]);
 assert.match(words(both),/索引中 工作 #2 .*等候 工作 #3/);
}
console.log('Overview of running and waiting jobs PASS');

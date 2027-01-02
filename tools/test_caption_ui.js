// A found card names the button that answers the question, and shows the rows of the form as they are in the file.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../Layer1/hub',name+'.js'),'utf8');
const source=read('ui').split("document.addEventListener('click'")[0]+read('insights').split('function auditPanel(')[0];
const card={id:'a1',kind:'CODE',name:'TfrmLot.One',file:'uLot.pas',line:12,end:15,text:'procedure TfrmLot.One;',links:[],why:['表單標題相同']};
function found(titles){
 const state={role:'reader',sid:1,snap:1,rev:'0123456789abcdef',total:1,docs:[],cases:0,source_ready:true,sourceMatches:{items:[],offset:0},history:[{id:1}],cards:[{...card,...titles}]};
 return vm.runInNewContext(source+"\ns=state;q='查詢批號';cards()",{state,document:{getElementById:()=>({addEventListener(){}})}});
}
const words=html=>html.replace(/<[^>]*>/g,' ').replace(/\s+/g,' ').trim();
const rows="    Caption = #26597#35426 +\n      #25209#34399";
const html=found({titles:[{text:'查詢批號',same:true,file:'uLot.dfm',line:4,end:5,source:rows},{text:'<b>&',same:false,file:'a<b.dfm',line:9,end:9,source:"Caption = '<b>&'"}]});
assert.ok(html.includes('<pre>'+rows+'</pre>'));
assert.match(words(html),/表單標題相同 表單標題「查詢批號」 uLot\.dfm · L4–5 /);
assert.ok(html.includes('表單標題「&#60;b&#62;&#38;」')&&html.includes('a&#60;b.dfm · L9<')&&!html.includes('<b>&'));
assert.ok(html.indexOf('uLot.dfm')<html.indexOf('procedure TfrmLot.One;'));
assert.ok(!words(found({})).includes('表單標題「'));
console.log('Captions of a found card PASS');

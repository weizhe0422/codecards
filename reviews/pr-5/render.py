"""Pass live workspace search results to the real Hub rendering functions using Node."""
import subprocess,json,sys,re
from pathlib import Path
import team
from test_captions import Workspace,unit,button,codes,form
ctx=Workspace()
ctx.setUp()
script="""
const fs=require('node:fs'),vm=require('node:vm');
const read=name=>fs.readFileSync('hub/'+name+'.js','utf8');
const source=read('ui').split("document.addEventListener('click'")[0]+read('insights').split('function auditPanel(')[0];
const {state,query}=JSON.parse(fs.readFileSync(0,'utf8'));
process.stdout.write(vm.runInNewContext(source+"\\ns=state;q=query;cards()",{state,query,document:{getElementById:()=>({addEventListener(){}})}}));
"""
try:
    ui=form('\n'.join([button(codes('機台(1)')),button(codes('機台(2)'),'OnClick = Two','Button2: '),button(codes('查詢')+' +\n      '+codes('批號'),'OnClick = Three','Button3: ')]))
    ctx.index({'uLot.pas':unit(),'uLot.dfm':ui})
    failures=[]
    for q in ('查詢批號','機台(1)','機台(2)'):
        state=ctx.go('state',q=q)
        html=subprocess.check_output(['node','-e',script],input=json.dumps(dict(state=state,query=q)),text=True,cwd=Path(team.__file__).parent)
        hits=re.findall(r'<p class="match">表單標題相同[^<]*</p><section class="formTitle"><strong>表單標題「(.*?)」</strong>',html)
        print('Query',q,'UI exact matches:',hits)
        if q=='查詢批號':
            assert 'uLot.dfm · L' in html and 'Caption = #26597#35426 +\n      #25209#34399' in html
        if hits!=[q]:failures.append(q)
    if '--strict' in sys.argv:assert not failures,failures
finally:ctx.doCleanups()

"""Render the actual fleet/queue JS with data from Hub.dispatch. Requires Node.js."""
import threading, subprocess, json
from pathlib import Path
from unittest.mock import patch
import team
import test_hub_worker as fixtures

js="""
const fs=require('fs'),vm=require('vm');
const base=process.argv[1];
const read=name=>fs.readFileSync(base+'/'+name+'.js','utf8');
const src=read('ui').split("document.addEventListener('click'")[0]+ '\\n'+read('insights').split('function auditPanel(')[0];
const entries=JSON.parse(fs.readFileSync(0,'utf8'));
for(const entry of entries){
  const result=vm.runInNewContext(src+'\\ns=fixture.state; fleetPage=fixture.fleet; sid=s.sid; [fleet(),systems()]',{fixture:entry,document:{getElementById:()=>({addEventListener:()=>{}})},location:{origin:'http://localhost'}});
  const buttons=h=>[...h.matchAll(/data-act="cancel" data-key="([0-9]+?)"/g)].map(match=>Number(match[1]));
  console.log(entry.step,'fleet cancel IDs',buttons(result[0]),'queue cancel IDs',buttons(result[1]),'fleet label',entry.fleet.items[0].status);
}
"""
t=fixtures.Worker()
t.setUp()
entered=threading.Event()
release=threading.Event()
def pause(*args):
    entered.set()
    release.wait(30)
    raise team.hub_worker.Cancelled()
entries=[]
def capture(step):
    entries.append(dict(step=step,state=t.go('state',summaryOnly=True),fleet=t.go('fleet')))
try:
    with patch.object(team.hub_worker,'run',pause):
        t.go('sync')
        assert entered.wait(20)
        capture('after first sync')
        t.go('sync')
        capture('after second sync')
        t.go('cancel',id=entries[-1]['fleet']['items'][0]['waiting'])
        capture('after cancelling in fleet')
        assert not t.hub.stop.is_set()
        t.go('cancel',id=t.hub.current)
        assert t.hub.stop.is_set()
        release.set()
        t.wait()
    subprocess.run(['node','-e',js,str(Path(team.__file__).parent/'hub')],input=json.dumps(entries),text=True,check=True)
finally:
    release.set()
    t.doCleanups()

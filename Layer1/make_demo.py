"""Render the offline replay from the same trial decisions as the local service."""
import json
from pathlib import Path
import tempfile
from jobs import Manager
def build(path):
    with tempfile.TemporaryDirectory() as tmp:
        engine=Manager(Path(tmp)).registry
        data=engine.view(True)['groups']
        selected=[g for g in data if (g['call'],g['arity']) in [('DBBridge.SendSQL',2),('Logger.WriteLog',1)]]
        for g in selected:
            g['runs']={}
            for mask in range(1,1<<len(g['scopes'])):
                scopes=[s['identity'] for i,s in enumerate(g['scopes']) if mask & (1<<i)]
                for mode in ['QUERY','WRITE','AUTO','IGNORE']:
                    for pos in range(1,g['arity']+1):
                        obj=dict(lab=True,key=g['key'],revision=g['revision'],scopes=scopes,mode=mode,pos=pos,service='DemoGateway')
                        result=engine.preview(obj)
                        g['runs'][f'{mask}-{pos}-{mode}']={k:result[k] for k in ('totals','issues','rows')}
    page=Path(__file__).with_name('replay.template').read_text(encoding='utf8')
    page=page.replace('@@DATA@@',json.dumps(selected,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))
    path.write_text(page,encoding='utf8')

if __name__=='__main__':build(Path('CodeCards-Replay.html'))

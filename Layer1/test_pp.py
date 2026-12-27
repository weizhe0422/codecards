import unittest,tempfile,time,json,zipfile
from unittest.mock import patch
from pathlib import Path
from jobs import Manager,git
from pattern_demo import fixture,scan,commit
import pp_engine as engine
from pp_library import Library,Problem,approved_plan
from gap_review import Desk
class Patterns(unittest.TestCase):
    def test_logic(self):
        v=engine.derive('Delphi','initialization\n OpenA();')
        self.assertEqual(v,engine.derive('Delphi','initialization\n OpenB();'))
        r=dict(id='T',spec=v)
        s="unit T; interface implementation\ninitialization\n OpenB();\nend."
        self.assertEqual(len(engine.candidates(s,'Delphi',[r],[])),1)
        self.assertEqual(engine.candidates(s,'Delphi',[r],[(1,2)]),[])
        v['fixed']=[[1,'opena']]
        self.assertEqual(engine.candidates(s,'Delphi',[r],[]),[])
        for src in [s.replace('initialization',"// initialization"),s[:-1],s.replace('initialization','{$IFDEF X}\ninitialization')]:
            self.assertEqual(engine.candidates(src,'Delphi',[r],[]),[])
        self.assertFalse(engine.derive('Delphi','procedure Bad(;\nbegin'))
        self.assertTrue(engine.derive('Delphi','procedure Good;\nbegin end;'))
    def test_oracle(self):
        s="create or replace procedure FillStore is\nbegin\n null;\nend;"
        rule=dict(id='SQL',spec=engine.derive('PL/SQL',s))
        self.assertEqual(engine.candidates(s+'\n/','PL/SQL',[rule],[])[0]['name'],'FILLSTORE')
        self.assertEqual(engine.candidates(s,'PL/SQL',[rule],[(1,4)]),[])
    def test_invalid(self):
        with self.assertRaises(Problem):approved_plan(dict(decision='PROPOSE',fixed=[3]),{1:'a'})
        with self.assertRaises(Problem):approved_plan(dict(decision='execute',fixed=[]),{})
class Repos(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.m=Manager(self.root/'data'/'runs');desk=Desk(self.m)
        self.lib=Library(self.m,desk)
        self.repo=[fixture(self.root,n,c) for n,c in [('Alpha','StartA'),('Beta','StartB')]]
        self.ids=[scan(self.m,p) for p in self.repo]
    def act(self,r,action):
        return self.lib.dispatch(dict(action=action,id=r['id'],revision=r['revision'],actor='Reviewer',confirm=True))
    def wait(self,r):
        for _ in range(3000):
            if not self.lib.busy.locked():break
            time.sleep(.03)
        return next(v for v in self.lib.dispatch(dict(action='list'))['rules'] if v['id']==r['id'])
    def test_all(self):
        with self.assertRaises(Problem):self.lib.sources(self.ids[:1]*2)
        pr=self.lib.dispatch(dict(action='preview',jobs=self.ids))
        self.assertEqual(len(pr['groups']),2)
        def propose(i,local=True):
            return self.lib.dispatch(dict(action='propose',jobs=self.ids,token=pr['groups'][i]['token'],local=local,version=self.lib.desk.version))
        self.lib.desk.configure(dict(url='http://127.0.0.1:5555/v1/chat/completions',version=self.lib.desk.version,model='loopback'))
        with patch('gap_model.ask',return_value=dict(decision='PROPOSE',fixed=[],title='起始',reason='共同特徵',exclude='註解',test='對照')) as model:
            r=propose(0,False)
            self.assertEqual(len(model.call_args.args[-1]['samples']),2)
        with self.assertRaises(Problem):self.act(r,'approve')
        (self.repo[0]/'new.md').write_text('moved branch')
        commit(self.repo[0])
        r=self.wait(self.act(r,'test'))
        self.assertEqual(r['state'],'passed',r)
        for v in r['report']:
            self.assertEqual(v['commit'],self.m.items[v['job']]['commit'])
            self.assertEqual((v['before'],v['after'],v['eligible']),(4,6,8))
        self.assertNotEqual(r['report'][0]['commit'],git(self.repo[0],'rev-parse','HEAD'))
        r2=self.wait(self.act(propose(1),'test'))
        self.assertEqual(r2['state'],'passed')
        r=self.act(r,'approve')
        with self.assertRaises(Problem):self.act(r2,'approve')
        r2=self.wait(self.act(r2,'test'))
        self.assertEqual(r2['state'],'passed',r2)
        r2=self.act(r2,'approve')
        m=Manager(self.m.root)
        j=scan(m,self.repo[0])
        self.assertEqual(m.items[j]['coverage']['pas']['common'],0)
        with zipfile.ZipFile(m.folder(j)/'result.zip') as z:
            d=json.loads(z.read('cards.json'))
            self.assertEqual(len(d['extension_hits']),2)
            self.assertEqual(len(json.loads(z.read('Parser.json'))['extensions']),2)
        self.assertEqual(m.items[scan(m,self.repo[0],['ast'],'WIN32')]['extensions'],[])
        other=fixture(self.root,'Other','StartC')
        self.assertFalse(m.items[scan(m,other)]['extensions'])
        self.act(r,'pause')
        self.assertEqual(m.items[scan(m,self.repo[0],['tree'])]['coverage']['pas']['common'],2)
        self.assertFalse(list(self.m.root.glob('pp-test-*')))
    def test_fail_on_negative_and_stale(self):
        import sqlite3
        repo=self.repo[0]
        (repo/'Extra.pas').write_text('unit Extra;\ninterface\nimplementation\ninitialization\n  Other();\nend.\n')
        commit(repo)
        self.ids=[scan(self.m,r,['builtin']) for r in self.repo]
        raw=self.lib.packet(self.ids,0)
        extra=next(v for v in raw['samples'] if v['path']=='Extra.pas')
        desk=self.lib.desk
        j=self.ids[0];key=next(k for k,r in desk.read(j)[0].items() if r['path']==extra['path'])
        def mark(state):
            db=desk.db(j)
            db.execute('INSERT OR REPLACE INTO answers VALUES (?,?)',(key,json.dumps(dict(review=state,cause='LIFECYCLE',anchor='initialization',rule='test',test='test'))))
            db.commit();db.close()
        mark('rejected')
        def proposal():
            groups=self.lib.sources(self.ids)[0]
            g=next(v for v in groups if v['spec']['family']=='initialization')
            return self.lib.dispatch(dict(action='propose',jobs=self.ids,token=g['token'],local=True))
        r=self.wait(self.act(proposal(),'test'))
        self.assertEqual(r['state'],'failed',r)
        self.assertIn('已退回',str(r['report'][0]['reasons']))
        with self.assertRaises(Problem):self.act(r,'approve')
        mark('pending')
        r=proposal()
        mark('rejected')
        with self.assertRaises(Problem):self.act(r,'test')
    def test_model_bounds(self):
        from pp_library import cluster
        pack=self.lib.packet(self.ids,0)
        data=dict(title='共通',reason='相同',exclude='註解',test='正例',decision='PROPOSE')
        with self.assertRaises(Problem):cluster(pack,dict(data,members=[dict(id=0,start=1,end=20),dict(id=1,start=12,end=13)]))
        _,manual=cluster(pack,dict(data,members=[dict(id=0,start=12,end=12),dict(id=1,start=12,end=12)]))
        self.assertEqual(manual['decision'],'MANUAL')

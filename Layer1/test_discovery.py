"""No real network access. AI calls target an in-process loopback test server."""
import http.server
import json
import os
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import ai_review
import bridge
from discovery import ReviewError, combine, fixtures
from jobs import Manager, git, HOME, InputError

def trial(g,lab=True,pos=2,scopes=None,mode='AUTO'):
    return dict(key=g['key'],revision=g['revision'],lab=lab,pos=pos,mode=mode,service='DemoGateway',
                scopes=scopes or [s['identity'] for s in g['scopes']],actor='QA',note='Verified fixture and contract')

class Studio(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp=Path(td.name)
        self.manager=Manager(self.tmp/'runs')
        self.reg=self.manager.registry

    def get(self,name='DBBridge.SendSQL',arity=2,lab=True):
        return next(x for x in self.reg.view(lab)['groups'] if x['call']==name and x['arity']==arity)
    def commit(self,request):
        return self.reg.publish(dict(request,token=self.reg.preview(request)['token']))
    def test_three_systems(self):
        g=self.get()
        self.assertEqual((g['hits'],g['positions'],g['risk']),(6,[1,2],'MIXED'))
        self.assertEqual(self.get(arity=3)['hits'],1)
        self.assertEqual(self.get('Logger.WriteLog',1)['risk'],'SINK')
        x=self.reg.preview(trial(g))
        self.assertEqual(x['totals'],dict(MATCH=4,POSITION=1,UNKNOWN=1,edges=4))
        self.assertTrue(x['issues'])
        with self.assertRaises(ReviewError):self.commit(trial(g))
    def test_commit_scopes_and_reuse(self):
        g=self.get()
        scope=['lab-ReserveA','lab-TransferB']
        body=trial(g,scopes=scope)
        report=self.reg.preview(body)
        self.assertEqual(report['totals'],dict(MATCH=4,UNKNOWN=1,edges=4))
        self.assertEqual(self.commit(body)['changed'],2)
        with self.assertRaises(ReviewError):self.reg.preview(body)
        other=Manager(self.tmp/'runs').registry
        self.assertEqual(len(other.history(True)),2)
        self.assertEqual(other.history(False),[])
        self.assertEqual(other.active('lab-MonitorC'),[])
        for key in scope:
            self.assertEqual(other.active(key)[0]['service'],'DemoGateway')
    def test_exclude_log(self):
        g=self.get('Logger.WriteLog',1)
        with self.assertRaises(ReviewError):self.commit(trial(g,pos=1))
        self.commit(trial(g,mode='IGNORE'))
        self.assertEqual(self.reg.active('lab-ReserveA')[0]['mode'],'IGNORE')
        self.assertEqual(self.reg.preview(trial(self.get('Logger.WriteLog',1),mode='IGNORE'))['totals']['edges'],0)
    def test_wrong_mode(self):
        x=trial(self.get(),scopes=['lab-ReserveA'],mode='QUERY')
        self.assertEqual(self.reg.preview(x)['totals']['MODE'],1)
        with self.assertRaises(ReviewError):self.commit(x)
    def test_stale_or_unreviewed(self):
        x=trial(self.get(),scopes=['lab-TransferB'])
        token=self.reg.preview(x)['token']
        with self.assertRaises(ReviewError):self.reg.publish(dict(x,token=token,service='New'))
        with self.assertRaises(ReviewError):self.reg.publish(dict(x,token=token,actor=''))
        with self.assertRaises(ReviewError):self.reg.publish(dict(x,token=token,lab=False))
        self.assertFalse(self.reg.history(True))
    def test_version_disable_restore(self):
        for i,mode in enumerate(['AUTO','OFF','AUTO'],1):
            self.commit(trial(self.get(),mode=mode,scopes=['lab-ReserveA']))
            self.assertEqual(len(self.reg.history(True)),i)
            self.assertEqual(bool(self.reg.active('lab-ReserveA')),mode!='OFF')
    def test_list_assembly(self):
        lines=(HOME/'lab/TransferB.pas').read_text().splitlines()
        rules=[dict(id='v1',arity=2,call='DBBridge.SendSQL',sql_arg=2,service='my svc',mode='AUTO')]
        e,g,c=bridge.scan({'T.pas':lines},dict(wrappers=[],reviewed=rules))
        self.assertEqual([x['dst'] for x in e],['LOAN_ROUTE','MOVE_LOG'])
        self.assertEqual(len(c),2)
        self.assertFalse(g)
    def test_list_dynamic(self):
        lines=(HOME/'lab/TransferB.pas').read_text().replace("Buffer.Add('select LOAN_ID');","Buffer.Add(ProcSQL);").splitlines()
        rules=[dict(id='v1',arity=2,call='DBBridge.SendSQL',sql_arg=2,service='x',mode='AUTO')]
        e,g,c=bridge.scan({'T.pas':lines},dict(wrappers=[],reviewed=rules))
        self.assertEqual([x['dst'] for x in e],['MOVE_LOG'])
        self.assertTrue(g)
    def test_real_repos(self):
        # Independent repositories with different parameter positions.
        def run(p,fab='A',branch='main'):
            j=self.manager.start(dict(repo=str(p),branch=branch,fab=fab,environment='TEST'))
            for _ in range(500):
                if self.manager.active is None:break
                time.sleep(.03)
            status=self.manager.items[j]
            self.assertEqual(status['state'],'done',status)
            folder=self.manager.folder(j)
            self.assertFalse((folder/'work').exists())
            with zipfile.ZipFile(folder/'result.zip') as z:return json.loads(z.read('cards.json'))
        roots={}
        for f in (HOME/'lab').glob('*.pas'):
            p=self.tmp/f.stem
            roots[f.stem]=p
            p.mkdir()
            (p/f.name).write_bytes(f.read_bytes())
            git(p,'init','-q')
            git(p,'symbolic-ref','HEAD','refs/heads/main')
            git(p,'add','.')
            git(p,'-c','user.name=Demo','-c','user.email=test@localhost','-c','commit.gpgSign=false','commit','-qm','demo')
            git(p,'branch','release')
            self.assertFalse(run(p)['sql_calls'])
        g=self.get(lab=False)
        ids=[s['identity'] for s in g['scopes'] if s['system']!='MonitorC']
        self.commit(trial(g,lab=False,scopes=ids))
        for name,p in roots.items():
            doc=run(p)
            self.assertEqual(len(doc['sql_calls']),0 if name=='MonitorC' else 2)
            self.assertFalse(any(c['name']=='PHANTOM' for c in doc['cards']))
        self.assertEqual(self.get(lab=False)['hits'],6)
        self.assertFalse(run(roots['ReserveA'],'B')['sql_calls'])
        self.assertFalse(run(roots['ReserveA'],branch='release')['sql_calls'])
        with self.assertRaises(InputError):
            self.manager.start(dict(repo=str(roots['ReserveA']),branch='main',fab='A',environment='TEST',
                patterns=[dict(call='DBBridge.SendSQL',id='r',mode='AUTO',service='s',sql_arg=2)]))

class Models(unittest.TestCase):
    def setUp(self):
        self.group=next(g for g in combine(fixtures()) if g['risk']=='MIXED')
    def test_minimized(self):
        with patch.dict(os.environ,{'CODECARDS_URL':'','CODECARDS_MODEL':''}):
            r=ai_review.inspect(self.group)
            self.assertFalse(r['enabled'])
            payload=json.dumps(r['payload'])
            for text in ['ReserveA','BOOK_INVENTORY','SITE_A','LOAN_ROUTE','where STATE','.pas']:self.assertNotIn(text,payload)
            self.assertIn('DBBridge.SendSQL',payload)
            with self.assertRaises(ReviewError):ai_review.analyze(self.group,r['token'])
    def test_loopback(self):
        class Fake(http.server.BaseHTTPRequestHandler):
            response=dict(decision='REVIEW',pos=None,reason='mixed',verify='inspect')
            code=200
            def log_message(self,*a):pass
            def do_POST(self):
                Fake.sent=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                self.send_response(Fake.code)
                self.end_headers()
                self.wfile.write(json.dumps(dict(choices=[dict(message=dict(content=json.dumps(Fake.response)))])).encode())
        server=http.server.HTTPServer(('127.0.0.1',0),Fake)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        url='http://127.0.0.1:%d/v1/chat/completions'%server.server_port
        with patch.dict(os.environ,dict(CODECARDS_URL=url,CODECARDS_MODEL='local-test',CODECARDS_KEY='')):
            x=ai_review.inspect(self.group)
            self.assertEqual(ai_review.analyze(self.group,x['token']),Fake.response)
            self.assertEqual(Fake.sent,x['payload'])
            Fake.response['pos']=7
            with self.assertRaises(ReviewError):ai_review.analyze(self.group,x['token'])
            with self.assertRaises(ReviewError):ai_review.analyze(self.group,'bad-preview')
            Fake.code=307
            with self.assertRaises(ReviewError):ai_review.analyze(self.group,x['token'])

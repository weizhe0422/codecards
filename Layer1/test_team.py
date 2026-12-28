import json, tempfile, time, unittest, threading, http.client
from pathlib import Path
from unittest.mock import patch
import app, jobs, team, hub_index as ix

CS='''class Orders {
 [HttpGet]
 public void LoadOrder() {
   var q = "select id from catalog";
   if (q == null) throw new Exception("ERR_EMPTY");
 }
 void Setup() { button.Click += LoadOrder; }
}'''
PAS="""unit Example;
interface
procedure Run;
implementation
procedure Run;
begin
  NotifyFail('missing');
  ShowMessage('ERR_HELLO');
end;
end."""
SQL="""create or replace procedure Reserve as
begin
  update BOOKS set status = 1;
  raise_application_error(-20002,'not available');
end;"""

class Workspace(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.repo=self.root/'test repo'
        self.repo.mkdir()
        jobs.git(self.repo,'init','-q')
        jobs.git(self.repo,'symbolic-ref','HEAD','refs/heads/main')
        (self.repo/'Example.pas').write_text(PAS)
        (self.repo/'Reserve.sql').write_text(SQL)
        self.commit()
        self.server=app.start_server(self.root/'runs',private=True)
        self.addCleanup(self.server.server_close)
        self.h=self.server.hub
        self.sid=self.do('register',name='Catalog',site='Demo',branch='main',repo=str(self.repo))['sid']
        self.wait()
        self.addCleanup(self.wait)

    def commit(self):
        jobs.git(self.repo,'add','.')
        jobs.git(self.repo,'-c','user.name=Test','-c','user.email=test@example.org','-c','commit.gpgSign=false','commit','-qm','fixture')
    def do(self,a,**kw):return self.h.dispatch(dict(action=a,sid=getattr(self,'sid',0),**kw),True)
    def wait(self):
        for _ in range(500):
            if not self.h.running:break
            time.sleep(.05)
        self.assertFalse(self.h.running)
        self.assertEqual(self.do('state')['queue'][0]['status'],'done',self.do('state')['queue'][0])
    def test_frozen(self):
        import zipfile
        job='1'*12
        path=self.h.manager.root/job
        path.mkdir()
        sample=(Path(__file__).parent/'sample'/'layer1.json').read_bytes()
        with zipfile.ZipFile(path/'result.zip','w') as z:z.writestr('layer1.json',sample)
        self.h.manager.items[job]=dict(id=job,state='done',branch='main',system='Catalog',fab='Demo',started='2000')
        with patch.object(self.h.manager,'folder',return_value=path):
            sid=self.do('import',job=job)['sid']
        state=self.h.dispatch(dict(action='state',sid=sid),True)
        self.assertEqual(state['total'],len(json.loads(sample)['cards']))
        self.assertTrue(state['edges'])
        self.assertTrue(self.h.dispatch(dict(action='state',q=state['cards'][0]['name'],sid=sid),True)['total'])
        with self.h.db() as db:self.assertTrue(db.execute('select compressed from originals where snap=?',(state['snap'],)).fetchone())
        with self.assertRaises(ValueError):self.h.dispatch(dict(action='sync',sid=sid),True)

    def test_incremental(self):
        state=self.do('state')
        self.assertTrue(any(x['name']=='BOOKS' and x['links'] for x in state['cards']))
        self.assertTrue(any(x['name']=='-20002' for x in state['cards']))
        self.assertEqual(state['reused'],0)
        c=self.do('state',q='BOOKS')['cards'][0]
        self.do('review',uid=c['id'],fp=c['fp'],status='pass')
        self.do('case',q='BOOKS',uid=c['id'])
        self.assertEqual(self.do('state',evaluate=True)['evaluation'][0]['rank'],1)
        self.do('sync');self.wait()
        self.assertEqual(self.do('state')['reused'],2)
        (self.repo/'Reserve.sql').write_text(SQL.replace('= 1','= 2'))
        self.commit()
        self.do('sync');self.wait()
        new=self.do('state')
        self.assertEqual(new['reused'],1)
        self.assertGreater(new['changes'],0)
        self.assertNotIn('pass',new['review'])
        self.assertEqual(self.do('state',snap=state['snap'])['review']['pass'],1)
        with self.assertRaises(ValueError):self.do('review',uid=c['id'],fp=c['fp'],status='pass')
    def test_patterns(self):
        before=self.do('state')
        self.assertIn(('notifyfail',1),before['suggestions'])
        self.do('rule',name='NotifyFail',kind='ERROR');self.wait()
        self.assertLess(self.do('state')['gaps'],before['gaps'])
        self.do('disable',name='NotifyFail');self.wait()
        self.assertEqual(self.do('state')['gaps'],before['gaps'])
        with self.assertRaises(ValueError):self.do('rule',name='.*',kind='ERROR')
    def test_links(self):
        c=self.do('state',q='BOOKS')['cards'][0]
        self.do('docs',csv='title,url,card_id\nGuide,https://example.org/guide,\nDetail,http://example.org/item,'+c['id'])
        with self.assertRaises(ValueError):self.do('docs',csv='title,url,card_id\nNew,https://example.org/new,\nBad,javascript:alert(1),')
        self.assertEqual(len(self.do('state')['docs']),2)
        with self.assertRaises(ValueError):self.do('docs',title='No',url='https://user:key@example.org')
        self.do('unlink',id=1)
        self.assertEqual(len(self.do('state')['docs']),1)
    def test_permissions(self):
        for role in ('editor','reader','reviewer'):
            key=self.do('user',name=role,role=role)['secret']
            cookie=self.h.dispatch(dict(action='login',name=role,secret=key))['cookie']
            state=self.h.dispatch(dict(action='state'),False,cookie)
            self.assertEqual(state['users'],[])
            for action in ('user','hook','preview','batch','revoke','register','rule'):
                with self.assertRaises(PermissionError):self.h.dispatch(dict(action=action,sid=self.sid),False,cookie)
            if role!='editor':
                with self.assertRaises(PermissionError):self.h.dispatch(dict(action='docs',sid=self.sid),False,cookie)
            self.do('revoke',name=role)
            with self.assertRaises(PermissionError):self.h.dispatch(dict(action='state'),False,cookie)
            self.assertNotIn(key.encode(),self.h.path.read_bytes())
    def test_hook(self):
        token=self.do('hook')['secret']
        o=dict(ref='refs/heads/main',checkout_sha='1'*40)
        def push(k,p):self.h.webhook(self.sid,k,'Push Hook','demo',p)
        with self.assertRaises(ValueError):push('invalid',o)
        with self.assertRaises(ValueError):push(token,dict(o,ref='refs/heads/other'))
        push(token,o);push(token,o);self.wait()
        self.assertEqual(len(self.do('state')['queue']),2)
    def test_evidence(self):
        self.h.desk.cfg.update(url='https://example.org/v1/chat/completions',model='local')
        preview=self.do('preview',q='BOOKS')
        cid=preview['data']['evidence'][0]['id']
        with patch('gap_model.ask',return_value={'answer':'test','citations':[cid]}) as mock:
            self.do('answer',q='BOOKS',token=preview['token'])
            self.assertEqual(mock.call_args.args[-1],preview['data'])
            mock.return_value={'answer':'test','citations':['unknown']}
            with self.assertRaises(ValueError):self.do('answer',q='BOOKS',token=preview['token'])
            self.h.desk.version='rotated'
            with self.assertRaises(ValueError):self.do('answer',q='BOOKS',token=preview['token'])
            self.assertEqual(mock.call_count,2)
    def test_web(self):
        s=self.server
        threading.Thread(target=s.serve_forever,daemon=True).start()
        self.addCleanup(s.shutdown)
        def req(path,body=None,cookie=''):
            con=http.client.HTTPConnection(s.authority,timeout=5)
            con.request('POST' if body else 'GET',path,json.dumps(body) if body else None,headers={'Content-Type':'application/json','X-Hub-Token':self.h.csrf,'Cookie':cookie})
            r=con.getresponse()
            data=r.read()
            con.close()
            return r.status,data,r.headers
        self.assertNotIn(s.token.encode(),req('/hub')[1])
        self.assertEqual(req('/api/hub',dict(action='state'))[0],403)
        key=self.do('user',name='test',role='reader')['secret']
        cookie=req('/api/hub',dict(action='login',name='test',secret=key))[2]['Set-Cookie'].split(';')[0]
        self.assertEqual(req('/api/hub',dict(action='state'),cookie)[0],200)
        self.assertEqual(req('/api/jobs',cookie=cookie)[0],401)
        self.assertEqual(req('/api/hub',dict(action='batch'),cookie)[0],403)
    @unittest.skipUnless(ix.ROSLYN.is_file(),'Roslyn not installed')
    def test_roslyn(self):
        result=ix.parse('Order.cs',CS,{},self.root)
        self.assertIn('Orders.LoadOrder',[c['name'] for c in result['cards']])
        self.assertTrue(any(c['name']=='catalog' and c['owner'] for c in result['cards']))
        self.assertTrue(any('Click' in c['name'] for c in result['cards']))
        self.assertTrue(any(c['kind']=='ERROR' for c in result['cards']))
        self.assertEqual(result['metrics']['Roslyn'][2],0)


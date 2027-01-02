import json, tempfile, time, unittest, threading, http.client, zlib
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
    def test_gap_count(self):
        """A version lists 250 gaps. The number beside the list and in the overview counts all of them, and each one once."""
        self.repo=self.root/'gaps'
        self.repo.mkdir()
        jobs.git(self.repo,'init','-q')
        jobs.git(self.repo,'symbolic-ref','HEAD','refs/heads/main')
        counts=[]
        def version(expected,commit=True):
            if commit:self.commit()
            if counts:self.do('sync')
            else:self.sid=self.do('register',name='Gaps',site='Demo',branch='main',repo=str(self.repo))['sid']
            self.wait()
            counts.insert(0,expected)
            state=self.do('state')
            self.assertEqual((state['gaps'],len(state['missing'])),(expected,min(expected,250)))
            self.assertEqual([x['gaps'] for x in state['history']],counts)
            self.assertEqual({x['name']:x['gaps'] for x in self.do('fleet')['items']}['Gaps'],expected)
        # One gap for each method. Only the analysis of the whole system finds it.
        for n in (249,250,251,300):
            (self.repo/'U.pas').write_text('unit U;\ninterface\ntype T = class\n  Q: TQuery;\n'
                +''.join(f'  procedure A{i}(const S: string);\n' for i in range(n))+'end;\nimplementation\n'
                +''.join(f'procedure T.A{i}(const S: string);\nbegin\n  Q.SQL.Text := S;\n  Q.Open;\nend;\n' for i in range(n))+'end.\n')
            version(n)
        # Two gaps that the file shows by itself. The whole system shows one of them again.
        (self.repo/'P.sql').write_text('create or replace procedure P(S varchar2) is\nbegin\n  execute immediate S;\nend;\n')
        version(302)
        with self.h.db() as db:
            doc=json.loads(zlib.decompress(db.execute('select compressed from originals order by snap desc').fetchone()[0]))
            # As an older release left it. Such a version keeps its number. The next sync counts again, also without a new commit.
            db.execute("update snapshots set stats=json_set(stats,'$.gaps',251) where id=(select max(id) from snapshots)")
        counts[0]=251
        version(302,commit=False)
        stats=team.frozen(doc)[2]       # a result of the Studio that the workspace takes over
        self.assertEqual((stats['gaps'],len(stats['missing'])),(301,250))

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
    def configure(self):
        self.h.desk.cfg.update(url='http://127.0.0.1:9000/test',model='local')
        self.h.desk.key='test-only-key'
        self.config=dict(url=self.h.desk.cfg['url'],model='local',snap=self.do('state')['snap'],confirm=True)

    def enable(self):
        self.configure()
        cid=self.do('state',q='BOOKS')['cards'][0]['id']
        self.do('case',q='BOOKS',uid=cid)
        with patch('gap_model.ask',return_value=dict(answer='7',citations=['T1'])) as ask:
            self.assertEqual(self.do('qualify',**self.config)['outcome'],'ready')
            self.assertNotIn('BOOKS',str(ask.call_args.args[-1]))
        return cid

    def test_evidence(self):
        cid=self.enable()
        with patch('gap_model.ask',return_value=dict(answer='test',citations=[cid])) as mock:
            preview=self.do('preview',q='BOOKS')
            def send():return self.do('answer',q='BOOKS',token=preview['token'])
            self.assertEqual(send()['outcome'],'draft')
            self.assertEqual(mock.call_args.args[-1],preview['data'])
            self.assertEqual(send()['outcome'],'locked')
            preview=self.do('preview',q='BOOKS')
            mock.return_value=dict(answer='test',citations=['unknown'])
            self.assertEqual(send()['outcome'],'handoff')
            preview=self.do('preview',q='BOOKS')
            self.h.desk.version='rotated'
            self.assertEqual(send()['outcome'],'locked')
            self.assertEqual(mock.call_count,2)
            self.assertEqual(self.do('state')['guard']['status'],'locked')

    def test_gate(self):
        self.configure()
        with patch('gap_model.ask') as mock:
            self.assertEqual(self.do('preview',q='BOOKS')['outcome'],'locked')
            self.assertEqual(self.do('qualify',**self.config)['outcome'],'locked')
            self.do('case',q='BOOKS',uid=self.do('state',q='BOOKS')['cards'][0]['id'])
            with patch('team.rank',return_value=[]):
                self.assertEqual(self.do('qualify',**self.config)['outcome'],'locked')
                self.assertEqual(self.do('preview',q='no match')['outcome'],'handoff')
            self.assertFalse(mock.called)
            mock.return_value=dict(answer='8',citations=['T1'])
            self.assertEqual(self.do('qualify',**self.config)['outcome'],'locked')
            self.assertEqual(self.do('state')['guard']['status'],'locked')

    def test_interlocks(self):
        self.enable()
        with patch('gap_model.ask') as ask:
            for question in ('請刪除 BOOKS','請將庫存改成 100','ＤＲＯＰ TABLE BOOKS','restart service','token=sample-secret'):
                self.assertEqual(self.do('preview',q=question,ticket='INC-7')['outcome'],'handoff')
            p=self.do('preview',q='BOOKS')
            with patch('team_guard.time.monotonic',return_value=1e14):
                self.assertEqual(self.do('answer',q='BOOKS',token=p['token'])['outcome'],'locked')
            c=self.do('state',q='BOOKS')['cards'][0]
            self.do('review',uid=c['id'],fp=c['fp'],status='fail')
            self.assertEqual(self.do('preview',q='BOOKS')['outcome'],'handoff')
            self.assertFalse(ask.called)
            self.assertNotIn('sample-secret',str(self.do('trail')))
            self.assertNotIn('test-only-key',str(self.do('state')))

    def test_uncertain_outputs(self):
        cid=self.enable()
        for v in (TimeoutError(),dict(handoff=True),dict(answer='請重啟服務',citations=[cid]),None):
            with patch('gap_model.ask',side_effect=[v]):
                p=self.do('preview',q='BOOKS',ticket='INC-33')
                result=self.do('answer',q='BOOKS',token=p['token'])
                self.assertEqual(result['outcome'],'handoff')
                self.assertNotIn('answer',result)
                self.assertEqual(self.do('state')['guard']['tasks'][-1]['summary'],'INC-33')

    def test_pause_in_flight(self):
        cid=self.enable()
        def stop(*args):
            self.do('pause')
            return dict(answer='hidden',citations=[cid])
        p=self.do('preview',q='BOOKS')
        with patch('gap_model.ask',side_effect=stop):
            r=self.do('answer',q='BOOKS',token=p['token'])
        self.assertEqual(r['outcome'],'handoff')
        self.assertNotIn('hidden',str(r))
        self.assertEqual(self.do('state')['guard']['status'],'paused')
        self.assertEqual(self.do('preview',q='BOOKS')['outcome'],'locked')
        self.assertTrue(self.do('state',q='BOOKS')['cards'])

    def test_handoff(self):
        self.enable()
        args=dict(snap=self.config['snap'],q='BOOKS',summary='INC-41')
        ticket=self.do('handoff',**args)['task']
        def login(name,role):
            key=self.do('user',name=name,role=role)['secret']
            cookie=self.h.dispatch(dict(action='login',name=name,secret=key))['cookie']
            return lambda a,**kw:self.h.dispatch(dict(action=a,sid=self.sid,**kw),False,cookie)
        reader=login('Read','reader')
        self.assertNotIn('tasks',reader('state')['guard'])
        with self.assertRaises(PermissionError):reader('claim',id=ticket)
        rev=login('Review','reviewer')
        for action in ['pause','qualify','answer','trail']:
            with self.assertRaises(PermissionError):rev(action)
        rev('claim',id=ticket)
        with self.assertRaises(ValueError):self.do('claim',id=ticket)
        with self.assertRaises(ValueError):login('Edit','editor')('resolve',id=ticket,note='invalid')
        with self.assertRaises(ValueError):rev('resolve',id=ticket,note='')
        rev('resolve',id=ticket,note='checked')
        restarted=team.Hub(self.h.manager,self.h.desk)
        g=restarted.dispatch(dict(action='state',sid=self.sid),True)['guard']
        self.assertEqual(g['status'],'locked')
        self.assertEqual(g['open'],0)
        self.assertEqual(g['tasks'][0]['note'],'checked')
        self.assertEqual([r['event'] for r in g['events']][:3],['結案','認領','轉人工'])

    def test_single_consent_race(self):
        from concurrent.futures import ThreadPoolExecutor
        cid=self.enable()
        token=self.do('preview',q='BOOKS')['token']
        def send(n):return self.do('answer',q='BOOKS',token=token)['outcome']
        with patch('gap_model.ask',return_value=dict(answer='test',citations=[cid])) as ask:
            with ThreadPoolExecutor(max_workers=4) as pool:
                results=list(pool.map(send,range(4)))
            self.assertCountEqual(results,['locked']*3+['draft'])
            self.assertEqual(ask.call_count,1)

    def test_new_snapshot_locks(self):
        self.enable()
        p=self.do('preview',q='BOOKS')
        self.do('sync')
        self.wait()
        self.assertEqual(self.do('answer',token=p['token'],q='BOOKS')['outcome'],'locked')
        self.assertEqual(self.do('state')['guard']['status'],'locked')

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


"""Service and transport tests for the Team workspace. No external services."""
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import app
import expert
import hub_index
import jobs
import lineage
import team


class Graph(unittest.TestCase):
    def setUp(self):
        self.cards,self.edges,_=team.frozen(json.loads((jobs.HOME/'sample/layer1.json').read_bytes()))
        self.ids={c['name']:c['id'] for c in self.cards}
        self.byid={c['id']:c for c in self.cards}

    def test_up_down_and_flow(self):
        uid=self.ids['BOOK_INVENTORY']
        path=lineage.trace(self.byid,self.edges,uid)
        self.assertIn('TReserveForm.btnReserveClick',[c['name'] for c in path['nodes']])
        self.assertTrue(any(e['candidate'] for e in path['edges']))
        self.assertEqual(len(lineage.trace(self.byid,self.edges,uid,'down')['nodes']),1)
        self.assertTrue(lineage.trace(self.byid,self.edges,uid,'up',1)['truncated'])
        path=lineage.trace(self.byid,self.edges,uid,'flow')
        self.assertIn('RESERVATION',[c['name'] for c in path['nodes']])
        self.assertEqual(len({c['id'] for c in path['nodes']}),len(path['nodes']))
        with self.assertRaises(ValueError):lineage.trace(self.byid,self.edges,uid,'flow',9)

    def test_write_read_names(self):
        data={str(i):dict(self.cards[0],id=str(i),kind=kind,name=name)
              for i,(kind,name) in enumerate([('CODE','Writer'),('DATA','A.T'),('DATA','a.t'),
                                               ('CODE','Reader'),('DATA','B.T'),('CODE','Other')])}
        links=[('0','UPDATES','1'),('3','READS','2'),('5','READS','4')]
        path=lineage.trace(data,links,'0','flow')
        self.assertEqual([n['name'] for n in path['nodes']],['Writer','A.T','a.t','Reader'])
        self.assertTrue(path['edges'][1]['candidate'])

    def test_declarations_and_multiline_sql(self):
        with tempfile.TemporaryDirectory() as d:
            parsed=[hub_index.parse(p.name,p.read_text(),{},Path(d)) for p in (jobs.HOME/'example').glob('*')]
            cards=[c for result in parsed for c in result['cards']]
            missing=[m for result in parsed for m in result['gaps']]
            links=hub_index.link(cards,missing)
            self.assertEqual(missing,[])
            self.assertTrue(any(k=='BINDS · CANDIDATE' for _,k,_ in links))
            self.assertTrue(any(k=='DB_CALL · CANDIDATE' for _,k,_ in links))
            self.assertTrue(any(c.get('db_sites')=={'pkg_book.reserve':[24]} for c in cards))
            source=(jobs.HOME/'example/Reserve.pas').read_text().replace("'PKG_BOOK.RESERVE'",'ProcName')
            dynamic=hub_index.parse('Test.pas',source,{},Path(d))
            self.assertTrue(any('動態' in g['reason'] for g in dynamic['gaps']))
            broken=hub_index.parse('Form.dfm','TPF0',{},Path(d))
            self.assertFalse(broken['cards'])
            self.assertIn('二進位',broken['gaps'][0]['reason'])

    def test_missing_overload_is_not_a_link(self):
        code=dict(self.cards[0],calls=[],owner='',kind='CODE')
        cards=[dict(code,id='1',db_names=['pkg.x']),dict(code,id='2',db_names=['pkg.x']),
               dict(code,id='3',db_calls=['pkg.x'])]
        missing=[]
        self.assertFalse(hub_index.link(cards,missing))
        self.assertEqual(len(missing),1)

    @unittest.skipUnless(hub_index.ROSLYN.is_file(),'Packaged Roslyn required')
    def test_two_languages_real_parsers(self):
        with tempfile.TemporaryDirectory() as d:
            files=[jobs.HOME/'LibraryClient.cs',jobs.HOME/'example/Reserve.pas',jobs.HOME/'example/PKG_BOOK.pkb']
            cards=[c for p in files for c in hub_index.parse(p.name,p.read_text(),{},Path(d))['cards']]
            index={c['id']:c for c in cards}
            start=next(c['id'] for c in cards if c.get('effect')=='UPDATES')
            path=lineage.trace(index,hub_index.link(cards),start)
            self.assertTrue({'LibraryClient.Submit','PKG_BOOK.RESERVE','TReserveForm.btnReserveClick'}<={n['name'] for n in path['nodes']})
            self.assertEqual({n['language'] for n in path['nodes']},{'Delphi','PL/SQL','C#'})


class Studio(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.repo=self.root/'local'
        self.repo.mkdir()
        jobs.git(self.repo,'init','-q','-b','main')
        for f in (jobs.HOME/'example').glob('*'):
            (self.repo/f.name).write_bytes(f.read_bytes())
        self.commit()
        self.server=app.start_server(self.root/'runs',private=True)
        self.addCleanup(self.server.server_close)
        self.hub=self.server.hub
        self.sid=0
        self.sid=self.go('register',name='Library',repo=str(self.repo),site='Fab-A',branch='main')['sid']
        self.wait()
        self.addCleanup(self.wait)
        self.state=self.go('state')
        self.snap=self.state['snap']
        self.card=next(c for c in self.state['cards'] if c['name']=='PKG_BOOK.RESERVE')

    def commit(self):
        jobs.git(self.repo,'add','.')
        jobs.git(self.repo,'-c','user.name=Test','-c','user.email=test@example.org','-c','commit.gpgSign=false','commit','-qm','fixture')

    def go(self,action,**params):
        return self.hub.dispatch(dict(dict(action=action,sid=self.sid),**params),True)

    def wait(self):
        for _ in range(400):
            if not self.hub.running:return
            time.sleep(.04)
        self.fail('worker timeout')

    def review(self,c=None,status='pass',**kwargs):
        c=c or self.card
        return self.go('review',snap=self.snap,uid=c['id'],fp=c['fp'],status=status,**kwargs)

    def test_feedback_and_changed_content(self):
        self.review(status='fail',category='missing',note='Review quantity')
        self.assertEqual(self.go('state',kind='fail')['total'],1)
        self.review(note='Checked')
        state=self.go('state')
        self.assertEqual(state['quality']['by_kind']['CODE']['pass'],1)
        self.assertFalse(state['quality']['flagged'])
        p=self.repo/'PKG_BOOK.pkb'
        p.write_text(p.read_text().replace('book_id = 1','book_id = 2'))
        self.commit()
        self.go('sync')
        self.wait()
        updated=self.go('state')
        self.assertEqual(updated['quality']['by_kind']['CODE']['changed'],1)
        self.assertEqual(self.go('state',kind='pass')['total'],0)
        with self.assertRaises(ValueError):self.review()
        history=self.go('feedback',snap=updated['snap'],uid=self.card['id'])['items']
        self.assertEqual([i['status'] for i in history],['pass','fail'])
        self.assertFalse(any(x['same'] for x in history))
        trace=self.go('trace',snap=updated['snap'],uid=self.card['id'])
        self.assertEqual(trace['nodes'][0]['change'],'~')
        self.assertEqual(trace['comparison']['snap'],self.snap)
        with self.assertRaises(ValueError):self.go('trace',sid=self.sid+1,snap=self.snap,uid=self.card['id'])

    def test_sensitive_feedback_rejected(self):
        with self.assertRaises(ValueError):self.review(note='password=hidden')
        with self.assertRaises(ValueError):self.review(status='fail',category='verified')
        self.assertFalse(self.go('feedback',snap=self.snap,uid=self.card['id'])['items'])

    def test_historical_schema_upgrade(self):
        with self.hub.db() as db:
            for table in ['expert_log','expert_keys','feedback']:db.execute('drop table '+table)
        newer=team.Hub(self.hub.manager,self.hub.desk)
        state=newer.dispatch(dict(action='state',sid=self.sid),True)
        self.assertEqual(state['snap'],self.snap)
        self.assertEqual(state['total'],self.state['total'])
        self.assertFalse(state['agents']['keys'])

    def test_bulk_500(self):
        data='name,site,repo,branch\n'+''.join('S%03d,Fab-%d,https://git.example.org/owner/R%d.git,main\n'%(i,i%5,i) for i in range(500))
        data+=data.splitlines()[1]+'\n'
        with patch.object(self.hub,'wake') as wake:
            preview=self.go('bulk_preview',csv=data)
            self.assertEqual((preview['added'],preview['skipped']),(500,1))
            self.assertEqual(self.go('fleet')['total'],1)
            with self.assertRaises(ValueError):self.go('bulk_register',csv=data,digest='old')
            self.go('bulk_register',csv=data,digest=preview['digest'])
            wake.assert_called_once()
            self.assertEqual(self.go('bulk_preview',csv=data)['added'],0)
            with self.hub.db() as db:
                self.assertEqual(db.execute("select count(*) from queue where status='queued'").fetchone()[0],500)
            page=self.go('fleet',site='Fab-3',status='queued',offset=75)
            self.assertEqual((page['total'],len(page['items'])),(100,25))
            self.assertEqual(self.go('fleet',filter='S043')['total'],1)
            self.assertEqual(self.go('schedule',ids=[i['id'] for i in page['items']])['queued'],0)
            self.assertEqual(self.go('fleet')['total'],501)
            self.assertNotIn('repo',page['items'][0])
            print('500 system catalog / batch / queue / pagination PASS',flush=True)

    def test_csv_conflict_and_atomicity(self):
        for row in ['Library,Fab-A,https://internal.example/store.git,main','Books,A,https://user:secret@test.local/a,main',
                    'New,A,https://host.example/b.git,--help']:
            data='name,site,repo,branch\nValid,B,https://test.example/t.git,main\n'+row
            with self.assertRaises(ValueError):self.go('bulk_preview',csv=data)
            self.assertEqual(self.go('fleet')['total'],1)

    def test_reader_permissions(self):
        key=self.go('user',name='reader',role='reader')['secret']
        session=self.hub.dispatch(dict(action='login',name='reader',secret=key))['cookie']
        for action in ['agent_create','agent_revoke','bulk_register','bulk_preview','schedule','review']:
            with self.assertRaises(PermissionError):
                self.hub.dispatch(dict(action=action,sid=self.sid),False,session)
        self.assertNotIn('agents',self.hub.dispatch(dict(action='state',sid=self.sid),False,session))

    def test_agent_scopes_and_expiry(self):
        token=self.go('agent_create',label='Demo')['secret']
        def invoke(**o):return expert.request(self.hub,token,o)
        self.assertFalse(invoke(op='search',query='PKG_BOOK')['cards'])
        self.review()
        result=invoke(op='search',query='PKG_BOOK.RESERVE')
        self.assertEqual(result['cards'][0]['id'],self.card['id'])
        self.assertNotIn('excerpt',result['cards'][0])
        self.assertEqual(result['revision'],self.state['rev'])
        self.assertFalse(invoke(op='trace',id=self.card['id'])['edges'])
        for op in [dict(op='sync'),dict(op='search',query='PKG_BOOK',sid=self.sid),
                   dict(op='search',query='請重啟服務'),dict(op='search',query='X',limit=99)]:
            with self.assertRaises(ValueError):invoke(**op)
        with self.assertRaises(LookupError):invoke(op='card',id=self.card['id'],snap=self.snap+1)
        self.review(status='fail')
        with self.assertRaises(KeyError):invoke(op='card',id=self.card['id'])
        self.assertNotIn(token.encode(),self.hub.path.read_bytes())
        with self.hub.db() as db:db.execute('update expert_keys set expires=0')
        with self.assertRaises(PermissionError):invoke(op='search',query='x')

    def test_expert_http_and_mcp(self):
        server=self.server
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        self.review()
        auth=self.go('agent_create',label='Onsite',snippets=True,days=2)
        def call(**params):
            con=http.client.HTTPConnection(server.authority,timeout=5)
            con.request('POST',expert.ROUTE,json.dumps(params),headers={'Content-Type':'application/json',
                          'Authorization':'Bearer '+auth['secret']})
            r=con.getresponse()
            v=r.status,json.loads(r.read())
            con.close()
            return v
        self.assertEqual(call(op='card',id=self.card['id'])[1]['cards'][0]['excerpt'],self.card['text'][:500])
        self.assertEqual(call(op='delete')[0],400)
        self.assertEqual(call(op='search',query='abc',snap=self.snap+1)[0],409)
        messages=[dict(id=1,method='initialize',params=dict(protocolVersion='2025-11-25')),
                  dict(method='notifications/initialized'),dict(id=2,method='tools/list'),
                  dict(id=3,method='tools/call',params=dict(name='codecards_search',arguments={'query':'RESERVE'})),
                  dict(id=4,method='tools/call',params=dict(name='codecards_trace',arguments=dict(id=self.card['id'],snap=self.snap)))]
        output=subprocess.run([sys.executable,'-EsB',str(jobs.HOME/'studio_cli.py'),'mcp'],
            env=dict(os.environ,CODECARDS_EXPERT_KEY=auth['secret'],CODECARDS_PORT=str(server.server_port)),
            input=''.join(json.dumps(dict(row,jsonrpc='2.0'))+'\n' for row in messages),text=True,
            capture_output=True,check=True,timeout=20)
        self.assertNotIn(auth['secret'],output.stdout+output.stderr)
        init,tools,search,trace=map(json.loads,output.stdout.splitlines())
        self.assertEqual(len(tools['result']['tools']),3)
        self.assertEqual(json.loads(search['result']['content'][0]['text'])['cards'][0]['id'],self.card['id'])
        self.assertEqual(json.loads(trace['result']['content'][0]['text'])['nodes'][0]['id'],self.card['id'])
        self.go('agent_revoke',id=auth['id'])
        self.assertEqual(call(op='card',id=self.card['id'])[0],401)
        self.assertEqual(len(self.go('state')['agents']['log']),3)

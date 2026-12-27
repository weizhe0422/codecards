import tempfile, unittest, shutil, json, time, threading, http.client, re, io, zipfile
from pathlib import Path
from jobs import Manager, git, InputError, HOME, source_info
from app import start_server
from bridge import scan, validate

class Patterns(unittest.TestCase):
    def setUp(self):
        self.rules=json.loads((HOME/'patterns.example.json').read_text())
    def scan(self,src):
        return scan({'f.pas':('procedure TF.Test;\nbegin\n'+src+'\nend;').splitlines()},dict(wrappers=[],patterns=self.rules))
    def test_operations(self):
        edges,gaps,candidates=self.scan("""a := 'SELECT x ' + 'FROM FOO WHERE x = :x';
        Bridge.Query('v',a);
        Bridge.ExecSQL('insert into TEST.FOO(x) values(:x)');
        Bridge.ExecSQL('delete from FOO where x = :x');
        Bridge.ExecSQL('update FOO set x = :x');""")
        self.assertEqual([e['kind'] for e in edges],['READS','INSERTS','DELETES','UPDATES'])
        self.assertEqual(edges[1]['dst'],'TEST.FOO')
        self.assertFalse(gaps or candidates)
    def test_unknown(self):
        e,g,c=self.scan("Other.Send('x','select col from foo'); Other.Send('y','select col from foo');")
        self.assertFalse(e or g)
        self.assertEqual((c[0]['hits'],c[0]['sql_arg']),(2,2))
    def test_dynamic_and_mode(self):
        e,g,c=self.scan("""Bridge.Query('v','select x from '+TableName);
        Bridge.Query('v','delete from T');
        Bridge.ExecSQL('select x from T');
        Bridge.Query('select x from T');""")
        self.assertFalse(e or c)
        self.assertEqual(len(g),4)
    def test_ambiguous(self):
        with self.assertRaises(ValueError):validate(self.rules,['bridge.query'])
        with self.assertRaises(ValueError):validate(self.rules*2,[])
    def test_literal_and_comments(self):
        e,g,c=self.scan("""// Bridge.Query('v','select * from FAKE');
        Bridge.Query('v', 'select * from a join b on a.id=b.id where a.name=''FROM TEST''');""")
        self.assertEqual([x['dst'] for x in e],['A','B'])

class Flow(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root=Path(td.name)
        self.repo=root/'test path'
        shutil.copytree(HOME/'example',self.repo)
        git(self.repo,'init','-q')
        git(self.repo,'symbolic-ref','HEAD','refs/heads/main')
        self.commit()
        git(self.repo,'checkout','-qb','feature/phase-1')
        shutil.copy(HOME/'BridgeDemo.pas',self.repo/'BridgeDemo.pas')
        self.commit()
        self.sha=git(self.repo,'rev-parse','HEAD')
        git(self.repo,'checkout','-q','main')
        (self.repo/'untracked.pas').write_text('untracked')
        self.root=root/'runs'
        self.m=Manager(self.root)
        self.opts=dict(repo=str(self.repo),branch='feature/phase-1',patterns=json.loads((HOME/'patterns.example.json').read_text()))
    def commit(self):
        git(self.repo,'add','.')
        git(self.repo,'-c','user.name=Demo','-c','user.email=test@localhost','-c','commit.gpgSign=false','commit','-qm','demo')
    def wait(self,m,j):
        for i in range(400):
            if m.active is None:return m.items[j]
            time.sleep(.04)
        self.fail('job timed out')
    def test_branch_keep_then_clean(self):
        j=self.m.start(dict(self.opts,auto=False))
        s=self.wait(self.m,j)
        self.assertEqual(s['state'],'done',s)
        self.assertEqual(s['commit'],self.sha)
        p=self.m.folder(j)
        self.assertTrue((p/'work/clone/.git').is_dir())
        self.assertFalse((p/'work/stage').exists())
        m=Manager(self.root)
        self.assertEqual(m.items[j]['work'],'kept')
        m.clean(j)
        self.assertFalse((p/'work').exists())
        self.assertTrue((self.repo/'untracked.pas').is_file())
        self.assertEqual(git(self.repo,'symbolic-ref','--short','HEAD'),'main')
        with zipfile.ZipFile(p/'result.zip') as z:
            doc=json.loads(z.read('cards.json'))
            self.assertEqual(len(doc['sql_calls']),2)
            self.assertEqual(len(doc['gap']),1)
            self.assertEqual(len(doc['pattern_candidates']),1)
            self.assertEqual(doc['scope']['revision'],self.sha)
    def test_missing_branch(self):
        j=self.m.start(dict(self.opts,branch='not-found',auto=False))
        s=self.wait(self.m,j)
        self.assertEqual(s['state'],'failed')
        self.assertFalse((self.m.folder(j)/'work').exists())
    def test_bad_inputs(self):
        for repo in ['ext::invalid','https://user:pass@example.org/foo.git','-v','https://me@example.org/project']:
            with self.assertRaises(InputError):source_info(repo)
        with self.assertRaises(InputError):self.m.start(dict(self.opts,branch='--foo'))
        with self.assertRaises(InputError):self.m.clean('../test path')
    def test_cards_only(self):
        j=self.m.start(dict(self.opts,cards_only=True))
        s=self.wait(self.m,j)
        self.assertEqual(s['state'],'done',s)
        self.assertEqual(s['work'],'cleaned')
        with zipfile.ZipFile(self.m.folder(j)/'result.zip') as z:
            self.assertNotIn('impact.json',z.namelist())
            self.assertNotIn('SQL-Flow.html',z.namelist())
            self.assertEqual(len(json.loads(z.read('layer1.json'))['cards']),10)
            self.assertTrue(json.loads(z.read('summary.json'))['cards_only'])
    def test_marker(self):
        j=self.m.start(dict(self.opts,auto=False))
        self.wait(self.m,j)
        p=self.m.folder(j)/'work'
        (p/'.owner').write_text('wrong')
        with self.assertRaises(InputError):self.m.clean(j)
        self.assertTrue((p/'clone').is_dir())
    def test_http(self):
        server=start_server(self.root)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        def req(path,data=None,token=''):
            con=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=10)
            con.request('GET' if data is None else 'POST',path,json.dumps(data) if data is not None else None,headers={'Content-Type':'application/json','X-Local-Token':token})
            res=con.getresponse()
            out=res.status,res.read()
            con.close()
            return out
        html=req('/')[1].decode()
        token=re.search('name="local-token" content="([^"]+)"',html)[1]
        self.assertEqual(req('/ui.js')[0],200)
        self.assertEqual(req('/ui.css')[0],200)
        self.assertEqual(req('/api/start',self.opts)[0],403)
        status,body=req('/api/start',self.opts,token)
        self.assertEqual(status,202)
        j=json.loads(body)['id']
        s=self.wait(server.manager,j)
        self.assertEqual(s['work'],'cleaned')
        self.assertEqual(json.loads(req('/api/jobs')[1])['jobs'][0]['counts']['cards'],10)
        self.assertEqual(len(json.loads(req('/api/'+j+'/cards')[1])['edge']),8)
        z=zipfile.ZipFile(io.BytesIO(req('/api/'+j+'/download')[1]))
        self.assertIsNone(z.testzip())
        self.assertEqual(z.read("Cards.html"),req('/api/'+j+'/viewer')[1])
        self.assertEqual(z.read("layer1.json"),req('/api/'+j+'/layer1')[1])
        import card_contract
        self.assertTrue(card_contract.validate(json.loads(z.read("layer1.json"))))
        self.assertEqual(json.loads(z.read("layer1.schema.json")),card_contract.schema())
        self.assertEqual(req('/api/'+j+'/clean',{},token)[0],200)
        self.assertEqual(req('/api/../clean',{},token)[0],404)

class GroupTest(unittest.TestCase):
    def test_group_by_system(self):
        from jobs import common_patterns
        with tempfile.TemporaryDirectory() as d:
            m=Manager(d)
            for i,name in enumerate(['A','B','A','C']):
                key=('%032x'%i)
                folder=Path(d)/key
                folder.mkdir()
                m.items[key]=dict(id=key,state='done',system=name,demo=name=='C',branch='main',commit=key,started=str(i))
                with zipfile.ZipFile(folder/'result.zip','w') as z:
                    z.writestr('summary.json',json.dumps(dict(candidates=[dict(call='Send',operation='SELECT',sql_arg=2,hits=i+1)])))
            groups=common_patterns(m)
            self.assertEqual(groups['systems'],2)
            self.assertEqual(groups['candidates'][0]['hits'],5)

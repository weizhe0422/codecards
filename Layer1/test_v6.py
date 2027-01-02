"""Portable release checks. A fixture must produce exactly the listed physical dependencies."""
import json, sqlite3, tempfile, unittest, zipfile, zlib
from pathlib import Path
import build_cards, columns6, jobs, polyglot, team

HOME=Path(__file__).resolve().parent
ROWS=json.loads((HOME/'sql57.json').read_bytes())
ROSLYN=polyglot.ROSLYN.is_file()

def compile_fixture(folder,files,**options):
    p=folder/'src'
    p.mkdir(exist_ok=True)
    for path,s in files.items():
        (p/path).write_text(s,encoding='utf8')
    cfg=dict(system='Inventory',fab='F1',environment='UNSPECIFIED',revision='sample',parser='builtin',preprocess=False,defines=[],
             patterns=json.loads((HOME/'patterns.example.json').read_bytes()),
             languages=list(polyglot.LANG),wrappers=['Db.Call','Db.ExecProc'])
    cfg.update(options)
    config=folder/'config.json'
    config.write_text(json.dumps(cfg))
    out=folder/'out'
    build_cards.compile_cards(p,config,out,cards_only=True)
    return [json.loads((out/name).read_bytes()) for name in ('layer1.json','Knowledge.json','SQLCoverage.json')]

def effects(doc):
    names={c['id']:c['name'] for c in doc['cards'] if c['type']=='DATA'}
    return {(e['kind'],names[e['dst']]) for e in doc['edge'] if e['dst'] in names}

class Matrix(unittest.TestCase):
    def matrix(self,language,ext):
        legacy=json.loads((HOME/'sql19.json').read_bytes())
        self.assertEqual(len(ROWS),19)
        for r,old in zip(ROWS,legacy):
            with self.subTest(language=language,case=r['id']),tempfile.TemporaryDirectory() as temp:
                self.assertEqual((r['csharp'],r['reads'],r['writes']),(old['source'],old['reads'],old['writes']))
                doc,graph,report=compile_fixture(Path(temp),{'Demo.'+ext:r[language]})
                expected={('READS',v) for v in r['reads']}|{('UPDATES',v) for v in r['writes']}
                self.assertEqual(effects(doc),expected)
                self.assertTrue(any(n['kind']=='QUERY' and 'ZX_LOT_EVT' in n['sql'] for n in graph['nodes']))
                cards,edges,_=team.frozen(doc,True)
                matches=team.rank(cards,edges,[],'ZX_LOT_EVT',doc)
                self.assertTrue(any(c['kind']=='DATA' and 'ZX_LOT_EVT' in c['name'] and c['id'] in matches for c in cards))
    def test_delphi(self):self.matrix('delphi','pas')
    def test_plsql(self):self.matrix('plsql','sql')
    @unittest.skipUnless(ROSLYN,'Install Roslyn to include C#')
    def test_csharp(self):self.matrix('csharp','cs')

class Knowledge(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_catalog_and_columns(self):
        rows=[dict(name='PROD.LOT',type='TABLE',columns=['ID','QTY']),
              dict(name='PROD.ACTIVE',type='VIEW',sources=['PROD.LOT'],columns={'QTY':'PROD.LOT.QTY'}),
              dict(name='V_LOT',type='SYNONYM',target='PROD.ACTIVE'),
              dict(name='LOT@REMOTE',type='DBLINK',target='PROD.LOT'),
              dict(name='PROD.ARCHIVE',type='TABLE',columns=['N'])]
        raw=json.dumps(dict(fab='F1',owner='PROD',objects=rows))
        sql="""CREATE OR REPLACE PROCEDURE SYNC_LOTS AS
BEGIN
 INSERT INTO ARCHIVE (N) SELECT x.QTY FROM V_LOT x;
 UPDATE LOT SET QTY=QTY+1 WHERE ID=100;
 COMMIT;
EXCEPTION WHEN OTHERS THEN
 ROLLBACK;
 RAISE;
END;"""
        doc,g,_=compile_fixture(self.root,{'Test.sql':sql,'codecards.catalog.json':raw})
        self.assertEqual(effects(doc),{('INSERTS','ARCHIVE'),('READS','V_LOT'),('UPDATES','LOT')})
        names={n['id']:n['name'] for n in g['nodes']}
        triples={(names[e['src']],e['kind'],names[e['dst']]) for e in g['edges']}
        self.assertIn(('V_LOT.QTY','VALUE_TO','ARCHIVE.N'),triples)
        self.assertIn(('V_LOT.QTY','CATALOG_SOURCE','PROD.LOT.QTY'),triples)
        self.assertIn(('PROD.ACTIVE','RESOLVES_TO','PROD.LOT'),triples)
        self.assertIn(('LOT.QTY','VALUE_TO','LOT.QTY'),triples)
        self.assertEqual(g['summary']['types']['TRANSACTION'],2)
        self.assertFalse(columns6.Dictionary(raw,{'fab':'F2'}).items)
        d=columns6.Dictionary(raw,doc['scope'])
        self.assertEqual(d.resolve('LOT@REMOTE')[0],[['LOT@REMOTE','PROD.LOT']])
        d.items['V_LOT']['sources']=['V_LOT']
        self.assertFalse(d.resolve('V_LOT')[0])
        self.assertIn('cycle',d.resolve('V_LOT')[1][0])
        with sqlite3.connect(self.root/'out/cards.sqlite') as db:
            self.assertFalse(db.execute('pragma foreign_key_check').fetchall())
            self.assertEqual(db.execute('select count(*) from knowledge_edge').fetchone()[0],len(g['edges']))

    def test_unknown_dynamic_and_settings(self):
        files={'Demo.sql':"""create or replace procedure lookup_tab(p varchar2) as
begin
 execute immediate 'SELECT * FROM ' || p;
 dbms_sql.parse(c, 'SELECT * FROM ERP.LOT', dbms_sql.native);
end;""", 'client.ini':'[Main]\nMode=NEVER_EXPORT\n','App.config':'<appSettings><add key="Mode" value="NEVER_EXPORT"/></appSettings>',
               'view.xml':'<root><setting name="Size" value="NEVER_EXPORT"/></root>'}
        doc,g,_=compile_fixture(self.root,files)
        self.assertEqual(effects(doc),{('READS','ERP.LOT')})
        self.assertEqual(g['summary']['types']['CONFIG'],3)
        self.assertTrue(any(n['kind']=='QUERY' and n['status']=='unresolved' for n in g['nodes']))
        for path in (self.root/'out').rglob('*'):
            if path.is_file():self.assertNotIn(b'NEVER_EXPORT',path.read_bytes(),path.name)

    @unittest.skipUnless(ROSLYN,'Install Roslyn')
    def test_branches_and_audit(self):
        code="""class Inventory {
 [HttpPost("save")]
 public void Save(bool isFab) {
 var mode = ConfigurationManager.AppSettings["Mode"];
 var t = db.BeginTransaction();
 try {
 string s;
 if (isFab) { s="SELECT count(*) FROM PROD.FAB_A"; }
 else { s="SELECT count(*) FROM PROD.FAB_B"; }
 cmd.CommandText = s;
 cmd.CommandText = isFab ? "select * from FAB_C" : "select * from FAB_D";
 other.LoadRecords("SELECT * FROM PROD.LOT_" + "EVT");
 cmd.CommandText = "INSERT INTO ARCHIVE(QTY) SELECT x.QTY FROM V_LOT x";
 if (mode==null) throw new Exception("NULL_MODE");
 t.Commit();
 } catch (Exception ex) { t.Rollback(); throw; }
 }
}"""
        doc,g,r=compile_fixture(self.root,{'Main.cs':code,'App.config':'<root><add key="Mode" value="sensitive"/></root>'})
        self.assertEqual(effects(doc),{('READS',x) for x in ['PROD.FAB_A','PROD.FAB_B','FAB_C','FAB_D','V_LOT']}|{('INSERTS','ARCHIVE')})
        self.assertEqual(len(r['sites']),6)
        self.assertLess(r['summary']['percent'],100)
        self.assertEqual(g['summary']['unregistered'],1)
        self.assertGreater(g['summary']['unmatched'],0)
        for site in r['sites']:
            if 'FAB_' in site['sql']:
                self.assertEqual(site['conditions'],['isFab' if site['sql'].endswith(('A','C')) else '!(isFab)'])
        self.assertTrue({'SYSTEM','FEATURE','PROCESS','RULE','COLUMN','CONFIG','INTERFACE','TRANSACTION','EXCEPTION'}<=g['summary']['types'].keys())
        self.assertTrue({'CANDIDATE_SQL','USES_SETTING','ON_TRUE','POSSIBLE_HANDLER','SELECTS_PATH','VALUE_TO'}<={e['kind'] for e in g['edges']})
        self.assertIn('window.ccKnowledge',(self.root/'out/Cards.html').read_text())

    @unittest.skipUnless(ROSLYN,'Install Roslyn')
    def test_inherited_overloads_same_line_switch(self):
        files={'Base.cs':'''class Base {
 protected string Read(int i) => "SELECT * FROM NUMERIC_T";
 protected string Read(string i) => "SELECT * FROM TEXT_T";
}''','Service.cs':'''class Service:Base{
 void A(){ cmd.CommandText=Read(1); } void B(){ cmd.CommandText=Read("1"); }
 void D(int n) { string sql; switch(n){case 1: sql="SELECT * FROM ONE_T";break; case 2: sql="SELECT * FROM TWO_T";break; default:sql="SELECT * FROM THREE_T";break;} cmd.CommandText=sql; }
}'''}
        doc,g,s=compile_fixture(self.root,files)
        self.assertEqual({(r['method'],r['refs'][0]['name']) for r in s['sites']},
            {('Service.A','NUMERIC_T'),('Service.B','TEXT_T')}|{('Service.D',k+'_T') for k in ['ONE','TWO','THREE']})
        self.assertEqual(len({e['dst'] for e in doc['edge'] if e['kind']=='CALLS' and e['resolution']=='STATIC'}),2)

    @unittest.skipUnless(ROSLYN,'Install Roslyn')
    def test_git_studio_and_batch(self):
        import time,app
        root=self.root
        repo=root/'repo';repo.mkdir()
        for p,t in [('Demo.cs',ROWS[5]['csharp']),('DB.sql',ROWS[18]['plsql']),('Test.ini','[Db]\nkey=PRIVATE_VALUE')]:
            (repo/p).write_text(t)
        jobs.git(repo,'init','-q','-b','main')
        jobs.git(repo,'add','.')
        jobs.git(repo,'-c','user.name=Test','-c','user.email=test@example.org','commit','-qm','synthetic')
        with app.start_server(root/'runs',private=True) as srv:
            hub=srv.hub
            def act(a,**kwargs):return hub.dispatch(dict(action=a,**kwargs),True)
            spec=dict(repo=str(repo),branch='main')
            sid=act('register',name='Demo',site='F1',**spec)['sid']
            mgr=hub.manager
            job=mgr.start(dict(**spec,system='Demo',fab='F1',environment='未核對',
                               languages=['cs','pas','sql'],parsers=['builtin'],cards_only=True,auto=True))
            for _ in range(1200):
                if not hub.running and not mgr.active:break
                time.sleep(.05)
            self.assertEqual(mgr.items[job]['state'],'done',mgr.items[job].get('note'))
            sid2=act('import',job=job)['sid']
            snapshots=[act('state',sid=i) for i in [sid,sid2]]
            def norm(s):return sorted((c['kind'],c['name'],c['line']) for c in s['cards'])
            self.assertEqual(norm(snapshots[0]),norm(snapshots[1]))
            self.assertTrue(any(c['name']=='PROD.ZX_LOT_EVT' for c in snapshots[0]['cards']))
            reports=[act('knowledge',sid=x['sid'],snap=x['snap']) for x in snapshots]
            self.assertEqual(reports[0]['nodes'],reports[1]['nodes'])
            self.assertEqual(reports[0]['edges'],reports[1]['edges'])
            with self.assertRaises(ValueError):act('knowledge',sid=sid,snap=snapshots[1]['snap'])
            with self.assertRaises(PermissionError):hub.dispatch(dict(action='knowledge',sid=sid,snap=snapshots[0]['snap']))
            with zipfile.ZipFile(mgr.folder(job)/'result.zip') as z:
                self.assertEqual(json.loads(z.read('Knowledge.json')),reports[1])
                self.assertNotIn(b'PRIVATE_VALUE',z.read('SourceIndex.json'))

    def test_every_gap_counts(self):
        """A version lists 250 gaps. Its number and the overview count all of them, and each one once."""
        import time,app
        repo=self.root/'repo';repo.mkdir()
        # One gap for each method, known only when the whole system is read.
        (repo/'U.pas').write_text('unit U;\ninterface\ntype T = class\n  Q: TQuery;\n'+''.join(f'  procedure A{i}(const S: string);\n' for i in range(300))
            +'end;\nimplementation\n'+''.join(f'procedure T.A{i}(const S: string);\nbegin\n  Q.SQL.Text := S;\n  Q.Open;\nend;\n' for i in range(300))+'end.\n')
        # Two gaps of the file alone. The whole system shows one of them again.
        (repo/'P.sql').write_text('create or replace procedure P(S varchar2) is\nbegin\n  execute immediate S;\nend;\n')
        jobs.git(repo,'init','-q','-b','main')
        jobs.git(repo,'add','.')
        jobs.git(repo,'-c','user.name=Test','-c','user.email=test@example.org','commit','-qm','synthetic')
        with app.start_server(self.root/'runs',private=True) as srv:
            def act(a,**kwargs):return srv.hub.dispatch(dict(action=a,**kwargs),True)
            sid=act('register',name='Demo',site='F1',repo=str(repo),branch='main')['sid']
            for _ in range(1200):
                if not srv.hub.running:break
                time.sleep(.05)
            state=act('state',sid=sid)
            self.assertEqual((state['queue'][0]['status'],state['gaps'],len(state['missing'])),('done',302,250))
            self.assertEqual(state['history'][0]['gaps'],302)
            self.assertEqual(act('fleet')['items'][0]['gaps'],302)
            # A result of the Studio that the workspace takes over.
            with srv.hub.db() as db:doc=json.loads(zlib.decompress(db.execute('select compressed from originals').fetchone()[0]))
            stats=team.frozen(doc)[2]
            self.assertEqual((stats['gaps'],len(stats['missing'])),(301,250))

    @unittest.skipUnless(ROSLYN,'Install Roslyn')
    def test_returned_conditional_fragments(self):
        files={'Builder.cs':'''class Builder {
 public static string Name(bool live) {
   if (live) return "LOT_NEW";
   return "LOT_OLD";
 }
 public static string QueryText(bool live) => "SELECT * FROM PROD." + Name(live);
}''','Consumer.cs':'''class Consumer {
 void Find(bool useNew) { cmd.CommandText=Builder.QueryText(useNew); }
}'''}
        doc,g,s=compile_fixture(self.root,files)
        self.assertEqual(effects(doc),{('READS','PROD.LOT_NEW'),('READS','PROD.LOT_OLD')})
        q={v['sql']:v for v in s['sites']}
        self.assertEqual(len(q),2)
        for sql,row in q.items():
            self.assertEqual(row['status'],'candidate')
            self.assertTrue(any('live' in cond for cond in row['conditions']))
            self.assertTrue(any(v['method']=='Builder.QueryText' for v in row['trace']))

    def test_dataset_component_execution(self):
        program="""unit Form1;
interface
implementation
procedure TForm.Load;
begin
  Q.SQL.Clear;
  Q.SQL.Add('WITH a AS (SELECT * FROM BASE_TAB)');
  Q.SQL.Add('SELECT a.id FROM a JOIN MAP_TAB m ON a.id=m.id');
  Q.Open;
  Q.SQL.Text := 'UPDATE SAVE_TAB SET X=1';
  Q.ExecSQL;
  Q.SQL.Text := 'SELECT * FROM NOT_EXECUTED';
  Other.Open;
end;
end."""
        doc,g,_=compile_fixture(self.root,{'Form1.pas':program},patterns=[])
        self.assertEqual(effects(doc),{('READS','BASE_TAB'),('READS','MAP_TAB'),('UPDATES','SAVE_TAB')})
        self.assertEqual(g['summary']['statements'],2)
        self.assertGreater(g['summary']['unmatched'],0)

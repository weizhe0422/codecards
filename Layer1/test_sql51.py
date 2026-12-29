"""Permanent SQL-19 gate for both single scans and the Team Git index."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
import zipfile
from unittest.mock import patch

import app
import build_cards
import csharp_sql
import hub_index
import jobs
import oracle_sql
import polyglot
import source_lookup
import team

HOME=Path(__file__).resolve().parent
ROWS=json.loads((HOME/'sql19.json').read_text())
QUERY='ZX_LOT_EVT'


class Oracle(unittest.TestCase):
    def test_scope_dblink_alias_and_literals(self):
        text="""WITH outer_q(id) AS (SELECT id FROM "PROD"."PART"@LINK.REGION p),
         inner_q AS (SELECT x.id FROM outer_q x JOIN SYS.B b ON b.id=x.id)
         SELECT 'from FALSE_REF' FROM (SELECT id FROM inner_q) i
         WHERE EXISTS (SELECT 1 FROM LOGS l WHERE i.id=l.id) /* FROM NOPE */"""
        tree,refs,notes=oracle_sql.analyze(text)
        self.assertEqual(notes,[])
        self.assertEqual([(r['name'],r['alias']) for r in refs],[('PROD.PART@LINK.REGION','P'),('SYS.B','B'),('LOGS','L')])
        self.assertEqual([n.name for n in tree.walk() if n.kind=='CTE_REF'],['OUTER_Q','INNER_Q'])
        self.assertEqual(oracle_sql.analyze('SELECT * FROM "Case Sensitive"')[1][0]['name'],'"Case Sensitive"')

    def test_writes(self):
        sql="""INSERT INTO AUDIT_LOG(id) SELECT id FROM INPUT_TABLE;
        MERGE INTO DEST d USING (SELECT * FROM SRC) s ON (s.id=d.id)
        WHEN MATCHED THEN UPDATE SET d.name=s.name
        WHEN NOT MATCHED THEN INSERT (id) VALUES (s.id);
        DELETE FROM HISTORY WHERE ID IN (SELECT id FROM BACKUP)"""
        _,refs,notes=oracle_sql.analyze(sql)
        self.assertEqual(notes,[])
        self.assertEqual({(r['kind'],r['name']) for r in refs},
            {('INSERTS','AUDIT_LOG'),('READS','INPUT_TABLE'),('READS','SRC'),('UPDATES','DEST'),
             ('INSERTS','DEST'),('DELETES','HISTORY'),('READS','BACKUP')})

    def test_search_pagination_and_isolation(self):
        with sqlite3.connect(':memory:') as db:
            db.executescript(source_lookup.SCHEMA)
            text='-- FOO_ABC\n'*56+'字元 "Q"%_\n'+('x'*48000)+'ZX_LOT_EVT'
            source_lookup.index(db,1,{'a.cs':text},[])
            source_lookup.index(db,2,{'b.cs':'separate'},[])
            self.assertEqual(source_lookup.search(db,1,QUERY)['items'][0]['line'],58)
            self.assertEqual(source_lookup.search(db,1,'foo_abc',30)['items'][0]['line'],31)
            self.assertTrue(source_lookup.search(db,1,'FOO_ABC')['more'])
            self.assertTrue(source_lookup.search(db,1,'字元')['items'])
            self.assertTrue(source_lookup.search(db,1,'"Q"%_')['items'])
            self.assertFalse(source_lookup.search(db,2,QUERY)['items'])
            db.execute('update source_blob set fast=0')
            self.assertTrue(source_lookup.search(db,1,QUERY)['items'])

    def test_failure_is_not_a_table(self):
        site=csharp_sql.sql_site('SELECT * FROM CUSTOM_'+oracle_sql.UNKNOWN,{},[],False)
        self.assertEqual(site['refs'],[])
        self.assertTrue(site['reasons'])
        self.assertEqual(csharp_sql.sql_site('select * from (',{},[],False)['status'],'unresolved')
        self.assertIsNone(csharp_sql.status([])['percent'])


@unittest.skipUnless(polyglot.ROSLYN.is_file(),'requires the installed 6.0 Roslyn helper')
class SQL51(unittest.TestCase):
    def test_original_19_exact_card_sets(self):
        self.assertEqual([r['id'] for r in ROWS],list(range(1,20)))
        for case in ROWS:
            with self.subTest(case=case['title']),tempfile.TemporaryDirectory() as tmp:
                folder=Path(tmp)
                p=folder/'src'
                p.mkdir()
                (p/'Demo.cs').write_text(case['source'])
                cfg=json.loads((HOME/'pilot.json').read_bytes())
                cfg.update(languages=['cs'],parser='builtin')
                config=folder/'config.json'
                config.write_text(json.dumps(cfg))
                unit=polyglot.analyze(case['source'])
                self.assertEqual(unit['diagnostics'],0)
                # Reuse only the immutable Roslyn syntax output between the two consumers.
                with patch.object(polyglot,'analyze',return_value=unit):
                    build_cards.compile_cards(p,config,folder/'out',cards_only=True)
                    git=hub_index.parse('Demo.cs',case['source'],{},folder)
                doc=json.loads((folder/'out/layer1.json').read_bytes())
                byid={c['id']:c for c in doc['cards']}
                seen={(x['kind'],byid[x['dst']]['name']) for x in doc['edge'] if byid[x['dst']]['type']=='DATA'}
                expect={('READS',name) for name in case['reads']}|{('UPDATES',name) for name in case['writes']}
                self.assertEqual(seen,expect)
                self.assertEqual({(c['effect'].split()[0],c['name']) for c in git['cards'] if c['kind']=='DATA'},expect)
                parsed=json.loads((folder/'out/SQLCoverage.json').read_bytes())
                self.assertEqual(parsed['summary']['total'],1)
                self.assertEqual(parsed['sites'][0]['status'],'candidate' if case['id']==4 else 'parsed')
                self.assertTrue(parsed['sites'][0]['ast']['children'])
                cards,edges,_=team.frozen(doc)
                for cs,es,frozen in [(cards,edges,doc),(git['cards'],hub_index.link(git['cards']),None)]:
                    hits=team.rank(cs,es,[],QUERY,frozen)
                    self.assertTrue(any(c['id'] in hits and c['kind']=='DATA' and QUERY in c['name'] for c in cs))
                self.assertIn('id="sourceIndex"',(folder/'out/Cards.html').read_text())
        print('SQL-19 exact table reads/writes and lookup in both indexes PASS')

    def test_cross_file_helpers_and_unresolved(self):
        snippets={
            'Service.cs':"""class Service {
                void Find(){ Gateway.Load(Compose("SYS_X")); }
                string Compose(string owner){return "SELECT * FROM "+owner+".T_JOB";} }""",
            'Gateway.cs':"""class Gateway {
                public static void Load(string sql){ var cmd=new OracleCommand(sql,connection); }
                void Other(string t){cmd.CommandText = "SELECT * FROM "+t;}
                string Build()=>Build();
                void Unknown(){cmd.CommandText = Build();}
                void Direct(){Repo.ReadData("SELECT * FROM DIRECT");}
                void Stmt(){var sql="SELECT * ";sql+="FROM PROD.ORDERS";conn.QueryAsync<Row>(sql);}
            }"""}
        p=csharp_sql.Project({k:polyglot.analyze(v) for k,v in snippets.items()},['Repo.ReadData'])
        sites=p.results['Gateway.cs']
        self.assertEqual({v['name'] for r in sites for v in r['refs']},{'SYS_X.T_JOB','DIRECT','PROD.ORDERS'})
        self.assertTrue(any(len(r['trace'])>1 and r['refs'] for r in sites))
        self.assertTrue(any(r['status']=='unresolved' and r['reasons'] for r in sites))

    def test_real_git_and_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            p=root/'src';p.mkdir()
            jobs.git(p,'init','-q','-b','main')
            (p/'Support.pas').write_text('unit Support;\ninterface\nimplementation\n// PASCAL_LITERAL\nend.\n')
            def commit():
                jobs.git(p,'add','.')
                jobs.git(p,'-c','user.name=Tests','-c','user.email=test@example.org','commit','-qm','fixture')
            comment='// ONLY_IN_TEXT </script><b>literal</b>'
            (p/'Demo.cs').write_text(comment+'\nclass Demo { public void Load(){cmd.CommandText=Queries.Build();} }')
            def helper(name):
                (p/'Helper.cs').write_text('class Queries { public static string Build() => "SELECT * FROM '+name+'"; }')
                commit()
            helper('TAB_OLD')
            with app.start_server(root/'runs',private=True) as server:
                h=server.hub
                def go(action,**kw):return h.dispatch(dict(action=action,**kw),True)
                def wait():
                    for _ in range(900):
                        if not h.running and h.manager.active is None:return
                        time.sleep(.1)
                    self.fail('queue timed out')
                sid=go('register',repo=str(p),name='SQL',site='Test',branch='main')['sid']
                wait()
                old=go('state',sid=sid,q='TAB_OLD',kind='DATA')
                self.assertEqual(old['cards'][0]['name'],'TAB_OLD')
                helper('TAB_NEW')
                go('sync',sid=sid);wait()
                new=go('state',sid=sid,q='TAB_NEW',kind='DATA')
                self.assertEqual(new['cards'][0]['name'],'TAB_NEW')
                self.assertFalse(go('source_page',sid=sid,snap=new['snap'],q='TAB_OLD')['items'])
                self.assertTrue(go('source_page',sid=sid,snap=old['snap'],q='TAB_OLD')['items'])
                job=h.manager.start(dict(repo=str(p),branch='main',languages=['cs','pas'],cards_only=True,parsers=['builtin'],auto=True))
                wait()
                self.assertEqual(h.manager.items[job]['state'],'done')
                with zipfile.ZipFile(h.manager.folder(job)/'result.zip') as z:
                    self.assertIn('SQLCoverage.json',z.namelist())
                    for name in ('Cards.html','FlowMap.html'):
                        page=z.read(name).decode()
                        self.assertIn('ONLY_IN_TEXT',page)
                        self.assertNotIn('</script><b>literal</b>',page)
                imported=go('import',job=job)['sid']
                for selected in (sid,imported):
                    search=go('state',sid=selected,q='ONLY_IN_TEXT',sqlPanel=True)
                    self.assertEqual(go('source_page',sid=selected,snap=search['snap'],q='PASCAL_LITERAL')['items'][0]['line'],4)
                    self.assertEqual(search['sourceMatches']['items'][0]['line'],1)
                    self.assertEqual(search['sqlCoverage']['summary']['parsed'],1)
                with self.assertRaises(ValueError):go('source_page',sid=imported,snap=new['snap'],q='TAB_NEW')
                self.assertTrue(go('state',sid=imported,q='TAB_NEW',kind='DATA')['cards'])

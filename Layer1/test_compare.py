"""Local repositories only. Compare real commits, tags and branches through the service."""
import json,csv,io,tempfile,time,unittest,zipfile
from pathlib import Path
from compare import Comparisons,ref_spec,make_demo,fetch,git,InputError
from jobs import Manager,HOME
from impact import Store
from change_engine import ddl
from change_report import sheet

class CompareTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.manager=Manager(self.root/'runs')
        self.store=Comparisons(self.manager,Store(self.manager))
        self.repo=Path(make_demo(self.root))
        self.base=git(self.repo,'rev-parse','v1.0')
        self.after=git(self.repo,'rev-parse','HEAD')
        self.args=dict(repo=str(self.repo),base='v1.0',baseType='tag',target='release/stock',targetType='branch',
                       system='DB',fab='A',environment='TEST',db_service='BOOK')
    def commit(self,p=None):
        p=p or self.repo
        git(p,'add','--','.')
        git(p,'-c','user.name=QA','-c','user.email=qa@localhost','-c','commit.gpgSign=false','commit','-qm','test')
        return git(p,'rev-parse','HEAD')
    def wait(self):
        for _ in range(1200):
            if not self.manager.active:return
            time.sleep(.025)
        self.fail('job did not finish')
    def compare(self,**kw):
        self.j=self.store.start(dict(self.args,**kw))
        self.wait()
        self.assertEqual(self.store.items[self.j]['state'],'done',self.store.items[self.j])
        self.assertFalse((self.store.folder(self.j)/'work').exists())
        with zipfile.ZipFile(self.store.report(self.j)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(set(z.namelist()),{'Impact.csv','Regression.csv','Change-Impact.html','report.json'})
            return json.loads(z.read('report.json'))
    def test_pinned_refs(self):
        (self.repo/'dirty.pas').write_text('ignored')
        r=self.compare()
        self.assertEqual([x['sha'] for x in r['refs']],[self.base,self.after])
        self.assertEqual(len(r['files']),1)
        self.assertTrue((self.repo/'dirty.pas').is_file())
        self.assertEqual({x['status'] for x in r['changes']},{'MODIFY','ADD'})
        self.assertTrue(any('p_qty = -1、0、1' in t['action'] and 'E043' in t['expect'] for t in r['tests']))
        self.assertFalse(self.manager.list())
    def test_short_and_full_reverse(self):
        r=self.compare(baseType='commit',base=self.after[:10],targetType='commit',target=self.base)
        self.assertTrue(any(x['status']=='DELETE' for x in r['changes']))
        self.assertEqual(self.compare(baseType='commit',base=self.base,targetType='commit',target=self.after)['refs'][1]['sha'],self.after)
    def test_annotated_tag_branch_collision(self):
        git(self.repo,'branch','v1.0',self.after)
        git(self.repo,'-c','user.name=Demo','-c','user.email=d@localhost','-c','tag.gpgSign=false','tag','-a','ann','-m','release',self.base)
        r=self.compare(base='ann',target='v1.0')
        self.assertEqual([x['sha'] for x in r['refs']],[self.base,self.after])
        self.assertEqual(self.compare(target='v1.0')['refs'][0]['sha'],self.base)
    def test_equal(self):
        for args in (dict(targetType='tag',target='v1.0'),dict(baseType='commit',base=self.after)):
            r=self.compare(**args)
            self.assertFalse(r['changes'] or r['tests'] or r['files'])
    def test_all_sources_deleted(self):
        (self.repo/'PKG_BOOK.pkb').unlink()
        self.commit()
        r=self.compare()
        self.assertTrue(any(x['status']=='DELETE' and x['kind']=='procedure' for x in r['changes']))
        r=self.compare(baseType='branch',base='release/stock',targetType='tag',target='v1.0')
        self.assertTrue(any(x['status']=='ADD' for x in r['changes']))
    def test_rename_and_nonparsed(self):
        (self.repo/'PKG_BOOK.pkb').rename(self.repo/'Move.pkb')
        (self.repo/'Readme.md').write_text('test')
        self.commit()
        r=self.compare(baseType='commit',base=self.after)
        self.assertTrue(any(x['status']=='MOVE' and x['kind']=='procedure' for x in r['changes']))
        self.assertTrue(any(x['priority']=='REVIEW' and x['name']=='Readme.md' for x in r['changes']))
    def test_ddl(self):
        self.assertEqual(ddl("-- drop table MY_TAB;\nALTER TABLE S.T ADD Q NUMBER;"),[('ALTER','S.T')])
        (self.repo/'alter.ddl').write_text("alter table book_inventory add value1 number;")
        self.commit()
        r=self.compare(baseType='commit',base=self.after)
        self.assertEqual(r['changes'][0]['deps'],[['ALTER','BOOK_INVENTORY']])
        self.assertTrue(any(t['theme']=='結構相容' for t in r['tests']))
    def test_local_routes_and_sql(self):
        p=self.repo/'Client.pas'
        p.write_text("""procedure TF.Click;
begin Load; end;
procedure TF.Load;
begin CommonService.Execute('select * from A'); end;""")
        a=self.commit()
        p.write_text(p.read_text().replace('select * from A','update B set Q=1'))
        self.commit()
        rules=json.loads((HOME/'flow_config.json').read_text())['patterns']
        r=self.compare(baseType='commit',base=a,patterns=rules)
        c=next(x for x in r['changes'] if x['name']=='TF.Load')
        self.assertIn(['READS','A'],c['old']['deps'])
        self.assertIn(['UPDATES','B'],c['new']['deps'])
        self.assertTrue(any(x['entry']=='TF.Click' and x['side']=='BOTH' for x in c['routes']))
    def test_untrusted_ref_and_cleanup(self):
        for typ,raw in [('commit','HEAD~1'),('tag','-b'),('branch','x..z'),('commit','bada55'),('tree','abc')]:
            with self.assertRaises(InputError):ref_spec(dict(xType=typ,x=raw),'x')
        j=self.store.start(dict(self.args,target='absent'))
        self.wait()
        self.assertEqual(self.store.items[j]['state'],'failed')
        self.assertFalse((self.store.folder(j)/'work').exists())
        self.assertTrue((self.repo/'PKG_BOOK.pkb').is_file())
        with self.assertRaises(InputError):self.store.report(j)
    def test_persistence(self):
        r=self.compare(demo=True)
        self.assertTrue(any(x['baseline']=='BASE' for x in r['scopes']))
        self.assertTrue(any(x['baseline']=='DIFFERENT' for x in r['scopes']))
        self.assertEqual({p['fab'] for c in r['changes'] for p in c['routes']},{'SITE_A','SITE_B'})
        self.assertTrue(all(t['status']=='未執行' for t in r['tests']))
        self.store.progress(self.j,dict(test='T001',status='通過'))
        reopened=Comparisons(self.manager,Store(self.manager))
        self.assertEqual(reopened.progress(self.j),{'T001':'通過'})
        with self.assertRaises(InputError):self.store.progress(self.j,dict(test='T000',status='失敗'))
        self.assertIsNone(self.manager.active)
    def test_separate_scopes(self):
        p=self.root/'client';p.mkdir();git(p,'init','-q');git(p,'symbolic-ref','HEAD','refs/heads/main')
        for name in ['Reserve.pas','Reserve.dfm']:(p/name).write_bytes((HOME/'example'/name).read_bytes())
        self.commit(p)
        for fab,env,db in [('A','TEST','BOOK'),('B','TEST','BOOK'),('C','PROD','BOOK'),('D','TEST','OTHER')]:
            j=self.manager.start(dict(system='UI',fab=fab,environment=env,db_service=db,repo=str(p),branch='main'))
            self.wait()
            self.assertEqual(self.manager.items[j]['state'],'done')
        j=self.manager.start(dict(system='DB',fab='A',environment='TEST',db_service='BOOK',repo=str(self.repo),branch='release/stock'))
        self.wait()
        r=self.compare()
        paths=[p for c in r['changes'] for p in c['routes'] if p['why']=='CALLER']
        self.assertEqual({p['fab'] for p in paths},{'A','B'})
        self.assertTrue(all('OnClick' in p['entry'] for p in paths))
        self.assertEqual(next(s['baseline'] for s in r['scopes'] if s['job']==j),'TARGET')
        self.assertEqual(len(self.manager.list()),5)
    def test_escaping(self):
        p=self.repo/'X.pas'
        p.write_text("procedure TF.Click; begin Msg('</script><script>oops</script>'); end;")
        self.commit()
        self.compare()
        with zipfile.ZipFile(self.store.report(self.j)) as z:
            self.assertNotIn(b'<script>oops',z.read('Change-Impact.html'))
            records=list(csv.reader(io.StringIO(z.read('Regression.csv').decode('utf-8-sig'))))
            self.assertEqual(len(records),self.store.items[self.j]['tests']+1)
        self.assertIn("'=1+",sheet([['=1+2']]).decode())
    def test_shared_data_and_no_duplicate_priority_downgrade(self):
        d=self.compare(demo=True)
        base=next(x for x in d['changes'] if x['name']=='PKG_BOOK.RESERVE')
        self.assertTrue(any(t['entry']=='PKG_BOOK.CANCEL_RESERVATION' and t['why']=='DATA' and t['side']=='TARGET' for t in base['routes']))
        for r in base['routes']:
            if r['op']=='UPDATES':
                self.assertTrue(any(r['id'] in t['paths'] and t['priority']=='P1' for t in d['tests']))

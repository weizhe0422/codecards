"""Consumer-to-DB traversal across snapshot boundaries, evidence and isolation."""
import json,shutil,tempfile,time,unittest,zipfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from impact import Index,Store,compact,HOME
import impact_demo
from jobs import Manager,git
from build_cards import compile_cards

class Impact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items=impact_demo.fixtures()
        cls.index=Index(cls.items)
    def test_table(self):
        rows=self.index.query('table','book_inventory')['rows']
        self.assertEqual(len(rows),11)
        self.assertEqual(len({self.index.meta[r['origin']]['system'] for r in rows}),4)
        self.assertEqual(sum(r['op']=='UPDATES' for r in rows),5)
        self.assertFalse(any('History' in r['entry'] for r in rows))
        self.assertEqual([r['conditions'] for r in rows if r['entry']=='TMove.Submit'],[['Approved']])
        self.assertFalse(self.index.query('table','inventory')['rows'])
    def test_cross_ownership(self):
        paths=[r for r in self.index.query('table','BOOK_INVENTORY')['rows'] if r['cross']]
        self.assertEqual(len(paths),4)
        for r in paths:
            self.assertEqual(len({self.index.meta[s['job']]['fab'] for s in r['route']}),1)
            self.assertEqual([x['name'] for x in r['route']],['TReserveForm.btnReserve.OnClick','TReserveForm.btnReserveClick','TReserveForm.Submit','PKG_BOOK.RESERVE'])
            self.assertTrue(all(x['line'] and x['path'] and x['text'] for x in r['route']))
    def test_procedure(self):
        rows=self.index.query('procedure','pkg_book.reserve')['rows']
        self.assertEqual(sum(r['op']=='CALL' for r in rows),2)
        self.assertEqual(sum(r['op']=='DEFINITION' for r in rows),2)
        self.assertFalse(self.index.query('procedure','RESERVE')['rows'])
    def test_component(self):
        rows=self.index.query('component','commonservice.execute')['rows']
        self.assertEqual(len(rows),5)
        self.assertTrue(all(r['arity']==1 and r['service']=='LibraryGateway' for r in rows))
        self.assertEqual(sum('History' in r['entry'] for r in rows),2)
        self.assertEqual(len(self.index.query('component','Db.Call')['rows']),2)
        self.assertEqual(len(self.index.query('component','SqlTransport.SubmitSQL')['rows']),4)
    def test_boundaries(self):
        for field,v in [('fab','SITE_B'),('environment','PROD'),('db_service','Other'),('db_service',None),('environment','未核對')]:
            pair=deepcopy(self.items[:2]);pair[0][2]['scope'][field]=v
            idx=Index(pair)
            self.assertFalse(any(x['cross'] for x in idx.query('table','BOOK_INVENTORY')['rows']))
            calls=idx.query('procedure','PKG_BOOK.RESERVE')['rows']
            self.assertEqual(next(r for r in calls if r['op']=='CALL')['state'],'UNRESOLVED')
    def test_multi_definition(self):
        pair=deepcopy(self.items[:2])
        idx=Index(pair+[('alternative','v2',pair[1][2])])
        self.assertFalse(any(x['cross'] for x in idx.query('table','BOOK_INVENTORY')['rows']))
        self.assertIn('不唯一',idx.query('procedure','PKG_BOOK.RESERVE')['rows'][-1]['note'])
    def test_result_limit(self):
        with patch('impact.MAX_ROWS',3):
            result=self.index.query('table','BOOK_INVENTORY')
            self.assertEqual(len(result['rows']),3)
            self.assertTrue(result['truncated'])
    def test_cycles(self):
        items=deepcopy(self.items[1:2])
        doc=items[0][2]
        e=doc['edges'][0]
        doc['edges'].append(dict(e,kind='CALLS',dst=e['src']))
        r=Index(items).query('table','BOOK_INVENTORY')
        self.assertTrue(r['cycles'])
        self.assertEqual(len(r['rows']),2)
    def test_unreviewed_and_external(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/'src';src.mkdir()
            (src/'A.pas').write_text("""procedure TF.Load;
begin
  Shared.Publish('ready');
  External.Run('select * from HIDDEN');
  Logger.WriteLog('delete from SECRET');
end;""")
            d=compile_cards(src,HOME/'pilot.json',root/'out')
            idx=Index([('test','main',compact(d))])
            # Without any registered component the text is shown as a candidate, never as a linked flow.
            hidden,=idx.query('table','HIDDEN')['rows']
            self.assertIn('候選',hidden['note'])
            self.assertNotIn('state',hidden)
            self.assertFalse(idx.query('table','SECRET')['rows'])
            self.assertEqual(idx.query('component','External.Run')['rows'][0]['state'],'PENDING')
            self.assertEqual(idx.query('component','Shared.Publish')['rows'][0]['entry'],'TF.Load')
    def test_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=compile_cards(HOME/'example',HOME/'pilot.json',Path(tmp)/'out')
            del d['call_sites']
            idx=Index([('old','main',compact(d))])
            self.assertTrue(idx.notes)
            self.assertEqual(idx.query('procedure','pkg_book.reserve')['rows'][-1]['entry'],'TReserveForm.btnReserve.OnClick')
    def test_real_git_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            m=Manager(root/'runs')
            st=Store(m)
            repos={}
            for sys,files in [('Client',['Reserve.pas','Reserve.dfm']),('Database',['PKG_BOOK.pkb'])]:
                p=root/sys;p.mkdir();repos[sys]=p
                for f in files:shutil.copyfile(HOME/'example'/f,p/f)
                git(p,'init','-q');git(p,'symbolic-ref','HEAD','refs/heads/main')
                git(p,'add','.')
                git(p,'-c','user.name=Demo','-c','user.email=test@localhost','-c','commit.gpgSign=false','commit','-qm','demo')
            def scan(system,fab='SITE_A'):
                j=m.start(dict(repo=str(repos[system]),system=system,branch='main',fab=fab,environment='TEST',db_service='LIBRARY.BOOK'))
                for _ in range(600):
                    if m.active is None:break
                    time.sleep(.03)
                self.assertEqual(m.items[j]['state'],'done',m.items[j])
                self.assertFalse((m.folder(j)/'work').exists())
                with zipfile.ZipFile(m.folder(j)/'result.zip') as z:self.assertIn('impact.json',z.namelist())
                return j
            old=scan('Client');scan('Database')
            first=st.get()
            self.assertEqual(len(first.query('table','BOOK_INVENTORY')['rows']),4)
            self.assertIs(st.get(),first)
            recent=scan('Client');scan('Client','SITE_B')
            latest=st.get()
            self.assertNotEqual(first.version,latest.version)
            self.assertNotIn(old,latest.meta);self.assertIn(recent,latest.meta)
            self.assertEqual(len(latest.meta),3)
            self.assertEqual(len(latest.query('table','BOOK_INVENTORY')['rows']),4)
            self.assertFalse(st.get(True) is latest)
            (m.folder(recent)/'result.zip').write_bytes(b'broken')
            after=Store(Manager(m.root)).get()
            self.assertNotIn(old,after.meta)
            self.assertNotIn(recent,after.meta)
            self.assertTrue(after.notes)
    def test_conditional_component_and_early_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'src';src.mkdir()
            (src/'App.pas').write_text("""procedure TF.Save;
begin Db.Call('PKG_BOOK.RESERVE',1); end;
procedure TF.Run(Approved:Boolean);
begin
 if False then Db.Call('PKG_BOOK.NEVER', 1);
 if Approved then Save;
end;""")
            doc=compile_cards(src,HOME/'pilot.json',root/'out')
            idx=Index([('test','main',compact(doc))])
            self.assertFalse(idx.query('procedure','PKG_BOOK.NEVER')['rows'])
            for kind,name in [('component','TF.Save'),('procedure','PKG_BOOK.RESERVE'),('component','Db.Call')]:
                rows=idx.query(kind,name)['rows']
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]['conditions'],['NOT (False)','Approved'])
                self.assertEqual(rows[0]['entry'],'TF.Run')
    def test_qualified_tables_are_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'src';src.mkdir()
            (src/'App.pas').write_text("""procedure TF.Q;
begin
 CommonService.Execute('select * from A.LOANS');
 CommonService.Execute('delete from B.LOANS');
end;""")
            doc=compile_cards(src,HOME/'flow_config.json',root/'out')
            idx=Index([('test','main',compact(doc))])
            self.assertFalse(idx.query('table','LOANS')['rows'])
            self.assertEqual([x['op'] for x in idx.query('table','a.loans')['rows']],['READS'])
            self.assertEqual([x['op'] for x in idx.query('table','B.LOANS')['rows']],['DELETES'])

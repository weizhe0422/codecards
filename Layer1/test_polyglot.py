import json, os, tempfile, time, unittest, zipfile
from pathlib import Path
import jobs, polyglot, card_contract
from unittest.mock import patch

class Routing(unittest.TestCase):
    def test_selection(self):
        for bad in (False,[],['cs','cs'],['invalid'],'sql'):
            with self.assertRaises(ValueError):polyglot.select(bad)
        self.assertEqual(polyglot.language('screen.CS'),'cs')
        self.assertEqual(polyglot.language('library.PKB'),'sql')
        self.assertEqual(polyglot.language('form.pas'),'pas')

    def test_failed_tool(self):
        with patch.object(polyglot,'ROSLYN',Path('/missing/test')):
            with self.assertRaisesRegex(ValueError,'ROSLYN_FAILED'):
                polyglot.attach({'symbols':[]},{'c.cs':'class C {}'},{'wrappers':[]})

@unittest.skipUnless(polyglot.ROSLYN.is_file(), 'Requires packaged Roslyn')
class Mixed(unittest.TestCase):
    def run_job(self,**opts):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        m=jobs.Manager(Path(tmp.name)/'runs')
        j=m.start(dict(cards_only=True,auto=True,**opts))
        for i in range(900):
            if not m.active:break
            time.sleep(.1)
        row=m.items[j]
        self.assertEqual(row['state'],'done',row)
        self.assertEqual(row['work'],'cleaned')
        self.assertFalse((m.folder(j)/'work').exists())
        with zipfile.ZipFile(m.folder(j)/'result.zip') as z:
            doc=json.loads(z.read('layer1.json'))
            card_contract.validate(doc)
            self.assertIn('FlowMap.html',z.namelist())
            self.assertEqual(json.loads(z.read('summary.json'))['language_files'],row['language_files'])
            return doc
    def test_mixed(self):
        self.assertTrue(polyglot.ready())
        doc=self.run_job(demo=True,mixedDemo=True,languages='auto')
        cards={c['id']:c for c in doc['cards']}
        edges={(cards[e['src']]['name'],e['kind'],cards[e['dst']]['name']):e for e in doc['edge']}
        print('Mixed',len(cards),'cards',len(edges),'links',list(edges),flush=True)
        self.assertIn(('LibraryClient.Submit','CALLS','LibraryClient.Reserve'),edges)
        for method in ('LibraryClient.Reserve','TReserveForm.Submit'):
            e=edges[method,'DB_CALL','PKG_BOOK.RESERVE']
            self.assertEqual(e['resolution'],'CANDIDATE')
            self.assertIn("PKG_BOOK.RESERVE",next(v['snippet'] for v in doc['evidence'] if v['id']==e['evidence_id']))
        self.assertIn(('PKG_BOOK.RESERVE','UPDATES','BOOK_INVENTORY'),edges)
        self.assertIn(('PKG_BOOK.RESERVE','RAISES','E042'),edges)
        self.assertTrue(any(c['fields'].get('mechanism')=='CSHARP_THROW' for c in cards.values()))
    def test_live_index(self):
        import hub_index as ix
        with tempfile.TemporaryDirectory() as tmp:
            files=[jobs.HOME/'LibraryClient.cs',jobs.HOME/'example/Reserve.pas',jobs.HOME/'example/PKG_BOOK.pkb']
            cards=[c for p in files for c in ix.parse(p.name,p.read_text(),{},Path(tmp))['cards']]
            self.assertEqual(sum(k=='DB_CALL · CANDIDATE' for a,k,b in ix.link(cards)),2)

    def test_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            jobs.git(p,'init','-q','-b','main')
            for name in ('a.pkb','b.pkb'):
                (p/name).write_bytes((jobs.HOME/'example/PKG_BOOK.pkb').read_bytes())
            (p/'App.CS').write_text('''class Client {
void Action(){
 // Db.Call("SHOULD_NOT_EXIST");
 Db.Call("PKG_BOOK.RESERVE");
 cmd.CommandText = "select * from BOOK_INVENTORY";
 Db.Call(variableName);
}
}''')
            jobs.git(p,'add','.')
            jobs.git(p,'-c','user.name=Demo','-c','user.email=example@localhost','commit','-qm','Example')
            args=dict(repo=str(p),branch='main',parsers=[])
            for keys in (['cs'],['cs','sql'],['sql']):
                doc=self.run_job(languages=keys,**args)
                self.assertFalse(any(e['kind']=='DB_CALL' for e in doc['edge']))
                self.assertEqual(set(polyglot.language(v['path']) for v in doc['evidence']),set(keys))
                if 'cs' in keys:
                    self.assertTrue(any('PKG_BOOK.RESERVE' in x['reason'] for x in doc['gap']))
                    self.assertTrue(any('動態' in x['reason'] for x in doc['gap']))
                    self.assertFalse(any('SHOULD_NOT_EXIST' in x['reason'] for x in doc['gap']))
                    self.assertTrue(any(e['kind']=='READS' for e in doc['edge']))

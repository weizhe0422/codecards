from pathlib import Path
import unittest
import shutil
from tempfile import TemporaryDirectory
from build_cards import compile_cards, HOME
from lookup import lookup

class Tests(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.src=self.root/'example'
        shutil.copytree(HOME/'example',self.src)
        self.out=self.root/'result'
    def make(self):
        self.r=compile_cards(self.src,HOME/'pilot.json',self.out)
        self.edges=self.r['edge']
        self.cards=self.r['cards']
        self.trace=lookup(self.out/'cards.sqlite','E042')
    def edit(self,name,old,new):
        p=self.src/name
        p.write_text(p.read_text(encoding='utf8').replace(old,new),encoding='utf8')
    def test_demo(self):
        self.make()
        self.assertEqual([len(self.cards),len(self.edges),len(self.r['binding'])],[6,6,1])
        self.assertEqual(self.trace[-1][3],'TReserveForm.btnReserve.OnClick')
        self.assertEqual([t[2] for t in self.trace],['STATIC','STATIC','CANDIDATE','CANDIDATE'])
        self.assertEqual(lookup(self.out/'cards.sqlite','E0420'),[])
        self.assertEqual(len({e['dst'] for e in self.edges if e['kind'] in ('READS','UPDATES')}),1)
        self.assertEqual(sum(e['kind']=='UPDATES' for e in self.edges),1)
    def test_dynamic(self):
        self.edit('Reserve.pas',"'PKG_BOOK.RESERVE'",'ProcName')
        self.make()
        self.assertTrue(self.r['gap'])
        self.assertFalse(any(e['kind']=='DB_CALL' for e in self.edges))
        self.assertEqual(len(self.trace),2)
    def test_duplicate(self):
        shutil.copy(self.src/'PKG_BOOK.pkb',self.src/'other.pkb')
        self.make()
        self.assertTrue(self.r['gap'])
        self.assertFalse(any(e['kind']=='DB_CALL' for e in self.edges))
        self.assertFalse(any(t[3] for t in self.trace))
    def test_two_sites(self):
        self.edit('PKG_BOOK.pkb','    UPDATE book_inventory',"""    IF p_qty < 0 THEN
      raise_application_error(-20042, 'E042');
    END IF;
    UPDATE book_inventory""")
        self.make()
        self.assertEqual([c['fields']['site_no'] for c in self.cards if c['type']=='ERROR'],[1,2])
        self.assertEqual(len([t for t in self.trace if t[3]]),2)
    def test_comment(self):
        self.edit('PKG_BOOK.pkb','    UPDATE book_inventory','    -- UPDATE phantom\n    UPDATE book_inventory')
        self.make()
        self.assertEqual(len(self.cards),6)
    def test_different_scope(self):
        self.make()
        old=self.r['scope']['snapshot']
        p=self.root/'config.json'
        p.write_text((HOME/'pilot.json').read_text(encoding='utf8').replace('"DEMO"','"OTHER"'),encoding='utf8')
        other=compile_cards(self.src,p,self.root/'second')
        self.assertNotEqual(old,other['scope']['snapshot'])

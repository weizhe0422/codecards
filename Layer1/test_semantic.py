import unittest,json,zipfile,threading,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import semantic_cards as sc,sem_review,issue_search,issue_bench as b,retrieve
from jobs import InputError
from discovery import ReviewError

class Semantics(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        root=Path(td.name);self.d=b.read(b.HOME/'sample/layer1.json')
        with zipfile.ZipFile(root/'result.zip','w') as z:
            for p in ('','parsers/builtin/'):z.writestr(p+'layer1.json',json.dumps(self.d))
        self.m=SimpleNamespace(root=root,folder=lambda j:root,lock=threading.Lock(),items={'job':dict(state='done',parsers=['tree','builtin'])})
        self.g=SimpleNamespace(cfg={'url':'http://127.0.0.1/v1/chat/completions','model':'test'},key='',version='ok',busy=threading.Lock(),lock=threading.Lock())
        self.desk=self.m.semantic=sem_review.Desk(self.m,self.g)
        self.o=dict(job='job',engine='tree',cid='C03')
        self.card=self.call('get')
    def call(self,act,**more):
        return self.desk.dispatch(dict(self.o,action=act,**more))
    def change(self,act,**more):
        r=self.call(act,key=self.card['row']['key'],version=self.card['state']['version'],**more)
        self.card=r;return r
    def manual(self):
        self.change('draft',text={'purpose':'測試專屬詞 hyperquantumxyz'},refs=['V03'])
    def approve(self):
        self.change('approve',reviewer='QA',checked=True,text=self.card['state']['draft']['text'])
    def test_annotated_evidence(self):
        side=sc.compile_semantics(self.d)
        self.assertEqual(len(side['cards']),6)
        self.assertTrue(any(f['via']==['V08','V09'] and f['candidate'] and 'E042' in f['text'] for f in side['cards'][0]['facts']))
        self.assertTrue(any(f['group']=='ui' and f['candidate'] for f in self.card['row']['facts']))
        self.assertTrue(any(f['group']=='condition' and 'p_qty' in f['text'] for f in self.card['row']['facts']))
    def test_gate(self):
        def hits():return issue_search.search(self.m,self.g,dict(self.o,text='hyperquantumxyz'))['semantic']
        self.assertFalse(hits());self.manual();self.assertFalse(hits())
        with self.assertRaises(InputError):self.change('approve',reviewer='a',checked=False)
        self.approve();self.assertEqual(hits()[0]['id'],'C03')
        self.manual();self.change('reject',reviewer='a');self.assertTrue(hits())
        self.assertEqual(self.call('get',engine='builtin')['state']['version'],0)
        self.change('revoke',reviewer='QA');self.assertFalse(hits())
    def test_changed_input(self):
        self.manual()
        with self.assertRaises(InputError):self.change('approve',reviewer='QA',checked=True,text={'purpose':'changed'})
        with self.assertRaises(InputError):self.call('reject',reviewer='B',key=self.card['row']['key'],version=0)
        with self.assertRaises(InputError):self.call('source',ref='fake')
        with self.assertRaises(InputError):self.change('draft',text={'operation':'bad'},refs=['fake'])
    def test_export(self):
        self.manual();self.assertNotIn('hyperquantumxyz',str(self.call('export')))
        self.approve();self.assertIn('hyperquantumxyz',str(self.call('export')))
    def test_explicit_model(self):
        self.manual()
        params=dict(modelVersion='ok',fingerprint=self.card['fingerprint'],consent=True)
        with patch('gap_model.ask',return_value={'purpose':'new'}) as ask:
            for change in [dict(consent=False),dict(modelVersion='bad'),dict(glossary='different'),dict(fingerprint='bad')]:
                with self.assertRaises(InputError):self.change('generate',**dict(params,**change))
            ask.assert_not_called()
            result=self.change('generate',**params)
            self.assertEqual(result['state']['draft']['text']['purpose'],'new')
            self.assertFalse(result['state']['active'])
            self.assertNotIn('cards',ask.call_args.args[3])
    def test_bad_model(self):
        self.manual()
        with patch('gap_model.ask',return_value={'new':'no'}):
            with self.assertRaises(InputError):self.change('generate',consent=True,modelVersion='ok',fingerprint=self.card['fingerprint'])
        self.assertEqual(self.call('get')['state']['version'],1)
        self.assertFalse(self.g.busy.locked())
    def test_reviewed_related(self):
        related=sc.search_text(self.d,{'D01':{'report':'庫存'}})
        self.assertIn('C03',related);self.assertNotIn('C02',related)
    def test_real_results(self):
        rows=b.read(b.HOME/'sem/metrics.json')
        self.assertEqual(len(rows),17);self.assertEqual(len(set(x['id'] for x in rows)),17)
        self.assertEqual(sum(0<(x['enriched'] or 0)<=5 for x in rows),8)
    def test_demo_simulation(self):
        pack=b.read(b.HOME/'sem/demo.json')
        import build_cards
        cfg=b.read(b.HOME/'pilot.json');cfg.update(parser='tree',preprocess=True,defines=['WIN32','VER150'],system='圖書預約')
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            b.write(root/'config.json',cfg)
            build_cards.compile_cards(b.HOME/'example',root/'config.json',root/'out',cards_only=True)
            d=b.read(root/'out/layer1.json');rows=b.read(root/'out/semantic.json')['cards']
            ix=retrieve.index(d);q='預約失敗';base=retrieve.retrieve(ix,q)
            def pos(ls):return next(j for j,x in enumerate(ls,1) if x['name']=='PKG_BOOK.RESERVE')
            self.assertEqual([pos(base),pos(sc.rank(ix,rows,q,base)),pos(sc.rank(ix,rows,q,base,{'C03':pack['correction']}))],[2,2,1])
    def test_review_uncertain(self):
        self.o['cid']='D01';self.card=self.call('get')
        rid=self.card['row']['ref']
        self.change('draft',text={'exception':'未經證實的衝突'},refs=[rid])
        with self.assertRaises(InputError):self.approve()
    def test_two_rounds(self):
        details=b.read(b.HOME/'sem/demo.json')['details']
        self.assertEqual(len(details),6)
        self.assertIn('飯店',details['C03']['before']['purpose'])
        self.assertNotIn('飯店',json.dumps([x['state']['draft']['text'] for x in details.values()],ensure_ascii=False))

import hashlib,threading,unittest,zipfile
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import issue_search as s
import retrieve
from discovery import ReviewError

class Retrieval(unittest.TestCase):
    def test_fixture(self):
        s.verify()
        rows=s.b.read(s.ROOT/'holdout.json')
        log=s.b.read(s.ROOT/'sampling.json')
        self.assertEqual([c['id'] for c in rows],[v['id'] for v in log if v.get('reason')=='入選'])
        self.assertEqual(len(rows),5)
        with zipfile.ZipFile(s.ROOT/'fixtures.zip') as z:
            for name in z.namelist():self.assertEqual(name,hashlib.sha256(z.read(name)).hexdigest())
            for c in rows:
                manifest=s.b.read(s.ROOT/'manifest.json')[c['id']]
                old=z.read(manifest[c['path']]).decode('utf-8-sig','replace').replace('\r','').split('\n')
                self.assertEqual(c['before'],old[c['line']-1])
                self.assertIn('-'+c['before'],c['patch'].splitlines())

    def test_gold_isolation(self):
        doc=s.b.read(s.HOME/'sample/layer1.json')
        c=dict(title='reserve',method='PKG_BOOK.RESERVE',path='PKG_BOOK.pkb',line=9,revision=doc['scope']['revision'],patch='-x')
        x=s.evaluate_run(doc,c,['inventory'])
        y=s.evaluate_run(doc,dict(c,method='Dummy',line=88,path='Dummy.pas',patch='-reserve'),['inventory'])
        for m in s.MODES:
            self.assertTrue(x[m]['top'])
            self.assertEqual(x[m]['top'],y[m]['top'])
        with self.assertRaises(ValueError):s.evaluate_run(doc,dict(c,revision='other'),[])

    def test_graph(self):
        def stub(name,body,path='one.pas'):
            return dict(name=name,fields=dict(language='Delphi'),v=dict(path=path,start_line=9,snippet=body))
        cards={'w':stub('TForm.Stop','Self.FDone := True;'),'r':stub('TForm.Run','if FDone then exit;'),
            'x':stub('TForm.Ignore',"// FDone\nLog('FDone');"),'other':stub('TAlt.Do','if FDone then exit;'),
            'otherfile':stub('TForm.Hold','if FDone then exit;','other.pas')}
        edges,state=retrieve.graph(dict(edge=[]),cards)
        self.assertEqual(set(state),{'w','r'})
        self.assertEqual(edges['w'][0][0],'r')
        self.assertIn('FDone',edges['r'][0][3])

    def test_model_payload(self):
        with patch.object(s.gap_model,'ask',return_value={'terms':['Save','save','inventory']}) as ask:
            self.assertEqual(s.expand('測試',{},''),(['save','inventory'],''))
            self.assertEqual(ask.call_args.args[3],{'ticket':'測試'})
        for reply in [{'terms':['bad!']},{'terms':[]},{}]:
            with patch.object(s.gap_model,'ask',return_value=reply):
                terms,error=s.expand('x',{},'');self.assertFalse(terms);self.assertTrue(error)

    def test_user_job(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            with zipfile.ZipFile(base/'result.zip','w') as z:
                z.write(s.HOME/'sample/layer1.json','parsers/tree/layer1.json')
            mgr=SimpleNamespace(lock=threading.Lock(),folder=lambda j:base,items={'j':dict(state='done',parsers=['builtin','tree'])})
            desk=SimpleNamespace(lock=threading.Lock(),busy=threading.Lock(),version='v',cfg=dict(url='internal'),key='')
            req=dict(text='reserve',job='j',engine='tree')
            with patch.object(s.gap_model,'ask',side_effect=ReviewError('連線失敗')) as ask:
                a=s.search(mgr,desk,req)
                self.assertFalse(a['main']);self.assertTrue(a['top']);ask.assert_not_called()
                with self.assertRaises(s.InputError):s.search(mgr,desk,dict(req,llm=True,version='stale'))
                ask.assert_not_called()
                b=s.search(mgr,desk,dict(req,llm=True,version='v'))
                self.assertEqual(a['top'],b['top']);self.assertTrue(b['warning'])
                for fields in (dict(text=' '),dict(text='a'*2001),dict(engine='ast')):
                    with self.assertRaises(s.InputError):s.search(mgr,desk,dict(req,**fields))

    def test_escape(self):
        self.assertNotIn('</script><img',s.screen({'x':'</script><img src=x>'}))
    def test_record(self):
        report=s.b.read(s.ROOT/'results.json')
        self.assertEqual(len({x['id'] for x in report['rows']}),11)
        for name,n in [('blind',5),('dev',6)]:
            rows=[x for x in report['rows'] if x['group']==name]
            self.assertEqual(len(rows),n)
            for k in s.b.ENGINES:
                for m in s.MODES:self.assertEqual(s.metrics(rows,k,m),report['summary'][name][k][m])
                for x in rows:
                    if x['error']:self.assertEqual(x['results'][k]['offline'],x['results'][k]['local'])
                    if name=='dev':
                        self.assertEqual(s.b.read(s.b.ROOT/'baseline.json')[x['id']][k]['title'],x['results'][k]['old']['rank'])

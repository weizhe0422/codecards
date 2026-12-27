import hashlib,unittest,zipfile
import issue_bench as b

class TestIssueBench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc=b.read(b.HOME/'sample/layer1.json')
        cls.case=dict(id='local',title='Reserve',keywords='table',path='PKG_BOOK.pkb',line=9,revision=cls.doc['scope']['revision'])
    def test_fixture_digest(self):
        with zipfile.ZipFile(b.ROOT/'fixtures.zip') as z:
            for n in z.namelist():self.assertEqual(n,hashlib.sha256(z.read(n)).hexdigest())
            for row in b.read(b.ROOT/'cases.json'):
                source=b.read(b.ROOT/'manifest.json')[row['id']]
                self.assertTrue(set(source.values())<=set(z.namelist()))
                line=z.read(source[row['path']]).decode('utf-8-sig','replace').replace('\r','').split('\n')[row['line']-1]
                self.assertIn('-'+line,row['patch'].splitlines())
    def test_expected_fields_never_affect_ranking(self):
        a=b.evaluate(self.doc,self.case)
        x=b.evaluate(self.doc,dict(self.case,path='Reserve.pas',line=17,method='Missing',fix='Reserve',patch='Reserve'))
        self.assertIsNotNone(a['target']);self.assertIsNone(x['target'])
        for k in ('title','detail'):
            self.assertEqual([r['id'] for r in a[k]['top']],[r['id'] for r in x[k]['top']])
            self.assertEqual([r['score'] for r in a[k]['top']],[r['score'] for r in x[k]['top']])
    def test_reject_wrong_revision(self):
        for extra in [dict(revision='wrong'),dict(snapshot='wrong'),dict(line=0),dict(line=True),dict(path='no.such')]:
            with self.assertRaises(ValueError):b.custom(self.doc,dict(self.case,**extra))
    def test_missing_keyword(self):
        r=b.evaluate(self.doc,dict(self.case,title='zqzqzq'))
        self.assertFalse(r['title']['rank']);self.assertIsNotNone(r['target'])
    def test_safe_html(self):
        page=b.screen([{'title':'</script><img src=x>'}])
        self.assertNotIn('</script><img src=x>',page)
        self.assertNotIn('@TOKEN@',page)
    def test_gate(self):
        data=b.read(b.ROOT/'results.json');base=b.read(b.ROOT/'baseline.json')
        self.assertEqual(b.regression(data,base),[])
        data[0]['results']['tree']['title']['rank']=100
        self.assertTrue(b.regression(data,base))
        with self.assertRaises(ValueError):b.regression(data[:-1],base)

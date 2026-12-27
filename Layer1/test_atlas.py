import unittest,json,atlas
class AtlasTests(unittest.TestCase):
    def test_legacy(self):
        doc=json.loads((atlas.HERE/'sample/layer1.json').read_bytes())
        p=atlas.payload(doc)
        self.assertIsNone(p['proof'])
        with self.assertRaises(ValueError):
            atlas.payload(doc,{'snapshot':'invalid'})
    def test_receipt(self):
        d={'scope':dict(revision='sha',snapshot='s'),'evidence':[dict(path='a',sha256='x',id='V1',start_line=2,end_line=2,snippet='abc')]}
        src=({'a':'start\r\nabc\r\n'},{'a':'x'},None,'sha')
        self.assertEqual(atlas.receipt(d,src)['failed'],[])
        for k,v in [('start_line',1),('end_line',3),('sha256','bad'),('snippet','other'),('path','other')]:
            self.assertEqual(atlas.receipt(dict(d,evidence=[dict(d['evidence'][0],**{k:v})]),src)['failed'],['V1'])
        with self.assertRaises(ValueError):atlas.receipt(d,src[:3]+('other',))
    def test_portable(self):
        html=atlas.page(dict(doc='</script><img src=x>'),True)
        self.assertNotIn('<img src=x>',html)
        self.assertNotIn('<script src=',html)
        self.assertIn("default-src 'none'",html)

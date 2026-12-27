import json,unittest,tempfile,sys,os
from pathlib import Path
import issue_bench as b
import pilot,neural,verify24,validate_neural
from unittest.mock import patch
class TestPilot(unittest.TestCase):
    def test_isolated_runtime(self):
        if not pilot.supported():self.skipTest('requires offline model pack')
        doc=b.read(b.HOME/'sample/layer1.json')
        out,note=pilot.infer(doc,'reserve inventory',[],pilot.ARMS)
        self.assertFalse(note,note)
        self.assertEqual(set(out),set(pilot.ARMS))
        self.assertTrue(out['both'])
        self.assertIsNotNone(out['both'][0]['dense'])
        self.assertIsNotNone(out['both'][0]['logit'])
        self.assertIsNone(out['cross'][0]['dense'])
        self.assertIsNone(out['dense'][0]['logit'])
    def test_failure(self):
        with patch.object(pilot,'supported',return_value=True),patch('subprocess.run',side_effect=OSError):
            results,msg=pilot.infer({},'test',[],['both'])
            self.assertFalse(results);self.assertTrue(msg)
    def test_bound_reviews(self):
        with tempfile.TemporaryDirectory() as d:
            review=pilot.Review(d)
            uid=review.issue(dict(job='j',revision='r',engine='tree',model='',text='sensitive',old=[],offline=[dict(id='C1')],both=[dict(id='C2'),dict(id='C1')]))
            for bad in (dict(uid=uid,mode='offline',card='C2'),dict(uid=uid,mode='invalid',card='miss'),dict(uid='bad',mode='both',card='C1')):
                with self.assertRaises(pilot.InputError):review.action(bad)
            x=review.action(dict(uid=uid,mode='both',card='C1'))
            self.assertEqual(x['ranks'],dict(old=None,offline=1,both=2))
            review.action(dict(uid=uid,mode='both',card='miss'))
            rows=review.action(dict(action='export'))['reviews']
            self.assertEqual(len(rows),1);self.assertEqual(rows[0]['ranks'],{'both':None})
            self.assertNotIn('sensitive',str(rows))
    def test_frozen(self):
        verify24.check()
        rows=b.read(b.HOME/'validation/results.json')
        self.assertEqual(len(rows),17)
        for row in rows:
            self.assertEqual(set(row['ranks']),set(neural.MODES))
            for k,r in row['ranks'].items():
                if r and r<=5:self.assertEqual(row['target'],row['top'][k][r-1]['id'])
        for c in b.read(b.HOME/'validation/blind.json'):
            with tempfile.TemporaryDirectory() as d:
                validate_neural.materialize(c,Path(d))
                src=(Path(d)/c['path']).read_bytes().decode('utf-8-sig','replace').replace('\r','').split('\n')
                self.assertIn('-'+src[c['line']-1],c['patch'].splitlines())

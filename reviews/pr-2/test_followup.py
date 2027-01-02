"""Red tests for 55e6145. Tests of behavior, not changes to production files."""
import threading
import unittest
from unittest.mock import patch
import team
import test_hub_worker as workers
import test_source_bytes as inputs
from test_source_bytes import build, tables, BIG5
import polyglot

class Control(unittest.TestCase):
    def test_non_whitespace_controls(self):
        self.assertTrue(polyglot.ROSLYN.is_file(),'Roslyn is required')
        for n in (8,26,27,127):
            sql=b'SELECT * FROM MES.LOT'+bytes([n])+b'HIST'
            for filename,raw in inputs.Cards().both(BIG5('客戶名稱'),sql):
                with self.subTest(byte=hex(n),file=filename):
                    result=build({filename:raw})
                    targets=[name for _,name in tables(result)]
                    self.assertIn('NEXT_T',targets)
                    self.assertNotIn('MES.LOT',targets)
                    self.assertTrue(any('建卡' in g['reason'] for g in result['gap']))

class Fleet(unittest.TestCase):
    def test_consecutive_sync(self):
        t=workers.Worker()
        t.setUp()
        self.addCleanup(t.doCleanups)
        entered,release=threading.Event(),threading.Event()
        def wait(*args):
            entered.set()
            release.wait(30)
            raise team.hub_worker.Cancelled()
        with patch.object(team.hub_worker,'run',wait):
            try:
                t.go('sync')
                self.assertTrue(entered.wait(15))
                current=t.hub.current
                self.assertEqual(t.go('fleet',status='running')['items'][0]['job'],current)
                t.go('sync')
                later=t.last()['id']
                if later!=current:
                    t.go('cancel',id=later)
                self.assertEqual(t.hub.current,current)
                self.assertFalse(t.hub.stop.is_set())
                self.assertEqual(t.go('fleet',status='running')['total'],1,
                                 'The fleet view lost the active job after cancellation of a newer request.')
            finally:
                release.set()
                t.wait()
if __name__=='__main__':unittest.main(verbosity=2)

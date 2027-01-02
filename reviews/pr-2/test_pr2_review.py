"""Run against a disposable checkout via PYTHONPATH=.../Layer1. Adapted to the 55e6145 cleanup interface."""
import unittest
import threading
import time
from unittest.mock import patch
from types import SimpleNamespace
import source_lookup
import team
import test_hub_worker as workers
import test_source_bytes as inputs

class SourceReview(unittest.TestCase):
    def check_identifier(self, byte):
        assert inputs.polyglot.ROSLYN.is_file()
        for file, raw in inputs.Cards().both(b'', b'SELECT * FROM MES.LOT'+byte+b'HIST'):
            with self.subTest(file=file):
                doc=inputs.build({file:raw})
                names=[name for _,name in inputs.tables(doc)]
                self.assertIn('NEXT_T',names)
                self.assertNotIn('MES.LOT',names,'A damaged identifier produced a shortened data link')
    def test_nul(self):
        self.check_identifier(b'\x00')
    def test_record_separator(self):
        self.check_identifier(b'\x1c')
    def test_unknown_byte_control(self):
        self.check_identifier(b'\xff')

class QueueReview(unittest.TestCase):
    def setUp(self):
        self.t=t=workers.Worker()
        self.addCleanup(t.doCleanups)
        t.setUp()
        t.commit(workers.SQL.replace('BOOKS','BOOKS_NEW').encode())

    def test_last_batch(self):
        t=self.t
        # Extend the existing scheduling gap after the last copy transaction.
        ready,release=threading.Event(),threading.Event()
        original=source_lookup.take
        last=threading.Event()
        def take(db,after):
            at=original(db,after)
            if at is None:last.set()
            return at
        def sleep(seconds):
            if last.is_set() and threading.current_thread() is not threading.main_thread():
                ready.set()
                release.wait(10)
            time.sleep(seconds)
        with patch.object(team,'time',SimpleNamespace(time=time.time,sleep=sleep)), patch.object(source_lookup,'take',take):
            t.go('sync')
            try:
                self.assertTrue(ready.wait(30))
                self.assertEqual(t.go('state')['snap'],t.first['snap'])
                t.go('cancel',id=t.hub.current)
            finally:
                release.set()
                t.wait()
        self.assertEqual((t.last()['status'],t.go('state')['snap']),('cancelled',t.first['snap']))

    def test_running_index_visible(self):
        t=self.t
        entered,release=threading.Event(),threading.Event()
        def hold(*args):
            entered.set()
            release.wait(30)
            raise team.hub_worker.Cancelled()
        with patch.object(team.hub_worker,'run',hold):
            t.go('sync')
            self.assertTrue(entered.wait(10))
            current=t.hub.current
            try:
                for _ in range(30):t.go('sync')
                queue=t.go('state')['queue']
                self.assertIn(current,[j['id'] for j in queue])
            finally:
                with t.hub.db() as db:
                    db.execute("update queue set status='cancelled' where status='queued'")
                release.set()
                t.wait()

    def test_post_commit_cleanup(self):
        t=self.t
        real=team.tempfile.TemporaryDirectory
        class CleanupFailure(real):
            def cleanup(self):
                super().cleanup()
                raise OSError('test cleanup failure')
        with patch.object(team,'tempfile',SimpleNamespace(TemporaryDirectory=CleanupFailure)):
            t.go('sync')
            t.wait()
        changed=t.go('state')['snap']!=t.first['snap']
        self.assertEqual(changed,t.last()['status']=='done',t.last())

if __name__=='__main__':unittest.main(verbosity=2)

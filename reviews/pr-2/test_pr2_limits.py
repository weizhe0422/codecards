"""Additional budget and attribution checks for CodeCards PR 2."""
import os
from pathlib import Path
import threading
import unittest
from unittest.mock import patch
import test_hub_worker as workers
import team, hub_worker

class SmallContainer(unittest.TestCase):
    def test_default_budget(self):
        for memory in (256,512,640,8192):
            with self.subTest(cgroup_MiB=memory),patch.dict(os.environ,{},clear=True),patch.object(
                os,'sysconf',side_effect=lambda k:1<<20 if k=='SC_PAGE_SIZE' else 8192
            ),patch.object(Path,'read_text',lambda path: '0::/' if str(path)=='/proc/self/cgroup' else str(memory<<20)):
                # This assertion covers implementations that return a numeric allowance.
                self.assertLessEqual(hub_worker.allowance(),memory*3//4)

class Audit(unittest.TestCase):
    def test_cancel_attribution(self):
        t=workers.Worker()
        self.addCleanup(t.doCleanups)
        t.setUp()
        with t.hub.db() as db:
            other=db.execute("insert into systems(name,site,repo,branch) values('Other','S',?,'main')",(str(t.repo),)).lastrowid
        entered,release=threading.Event(),threading.Event()
        def hold(*args):
            entered.set()
            release.wait(30)
            raise hub_worker.Cancelled()
        with patch.object(team.hub_worker,'run',hold):
            try:
                t.go('schedule',ids=[t.sid,other])
                self.assertTrue(entered.wait(20))
                job=t.last()
                self.assertEqual(job['sid'],other)
                # Like hub/ui.js, send the selected system and the clicked queue id.
                t.go('cancel',id=job['id'])
                with t.hub.db() as db:
                    sid=db.execute("select sid from audit where action=? order by id desc limit 1",(f"cancel #{job['id']}",)).fetchone()[0]
                    self.assertEqual(sid,other)
            finally:
                release.set()
                t.wait()

if __name__=='__main__':unittest.main(verbosity=2)

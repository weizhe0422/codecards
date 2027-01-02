"""Replay a temporary DB snapshot at two interruption points, without killing a service."""
from pathlib import Path
from unittest.mock import patch
import sqlite3
import threading
import test_hub_worker as fixtures
import team


def scenario(cancel):
    test = fixtures.Worker()
    try:
        test.setUp()
        test.commit(fixtures.SQL.replace("BOOKS", "BOOKS_NEW").encode())
        entered = threading.Event()
        release = threading.Event()
        old = test.hub.index

        def pause(sid):
            if not cancel:
                old(sid)
            entered.set()
            if not release.wait(30):
                raise TimeoutError
            if cancel:
                raise team.hub_worker.Cancelled()

        image = test.root / 'interrupted.db'
        with patch.object(test.hub, 'index', pause):
            try:
                test.go('sync')
                assert entered.wait(30)
                if cancel:
                    print('cancel accepted', test.go('cancel', id=test.hub.current))
                print('at interruption', test.last()['status'], test.go('state')['snap'])
                with test.hub.db() as db:
                    copy = sqlite3.connect(image)
                    db.backup(copy)
                    copy.close()
            finally:
                release.set()
                test.wait()

        # Only this fixture's private temporary DB is restored.
        copy = sqlite3.connect(image)
        with test.hub.db() as db:
            copy.backup(db)
        copy.close()
        restarted = team.Hub(test.hub.manager, test.hub.desk)
        fixtures.until(lambda: not restarted.running, 60)
        with restarted.db() as db:
            snaps = db.execute('select id,rev from snapshots order by id').fetchall()
        print('after restart', test.last(restarted)['status'], 'attempts', test.last(restarted)['attempts'],
              'snapshot count', len(snaps), 'distinct commits', len(set(r['rev'] for r in snaps)))
    finally:
        test.doCleanups()


if __name__ == '__main__':
    print('Case 1. Service interruption immediately after accepted cancellation')
    scenario(True)
    print('Case 2. Service interruption immediately after snapshot commit')
    scenario(False)

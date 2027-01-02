"""However large a system is, the service stays up. Its index can be stopped, and never starts over by itself forever."""
import http.client, json, os, signal, sqlite3, subprocess, sys, tempfile, textwrap, threading, time, unittest, zipfile, zlib
from pathlib import Path
from unittest.mock import Mock, patch
import app, atlas, build_cards, card_contract, compare, hub_index, hub_worker, jobs, source_lookup, source_view, team

SQL = """create or replace procedure Reserve as
begin
  update BOOKS set status = 1; -- %s
end;
/
"""
# Stands in for the real worker: starts a parser of its own, then does what the test asks for, and never comes back.
STUB = """
import json, subprocess, sys, time
from pathlib import Path
def main():
    job = json.loads(sys.stdin.buffer.readline())
    other = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])
    Path('report.jsonl').write_text('{"step": "begin"}\\n{"step": "forever"}\\n')
    %s
    Path('others').write_text(str(other.pid))
    time.sleep(300)
"""


def alive(pid):
    try:
        os.kill(pid, 0)
        return Path('/proc', str(pid), 'stat').read_text().rsplit(')', 1)[1].split()[0] != 'Z' if Path('/proc/self/stat').is_file() else True
    except OSError:
        return False


def until(ready, seconds=20):
    for _ in range(int(seconds*50)):
        found = ready()
        if found:
            return found
        time.sleep(.02)
    raise AssertionError('Nothing happened')


@unittest.skipIf(os.name == 'nt', 'Process groups')
class Worker(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root/'repo'
        self.repo.mkdir()
        jobs.git(self.repo, 'init', '-q')
        jobs.git(self.repo, 'symbolic-ref', 'HEAD', 'refs/heads/main')
        self.commit(SQL.encode())
        self.server = app.start_server(self.root/'runs', private=True)
        self.addCleanup(self.server.server_close)
        self.hub = self.server.hub
        self.sid = 0
        self.sid = self.go('register', name='Catalog', site='Demo', branch='main', repo=str(self.repo))['sid']
        self.addCleanup(self.finish)
        self.wait()
        self.first = self.go('state')

    def commit(self, raw):
        (self.repo/'Reserve.sql').write_bytes(raw)
        jobs.git(self.repo, 'add', '.')
        jobs.git(self.repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.org', '-c', 'commit.gpgSign=false', 'commit', '-qm', 'fixture')

    def go(self, action, cookie=None, **values):
        return self.hub.dispatch(dict(dict(action=action, sid=self.sid), **values), cookie is None, cookie or '')

    def wait(self):
        until(lambda: not self.hub.running, 60)

    def finish(self):
        self.hub.stop.set()         # a test that failed can have left the stub behind
        self.wait()

    def last(self, hub=None):
        with (hub or self.hub).db() as db:
            return dict(db.execute('select * from queue order by id desc limit 1').fetchone())

    def stub(self, does='pass'):
        """Start an index that never ends. Return the processes that belong to it."""
        home = self.root/f'stub{time.monotonic_ns()}'
        home.mkdir()
        (home/'hub_worker.py').write_text(STUB % does)
        started = []
        real = subprocess.Popen
        def popen(*args, **kwargs):
            started.append(real(*args, **kwargs))
            return started[-1]
        with patch.object(hub_worker, 'HOME', home), patch.object(hub_worker.subprocess, 'Popen', popen):
            self.go('sync')
            others = until(lambda: next(iter(self.hub.bench.glob('*/others')), None) or not self.hub.running)
        return [started[0].pid]+([int(until(others.read_text))] if others is not True else [])

    def unharmed(self):
        """The version from before is still there, the service answers, and the next index works."""
        self.assertEqual(self.go('state')['snap'], self.first['snap'])
        self.assertFalse(list(self.hub.bench.iterdir()))
        self.go('sync')
        self.wait()
        self.assertEqual(self.last()['status'], 'done')
        self.assertEqual(self.go('state')['total'], self.first['total'])

    def test_the_service_itself_analyses_nothing(self):
        """An index, a Studio analysis and a comparison of two versions each happen in a process of their own."""
        jobs.git(self.repo, 'tag', 'base')
        self.commit(SQL.replace('BOOKS', 'SHELVES').encode()+b'-- \xfa\x40\n')
        inside = dict(side_effect=AssertionError('in the service'))
        with patch.object(build_cards, 'compile_cards', **inside), patch.object(hub_index, 'scan', **inside), patch.object(compare, 'changes', **inside):
            self.go('sync')
            self.wait()
            self.assertEqual(self.last()['status'], 'done')
            manager, comparisons = self.server.manager, self.server.comparisons
            job = manager.start(dict(repo=str(self.repo), branch='main', parsers=['builtin'], languages='auto'))
            until(lambda: not manager.active, 60)
            self.assertEqual(manager.items[job]['state'], 'done', manager.items[job])
            job = comparisons.start(dict(repo=str(self.repo), base='base', baseType='tag', target='main', targetType='branch'))
            until(lambda: not manager.active, 60)
            self.assertEqual((comparisons.items[job]['state'], comparisons.items[job]['changes']), ('done', 2))
        with zipfile.ZipFile(comparisons.report(job)) as z:
            report = json.loads(z.read('report.json'))
        self.assertEqual({c['name']: [name for _, name in c['deps']] for c in report['changes']}, {'RESERVE': ['BOOKS', 'SHELVES'], 'Reserve.sql': []})
        self.assertIn('目標版 有 1 筆解析缺口，請查驗來源。', report['notes'])
        self.assertEqual([c['name'] for c in self.go('state', q='SHELVES', kind='DATA')['cards']], ['SHELVES'])

    def test_a_comparison_that_fails(self):
        jobs.git(self.repo, 'tag', 'base')
        comparisons = self.server.comparisons
        with patch.object(compare, 'apart', return_value=subprocess.CompletedProcess([], -9)):
            job = comparisons.start(dict(repo=str(self.repo), base='base', baseType='tag', target='main', targetType='branch'))
            until(lambda: not self.server.manager.active, 60)
        row = comparisons.items[job]
        self.assertEqual((row['state'], row['work']), ('failed', 'cleaned'))
        self.assertIn('主機記憶體', row['note'])
        self.assertFalse((comparisons.folder(job)/'result.zip').exists())

    def test_cancel_a_running_index(self):
        pids = self.stub()
        job = until(lambda: self.last()['detail'] == 'forever' and self.last())
        self.assertEqual(job['status'], 'running')
        self.assertTrue(all(map(alive, pids)))
        began = time.monotonic()
        self.assertTrue(self.go('state')['busy'])
        self.go('cancel', id=job['id'])
        self.wait()
        self.assertLess(time.monotonic()-began, 5)
        until(lambda: not any(map(alive, pids)))
        self.assertEqual((self.last()['status'], self.last()['detail']), ('cancelled', '已取消，保留前次版本。'))
        with self.assertRaises(ValueError):
            self.go('cancel', id=job['id'])
        self.unharmed()

    def overview(self, hub=None, **filters):
        """What the overview tells about the system: a job, its state, and the job that waits behind it."""
        page = (hub or self.hub).dispatch(dict(action='fleet', **filters), True)
        return [(x['job'], x['status'], x['waiting']) for x in page['items'] if x['id'] == self.sid]

    def test_the_same_system_twice(self):
        """The overview shows what runs and names what waits, whichever was asked for last. From the second review of PR #2."""
        self.stub()
        running = self.last()['id']
        self.assertEqual(self.overview(), [(running, 'running', None)])
        waiting = self.go('sync')
        self.assertEqual(waiting, dict(job=running+1, added=True))
        self.assertEqual(self.go('sync'), dict(waiting, added=False))       # it has not started, so it serves both
        for status in ('', 'running', 'queued'):
            self.assertEqual(self.overview(status=status), [(running, 'running', waiting['job'])], status)
        self.go('cancel', id=waiting['job'])
        self.assertEqual(self.last()['status'], 'cancelled')
        self.assertEqual(self.overview(status='running'), [(running, 'running', None)])
        self.assertEqual(self.go('fleet')['counts']['running'], 1)
        self.assertEqual((self.hub.current, self.hub.stop.is_set()), (running, False))
        self.go('cancel', id=running)
        self.wait()
        self.assertEqual(self.overview(status='cancelled'), [(running, 'cancelled', None)])
        self.unharmed()
        self.assertEqual(self.overview(), [(self.last()['id'], 'done', None)])

    def test_a_request_withdrawn_before_it_started(self):
        """It says nothing about the system. The overview keeps what the last index came to."""
        done = self.last()['id']
        with patch.object(self.hub, 'wake'):
            job = self.go('sync')['job']
            self.assertEqual(self.overview(), [(job, 'queued', None)])
            self.go('cancel', id=job)
        self.assertEqual(self.overview(), [(done, 'done', None)])

    def test_the_overview_prefers_what_is_going_on(self):
        for states, shown, waiting in ((('running', 'queued', 'failed'), 0, 1), (('queued', 'failed', 'cancelled'), 0, None), (('failed', 'done'), 1, None), (('failed', 'cancelled'), 0, None)):
            with self.hub.db() as db:
                ids = [db.execute('insert into queue(sid,status,created) values(?,?,?)', (self.sid, x, jobs.now())).lastrowid for x in states]
            self.assertEqual(self.overview(), [(ids[shown], states[shown], waiting and ids[waiting])], states)
            with self.hub.db() as db:
                db.execute('delete from queue where id>=?', (ids[0],))

    def test_a_commit_that_arrives_during_an_index(self):
        """The index that runs has read the commit before. Every push from then on is served by one more index."""
        token = self.go('hook')['secret']
        def push(delivery):
            self.hub.webhook(self.sid, token, 'Push Hook', delivery, dict(ref='refs/heads/main', checkout_sha='1'*40))
        entered, release, store = threading.Event(), threading.Event(), self.hub.store
        self.addCleanup(release.set)
        def slow(*args):
            entered.set()
            release.wait(60)
            store(*args)
        with patch.object(self.hub, 'store', slow):
            self.go('sync')
            self.assertTrue(entered.wait(60))
            self.commit((SQL.replace('BOOKS', 'SHELVES') % 'second').encode())
            for delivery in ('first', 'second', 'second'):
                push(delivery)
            self.assertEqual(self.go('state')['waiting'], 1)
            release.set()
            self.wait()
        self.assertEqual((self.last()['status'], self.versions()), ('done', 3))
        self.assertEqual([c['name'] for c in self.go('state', kind='DATA')['cards']], ['SHELVES'])
        for delivery in ('first', 'second'):        # GitLab sends one again
            push(delivery)
        self.assertEqual((self.hub.running, self.versions()), (False, 3))

    def test_a_rule_that_changes_during_an_index(self):
        self.stub()
        running = self.last()['id']
        for kind in ('ERROR', 'DATA'):
            self.go('rule', name='NotifyFail', kind=kind)
        self.assertEqual(self.overview(), [(running, 'running', running+1)])
        self.go('cancel', id=running)
        self.wait()
        self.assertEqual(self.overview(), [(running+1, 'done', None)])

    def test_a_restart_with_several_requests_of_one_system(self):
        with self.hub.db() as db:
            other = db.execute("insert into systems(name,site,repo,branch) values('Other','Demo',?,'main')", (str(self.repo),)).lastrowid
            for sid, status, attempts in ((self.sid, 'running', 1), (self.sid, 'queued', 0), (self.sid, 'queued', 0), (other, 'queued', 0)):
                job = db.execute('insert into queue(sid,status,created,attempts) values(?,?,?,?)', (sid, status, jobs.now(), attempts)).lastrowid
        again = team.Hub(self.hub.manager, self.hub.desk)
        until(lambda: not again.running, 60)
        with again.db() as db:
            self.assertEqual([tuple(x) for x in db.execute('select id,status,attempts from queue where id>? order by id', (job-4,))],
                             [(job-3, 'done', 2), (job-2, 'cancelled', 0), (job-1, 'cancelled', 0), (job, 'done', 1)])
        self.assertEqual((self.versions(), self.overview(again)), (3, [(job-3, 'done', None)]))

    def test_who_may_cancel(self):
        self.stub()
        job = self.last()['id']
        for role, allowed in (('reader', False), ('reviewer', False), ('editor', True)):
            key = self.go('user', name=role, role=role)['secret']
            cookie = self.hub.dispatch(dict(action='login', name=role, secret=key))['cookie']
            if allowed:
                self.go('cancel', cookie, id=job)
            else:
                with self.assertRaises(PermissionError):
                    self.go('cancel', cookie, id=job)
        self.wait()
        self.assertEqual(self.last()['status'], 'cancelled')

    def test_a_system_that_needs_too_much_memory(self):
        with patch.object(hub_worker, 'allowance', return_value=300):
            pids = self.stub('hold = bytearray(b"x")*(420 << 20)')
            self.wait()
        until(lambda: not any(map(alive, pids)))
        self.assertEqual(self.last()['status'], 'failed')
        self.assertIn('記憶體超過上限 0.3 GB', self.last()['detail'])

    def test_a_host_with_too_little_memory_does_not_start(self):
        self.commit((SQL % 'second').encode())
        with patch.object(hub_worker, 'allowance', return_value=192):
            self.go('sync')
            self.wait()
        self.assertEqual(self.last()['status'], 'failed')
        self.assertIn('至少需要 256 MB', self.last()['detail'])
        self.unharmed()

    def test_an_index_that_never_ends(self):
        with patch.object(hub_worker, 'HOURS', 1/3600):
            pids = self.stub()
            self.wait()
        until(lambda: not any(map(alive, pids)))
        self.assertEqual(self.last()['status'], 'failed')
        self.assertIn('小時，已停止', self.last()['detail'])

    def test_the_host_ends_the_worker(self):
        pids = self.stub()
        os.kill(pids[0], signal.SIGKILL)
        self.wait()
        until(lambda: not any(map(alive, pids)))
        self.assertEqual(self.last()['status'], 'failed')
        self.assertIn('索引程序被系統終止', self.last()['detail'])
        self.unharmed()

    def test_the_service_ends(self):
        """Nobody is left to take the result, so the worker and its parsers end as well."""
        home, work = self.root/'stub', self.root/'work'
        home.mkdir()
        work.mkdir()
        (home/'hub_worker.py').write_text(STUB % f"""import importlib.util, os, threading
    sys.path.insert(0, {str(jobs.HOME)!r})
    spec = importlib.util.spec_from_file_location('real', {str(jobs.HOME/'hub_worker.py')!r})
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    threading.Thread(target=real.follow, daemon=True).start()
    Path('own').write_text(str(os.getpid()))""")
        service = subprocess.Popen([sys.executable, '-c', textwrap.dedent(f"""
            import sys, threading
            from pathlib import Path
            sys.path.insert(0, {str(jobs.HOME)!r})
            import hub_worker
            hub_worker.HOME = Path({str(home)!r})
            hub_worker.run({{}}, {str(work)!r}, threading.Event(), print)
            """)], stdout=subprocess.DEVNULL)
        others = until(lambda: (work/'others').is_file() and (work/'others').read_text())
        pids = [int((work/'own').read_text()), int(others)]
        self.assertTrue(all(map(alive, pids)))
        service.kill()
        service.wait()
        until(lambda: not any(map(alive, pids)))

    def test_the_end_cannot_be_written(self):
        """The disk is full, for example. The queue goes on with the next request, and a person can close what is left."""
        full = sqlite3.OperationalError('database or disk is full')
        def index(sid):
            self.hub.db = Mock(side_effect=full)
            raise full
        with patch.object(threading, 'excepthook') as hook, patch.object(self.hub, 'index', index):
            self.go('sync')
            until(lambda: hook.called)
        del self.hub.db
        job = self.last()
        self.assertEqual((job['status'], self.hub.running), ('running', False))
        self.go('cancel', id=job['id'])
        self.assertEqual(self.last()['status'], 'cancelled')
        self.unharmed()

    def test_what_is_left_of_a_full_disk_does_not_look_busy(self):
        with self.hub.db() as db:
            db.execute("insert into queue(sid,status,created,attempts) values(?,'running',?,1)", (self.sid, jobs.now()))
        left = self.last()['id']
        self.unharmed()
        self.assertEqual(self.overview(), [(left+1, 'done', None)])
        with self.hub.db() as db:
            self.assertEqual(db.execute('select status from queue where id=?', (left,)).fetchone()[0], 'failed')

    def late(self, does):
        """Do something at the moment when everything is copied and no version has been added yet."""
        real = source_lookup.take
        def take(db, at):
            after = real(db, at)
            if after is None:
                does(db)
            return after
        self.commit((SQL % 'second').encode())
        with patch.object(source_lookup, 'take', take):
            self.go('sync')
            self.wait()

    def versions(self):
        with self.hub.db() as db:
            return db.execute('select count(*) from snapshots').fetchone()[0]

    def test_cancel_just_before_the_version_is_added(self):
        def cancel(db):
            db.commit()
            self.go('cancel', id=self.hub.current)
        self.late(cancel)
        self.assertEqual((self.last()['status'], self.versions()), ('cancelled', 1))

    def test_a_cancelled_index_never_starts_again(self):
        with self.hub.db() as db:
            db.execute("insert into queue(sid,status,created,attempts,cancel) values(?,'running',?,1,1)", (self.sid, jobs.now()))
        again = team.Hub(self.hub.manager, self.hub.desk)
        self.assertFalse(again.running)
        self.assertEqual((self.last(again)['status'], self.versions()), ('cancelled', 1))

    def test_a_scratch_folder_that_stays_is_only_a_warning(self):
        class Stays(tempfile.TemporaryDirectory):
            def cleanup(self):
                super().cleanup()
                raise OSError('busy')
        self.commit((SQL % 'second').encode())
        with patch.object(team.tempfile, 'TemporaryDirectory', Stays), self.assertLogs(level='WARNING'):
            self.go('sync')
            self.wait()
        self.assertEqual((self.last()['status'], self.versions()), ('done', 2))

    def test_a_version_and_its_job_are_written_together(self):
        """Neither is there without the other, wherever the service stops."""
        self.commit((SQL % 'second').encode())
        with patch.object(source_lookup, 'settle', side_effect=OSError('disk')):
            self.go('sync')
            self.wait()
        self.assertEqual((self.last()['status'], self.versions()), ('failed', 1))

    def test_a_service_that_ends_right_after_a_version_was_added(self):
        """The version is there, so a restart must not index the same commit again."""
        class Ends(tempfile.TemporaryDirectory):
            def cleanup(self):
                super().cleanup()
                raise SystemExit
        self.commit((SQL % 'second').encode())
        with patch.object(team.tempfile, 'TemporaryDirectory', Ends):
            self.go('sync')
            self.wait()
        again = team.Hub(self.hub.manager, self.hub.desk)
        self.assertFalse(again.running)
        self.assertEqual((self.last(again)['status'], self.versions()), ('done', 2))

    def test_what_runs_is_always_listed(self):
        self.stub()
        running = self.last()['id']
        with self.hub.db() as db:
            for n in range(40):
                sid = db.execute("insert into systems(name,site,repo,branch) values(?,'Demo',?,'main')", (f'S{n}', str(self.repo))).lastrowid
                self.hub.enqueue(db, sid)
        state = self.go('state')
        self.assertEqual((state['queue'][0]['id'], state['queue'][0]['status'], state['waiting']), (running, 'running', 40))
        self.assertEqual(self.go('fleet', status='running')['items'][0]['job'], running)
        self.go('cancel', id=running)
        with self.hub.db() as db:
            noted = dict(db.execute('select action,sid from audit order by id desc limit 1').fetchone())
            db.execute("update queue set status='cancelled' where status='queued'")
        self.assertEqual(noted, {'action': f'cancel #{running}', 'sid': 1})

    def test_restart_tries_once_more_and_then_gives_up(self):
        with self.hub.db() as db:
            db.execute("insert into queue(sid,status,created,attempts) values(?,'running',?,1)", (self.sid, jobs.now()))
        (self.hub.bench/'left').mkdir()
        (self.hub.bench/'left'/'Reserve.sql').write_text('copy of the source')
        again = team.Hub(self.hub.manager, self.hub.desk)
        until(lambda: not again.running, 60)
        self.assertEqual((self.last(again)['status'], self.last(again)['attempts']), ('done', 2))
        self.assertFalse(list(again.bench.iterdir()))
        with again.db() as db:
            db.execute("insert into queue(sid,status,created,attempts) values(?,'running',?,2)", (self.sid, jobs.now()))
        third = team.Hub(self.hub.manager, self.hub.desk)
        self.assertFalse(third.running)
        self.assertEqual((self.last(third)['status'], self.last(third)['detail']), ('failed', team.INTERRUPTED))

    def test_workspace_from_before(self):
        """Its queue does not count how often an index has started."""
        old = self.root/'old'
        manager = jobs.Manager(old)
        db = sqlite3.connect(old/'team.sqlite')
        db.executescript(team.SCHEMA)
        db.execute("insert into systems(name,site,repo,branch) values('Catalog','Demo',?,'main')", (str(self.repo),))
        db.execute("insert into queue(sid,status,created) values(1,'running','2026')")
        db.commit()
        db.close()
        hub = team.Hub(manager, self.hub.desk)
        until(lambda: not hub.running, 60)
        self.assertEqual((self.last(hub)['status'], self.last(hub)['attempts']), ('done', 1))

    def test_messages_of_the_worker(self):
        for raw, name, message in ((b'x', 'Reserve.txt', '找不到支援的原始碼'), (b'-'*(8*1024*1024+1), 'Big.sql', '單檔超過 8 MiB')):
            (self.repo/'Reserve.sql').unlink(missing_ok=True)
            (self.repo/name).write_bytes(raw)
            jobs.git(self.repo, 'add', '-A')
            jobs.git(self.repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.org', '-c', 'commit.gpgSign=false', 'commit', '-qm', 'fixture')
            self.go('sync')
            self.wait()
            self.assertEqual(self.last()['status'], 'failed')
            self.assertIn(message, self.last()['detail'])
        self.assertEqual(self.go('state')['snap'], self.first['snap'])

    def test_a_damaged_file_is_indexed_and_found(self):
        self.commit((SQL % '客戶').encode('cp950')+b'-- \xfa\x40\n')
        self.go('sync')
        self.wait()
        state = self.go('state', q='BOOKS')
        self.assertIn(('DATA', 'BOOKS'), [(c['kind'], c['name']) for c in state['cards']])
        self.assertTrue(any(m['line'] == 6 and '造字或無法辨識' in m['reason'] for m in state['missing']))
        self.assertEqual([x['line'] for x in self.go('state', q='客戶')['sourceMatches']['items']], [3])
        self.assertEqual([x['line'] for x in self.go('state', q='\ue000')['sourceMatches']['items']], [6])
        # Coverage is counted on the same text.
        self.assertEqual(json.loads(self.query('select body from cache order by rowid desc limit 1'))['source_text'], SQL % '客戶'+'-- \ue000\n')

    def test_an_unchanged_file_is_stored_once(self):
        count = lambda: [self.query(f'select count(*) from {t}') for t in ('source_blob', 'cache', 'source_path', 'snapshots')]
        before = count()
        self.go('sync')
        self.wait()
        self.assertEqual(count(), [before[0], before[1], before[2]*2, before[3]+1])
        self.assertEqual((self.go('state')['reused'], self.go('state')['changes']), (1, 0))

    def query(self, sql):
        with self.hub.db() as db:
            return db.execute(sql).fetchone()[0]

    def test_result_moves_in_small_steps(self):
        """With a step of one byte every text and every file is a step of its own. Nothing is lost or stored twice."""
        for n in range(5):
            (self.repo/f'P{n}.sql').write_text(SQL.replace('Reserve', f'P{n}').replace('BOOKS', f'T{n}'))
        self.commit(SQL.encode())
        steps = []
        def small(copy):
            def one(db, after):
                steps.append(after)
                if len(steps) == 3 and not cancelled:       # the worker is done, its result is on the way
                    cancelled.append(self.hub.cancel(db, self.hub.current))
                return copy(db, after, 0)
            return one
        cancelled = []
        with patch.object(team, 'take', small(team.take)), patch.object(source_lookup, 'take', small(source_lookup.take)):
            self.go('sync')
            self.wait()
            self.assertEqual((self.last()['status'], len(steps)), ('cancelled', 3))
            self.assertEqual(self.go('state')['snap'], self.first['snap'])
            steps.clear()
            self.go('sync')
            self.wait()
        self.assertEqual(self.last()['status'], 'done')
        self.assertGreaterEqual(len(steps), 12)
        self.assertEqual([self.go('state', q=f'T{n}', kind='DATA')['total'] for n in range(5)], [1]*5)
        self.assertEqual([self.go('source_page', snap=self.go('state')['snap'], q=f'update T{n}')['items'][0]['file'] for n in range(5)], [f'P{n}.sql' for n in range(5)])

    def test_graph_goes_out_as_it_is_stored(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        want = self.go('knowledge', snap=self.first['snap'])
        self.assertTrue(want['nodes'])
        for accept, packed in (('gzip, deflate, br', 'deflate'), ('identity', None)):
            con = http.client.HTTPConnection(self.server.authority, timeout=5)
            con.request('POST', '/api/hub', json.dumps(dict(action='knowledge', sid=self.sid, snap=self.first['snap'])), headers={
                'Content-Type': 'application/json', 'X-Hub-Token': self.hub.csrf, 'Accept-Encoding': accept,
                'Cookie': f'{self.server.cookie_name}={self.server.session}'})
            answer = con.getresponse()
            body = answer.read()
            con.close()
            self.assertEqual((answer.status, answer.getheader('Content-Encoding')), (200, packed))
            self.assertEqual(json.loads(zlib.decompress(body) if packed else body), want)

    def test_allowance(self):
        for mb, want in ((65536, 49152), (8192, 6144), (4096, 2560), (2048, 512), (1024, 512), (640, 480), (512, 384), (256, 192)):
            with patch.object(os, 'sysconf', side_effect=lambda name: 1 << 20 if name == 'SC_PAGE_SIZE' else mb), patch.object(Path, 'read_text', side_effect=OSError):
                self.assertEqual(hub_worker.allowance(), want)
        with patch.dict(os.environ, CODECARDS_INDEX_MEMORY_MB='3000'):
            self.assertEqual(hub_worker.allowance(), 3000)
        self.assertGreater(hub_worker.used(os.getpgrp()), 5)


class Steps(unittest.TestCase):
    def test_all_cards_of_the_last_version(self):
        db = sqlite3.connect(':memory:')
        db.executescript(team.SCHEMA)
        want = {f'{n:04}': dict(fp=str(n), name=f'N{n}', file='a.sql', line=n) for n in range(1201)}
        db.executemany('insert into cards values(7,?,?,?)', ((uid, c['fp'], json.dumps(dict(c, text='-'))) for uid, c in want.items()))
        db.execute("insert into cards values(8,'other','','{}')")
        self.assertEqual(dict(hub_worker.earlier(db, 7)), want)


class Results(unittest.TestCase):
    """Files of a Studio result that are larger than what the service can hold as objects."""
    def analyse(self, name, text):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)/'repo'
        repo.mkdir()
        (repo/name).write_text(text)
        jobs.git(repo, 'init', '-q')
        jobs.git(repo, 'symbolic-ref', 'HEAD', 'refs/heads/main')
        jobs.git(repo, 'add', '.')
        jobs.git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.org', '-c', 'commit.gpgSign=false', 'commit', '-qm', 'fixture')
        manager = jobs.Manager(Path(tmp.name)/'runs')
        job = manager.start(dict(repo=str(repo), branch='main', parsers=['builtin'], languages='auto', cards_only=True))
        until(lambda: not manager.active, 60)
        return manager.items[job], manager.folder(job)

    def test_packing_happens_outside_the_service(self):
        steps, real = [], jobs.apart
        def apart(w, step, *args):
            steps.append(step)
            return real(w, step, *args)
        with patch.object(jobs, 'apart', apart), patch.object(atlas, 'add', side_effect=AssertionError), patch.object(jobs.parser_report, 'comparison', side_effect=AssertionError):
            job, folder = self.analyse('Reserve.sql', SQL)
        self.assertEqual((steps, job['state'], job['work'], job['counts']['CODE']), (['jobs.build', 'jobs.finish'], 'done', 'cleaned', 1))
        with zipfile.ZipFile(folder/'result.zip') as z:
            self.assertIn(b'BOOKS', z.read('FlowMap.html'))
            self.assertEqual(z.read('Cards.html'), b''.join(source_view.parts(z.open, card_contract.viewer(source_view.CARDS, search=source_view.SEARCH))()))

    def test_packing_that_fails(self):
        real = jobs.apart
        with patch.object(jobs, 'apart', lambda w, step, *args: real(w, step, *args) if step == 'jobs.build' else subprocess.CompletedProcess([], 1, '', 'MemoryError')):
            job, folder = self.analyse('Reserve.sql', SQL)
        self.assertEqual((job['state'], job['work']), ('failed', 'cleaned'))
        self.assertIn('無法核對並保存結果', job['note'])
        self.assertFalse((folder/'result.zip').exists())

    def test_nothing_to_read(self):
        job, _ = self.analyse('README.txt', 'no source')
        self.assertEqual((job['state'], job['work'], job['note']), ('failed', 'cleaned', '分支沒有符合所選語言的原始碼。'))

    def test_page_gets_the_files_themselves(self):
        doc, search = (json.loads((jobs.HOME/'sample/layer1.json').read_bytes()), dict(files={'a.sql': '-- </script><b> 客戶 \u2028'}, knowledge={}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'r.zip'
            with zipfile.ZipFile(path, 'w') as z:
                z.writestr('layer1.json', json.dumps(doc, ensure_ascii=False, indent=2))
                z.writestr('SourceIndex.json', json.dumps(search, ensure_ascii=False))
            with zipfile.ZipFile(path) as z:
                html = card_contract.viewer(source_view.CARDS, search=source_view.search_in(z))
                page = b''.join(source_view.parts(z.open, html)()).decode()
        inside = lambda text, mark: json.loads(text.split(mark, 1)[1].split('>', 1)[1].split('</script>', 1)[0])
        whole = card_contract.viewer(doc, search=search)
        for mark in ('id="sourceIndex"', 'id="data"'):
            self.assertEqual(inside(page, mark), inside(whole, mark))
        self.assertNotIn(source_view.CARDS, page)
        self.assertNotIn('</script><b>', page)

    def test_every_page_shows_its_own_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = app.start_server(Path(tmp)/'runs', private=True)
            self.addCleanup(server.server_close)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
            job = '2'*32
            folder = server.manager.root/job
            folder.mkdir()
            with zipfile.ZipFile(folder/'result.zip', 'w') as z:
                for prefix, text in (('', 'of the first'), ('parsers/builtin/', 'of the second')):
                    z.writestr(prefix+'layer1.json', (jobs.HOME/'sample/layer1.json').read_bytes())
                    z.writestr(prefix+'SourceIndex.json', json.dumps(dict(files={'a.sql': text}, knowledge={})))
            server.manager.items[job] = dict(id=job, state='done', parsers=['tree', 'builtin'], branch='main', system='Two', fab='Demo', started='2000')
            for page, text, name in (('study', 'of the first', None), ('study/builtin', 'of the second', None), ('viewer', 'of the first', 'Cards.html'),
                                     ('map', 'of the first', None), ('map/builtin', 'of the second', None), ('map-html/builtin', 'of the second', 'FlowMap-22222222-builtin.html')):
                con = http.client.HTTPConnection(server.authority, timeout=5)
                con.request('GET', f'/api/{job}/{page}', headers={'Cookie': f'{server.cookie_name}={server.session}'})
                answer = con.getresponse()
                body = answer.read().decode()
                con.close()
                self.assertEqual((answer.status, answer.getheader('Content-Disposition')), (200, name and f'attachment; filename="{name}"'), page)
                self.assertEqual([x in body for x in ('of the first', 'of the second')], [text == 'of the first', text == 'of the second'], page)

    def test_result_from_before_the_text_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(Path(tmp)/'r.zip', 'w') as z:
                z.writestr('layer1.json', '{}')
                self.assertIsNone(source_view.search_in(z))

    def test_import_that_does_not_fit(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = app.start_server(Path(tmp)/'runs', private=True)
            self.addCleanup(server.server_close)
            job = '1'*32
            folder = server.manager.root/job
            folder.mkdir()
            with zipfile.ZipFile(folder/'result.zip', 'w', zipfile.ZIP_DEFLATED) as z:
                z.writestr('layer1.json', (jobs.HOME/'sample/layer1.json').read_bytes())
                z.writestr('SourceIndex.json', b' '*(60 << 20))
            server.manager.items[job] = dict(id=job, state='done', branch='main', system='Large', fab='Demo', started='2000')
            with patch.object(hub_worker, 'allowance', return_value=1000), self.assertRaisesRegex(ValueError, '登錄系統'):
                server.hub.dispatch(dict(action='import', job=job), True)
            self.assertEqual(server.hub.dispatch(dict(action='fleet'), True)['total'], 0)

    def test_parts_make_the_same_text(self):
        rows = [dict(id=str(n), text='客戶\n"<'*(n % 3)) for n in range(1201)]
        for value in (dict(nodes=rows, none=None, empty=[], deep=dict(a=[1, 2], b={})), {}, [], rows, 'x'):
            self.assertEqual(json.loads(zlib.decompress(source_lookup.pack(value))), value)
            for depth in range(4):
                self.assertEqual(''.join(source_lookup.pieces(value, depth)), json.dumps(value, ensure_ascii=False, separators=(',', ':')))
        graph = dict(nodes=rows, edges=[], summary=dict(types={}, links=3), version='6.0')
        self.assertEqual(''.join(build_cards.graph_text(graph)), build_cards.serialize(graph))


if __name__ == '__main__':
    unittest.main()

"""Queue-only stress test, using a gated worker and the ordinary Hub API."""
import threading
from unittest.mock import patch
import team
import test_hub_worker as fixtures
t=fixtures.Worker()
try:
    t.setUp()
    with t.hub.db() as db:
        db.executemany("insert into systems(name,site,repo,branch) values(?,?,?,'main')",[(f'S{i:04d}','Demo',str(t.repo)) for i in range(2,501)])
    entered=threading.Event()
    release=threading.Event()
    def pause(*args):
        entered.set()
        release.wait(45)
        raise team.hub_worker.Cancelled()
    with patch.object(team.hub_worker,'run',pause):
        try:
            print('scheduled',t.go('schedule',ids=list(range(1,501))))
            assert entered.wait(15)
            state=t.go('state')
            assert state['queue'][0]['status']=='running' and state['queue'][0]['id']==t.hub.current
            assert state['waiting']==499
            pages=[t.go('fleet',offset=i,status='queued') for i in range(0,499,25)]
            queued=[item for page in pages for item in page['items']]
            assert len(set(x['job'] for x in queued))==499
            target=queued[-1]
            print('active',t.hub.current,'waiting',state['waiting'],'visible across',len(pages),'pages',len(queued))
            t.go('cancel',id=target['job'])
            with t.hub.db() as db:
                print('last page cancel',target['job'],target['id'],'audit',tuple(db.execute('select action,sid from audit order by id desc limit 1').fetchone()))
            assert t.go('state')['waiting']==498
            t.go('sync')
            print('after duplicate sync, queue running',t.go('state')['queue'][0]['id'],'overview running count',t.go('fleet',status='running')['total'])
            last=t.go('fleet',filter='Catalog')['items'][0]
            assert last['job']==t.hub.current and last['waiting']==502 and last['status']=='running'
            print('overview shows',last['job'],last['status'])
            t.go('cancel',id=last['waiting'])
            assert t.go('fleet',filter='Catalog')['items'][0]['status']=='running' and not t.hub.stop.is_set()
            print('after cancelling the newer job, still running',t.go('state')['queue'][0]['id'],'overview shows',t.go('fleet',filter='Catalog')['items'][0]['status'])
            t.go('cancel',id=t.hub.current)
            assert t.hub.stop.is_set()
        finally:
            with t.hub.db() as db:db.execute("update queue set status='cancelled' where status='queued'")
            release.set()
            t.wait()
    with t.hub.db() as db:print('job 2 final status',db.execute('select status from queue where id=2').fetchone()[0])
finally:
    t.doCleanups()

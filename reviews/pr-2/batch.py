import threading
from unittest.mock import patch
import test_hub_worker as tw, team
t=tw.Worker();t.setUp()
try:
 with t.hub.db() as db:
  db.executemany("insert into systems(name,site,repo,branch) values(?,?,?,'main')",[(f'Other{i}','Site',str(t.repo)) for i in range(30)])
 entered=threading.Event();go=threading.Event()
 def hold(*args):
  entered.set();go.wait(20)
  raise team.hub_worker.Cancelled()
 with patch.object(team.hub_worker,'run',hold):
  print('scheduled',t.go('schedule',ids=list(range(1,32))))
  assert entered.wait(20)
  job=t.hub.current
  rows=t.go('state')['queue']
  print('running ID',job,'in list',job in [x['id'] for x in rows],'visible',len(rows),'first/last',rows[0]['id'],rows[-1]['id'])
  try:
   selected=t.sid
   target=next(x for x in rows if x['sid']==31)
   t.go('cancel',id=target['id'])
   with t.hub.db() as db:
    print('selected system',selected,'actual cancelled job',tuple(db.execute('select id,sid,status from queue where id=?',(target['id'],)).fetchone()),'audit action/system',tuple(db.execute('select action,sid from audit order by id desc limit 1').fetchone()))
  finally:
   with t.hub.db() as db:db.execute("update queue set status='cancelled' where status='queued'")
   go.set();t.wait()
finally:t.doCleanups()

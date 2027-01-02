from pathlib import Path
import tempfile,resource,os,time,sys,threading
from unittest.mock import patch
import app,jobs,hub_worker
def peak():
 return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024
with tempfile.TemporaryDirectory() as d:
 p=Path(d)/'repo';p.mkdir()
 jobs.git(p,'init','-q','-b','main')
 (p/'orig.pas').write_text('unit Orig;\ninterface\nimplementation\nprocedure Old;\nbegin\nend;\nend.')
 def commit():
  jobs.git(p,'add','.')
  jobs.git(p,'-c','user.name=Example','-c','user.email=test@example.org','commit','-qm','test')
 commit()
 with app.start_server(Path(d)/'runs',private=True) as srv:
  h=srv.hub
  def call(action,**kw):return h.dispatch(dict(action=action,**kw),True)
  def wait():
   while h.running:time.sleep(.05)
  sid=call('register',name='Example',site='Lab',branch='main',repo=str(p))['sid'];wait()
  print('initial snap',call('state',sid=sid)['snap'],'service MiB',peak())
  (p/'orig.pas').unlink()
  for i in range(100):
   src=f'unit Unit{i};\ninterface\nimplementation\n'
   for j in range(50):src+=f"procedure Read{i}_{j};\nvar\n  q: TQuery;\nbegin\n  q.SQL.Text := 'select id from TEST_{j}';\n  q.Open;\n  q.Close;\nend;\n"
   (p/f'U{i}.pas').write_text(src+'end.\n')
  commit()
  for mb in (256,1024):
   seen=[];orig=hub_worker.used;t=time.monotonic()
   def usage(pid):
    v=orig(pid);seen.append(v);return v
   with patch.dict(os.environ,CODECARDS_INDEX_MEMORY_MB=str(mb)),patch.object(hub_worker,'used',usage):
    call('sync',sid=sid);wait()
   result=call('state',sid=sid,summaryOnly=True)
   print('limit',mb,'seconds',round(time.monotonic()-t,2),'service peak MiB',peak(),'worker sampled MiB',max(seen or [0]),'snap',result.get('snap'),'cards',result.get('cards'),result['queue'][0])

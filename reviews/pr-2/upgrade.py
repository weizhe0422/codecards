"""Usage: python3 upgrade.py /path/to/old/Layer1 /path/to/new/Layer1"""
from pathlib import Path
import sys, os, subprocess, tempfile, json

def step():
    import app, jobs, time
    root=Path(sys.argv[2])
    mode=sys.argv[3]
    repo=root/'repo'
    if mode=='initial':
        repo.mkdir()
        jobs.git(repo,'init','-q','-b','main')
        (repo/'one.sql').write_text('create or replace procedure P_A as\nbegin\n delete from MES.LOT\x00HIST;\nend;\n/\n')
        (repo/'two.sql').write_text('create or replace procedure P_B as\nbegin\n delete from NEXT_T;\nend;\n/\n')
        jobs.git(repo,'add','.')
        jobs.git(repo,'-c','user.name=Test','-c','user.email=test@example.org','-c','commit.gpgSign=false','commit','-qm','sample')
    with app.start_server(root/'runs',private=True) as srv:
        hub=srv.hub
        if mode=='initial':
            hub.dispatch(dict(action='register',name='Test',site='Example',branch='main',repo=str(repo)),True)
        else:
            hub.dispatch(dict(action='sync',sid=1),True)
        start=time.monotonic()
        while hub.running and time.monotonic()-start<60:time.sleep(.05)
        with hub.db() as db:
            columns=[c[1] for c in db.execute('pragma table_info(queue)')]
            snaps=list(db.execute('select id,stats from snapshots order by id'))
            assert db.execute('select status from queue order by id desc limit 1').fetchone()[0]=='done'
            snap,stats=snaps[-1]
            targets=[v['name'] for (raw,) in db.execute('select body from cards where snap=?',(snap,)) if (v:=json.loads(raw))['kind']=='DATA']
            reuse=json.loads(stats)['reused']
            print(mode,'snap',snap,'total',len(snaps),'reused',reuse,'targets',targets,'queue columns',columns,flush=True)
            if mode!='initial':
                assert 'cancel' in columns and 'attempts' in columns
                assert targets==['NEXT_T']
                assert (len(snaps),reuse)==((2,0) if mode=='upgrade' else (3,2))
if sys.argv[1]=='--step':
    step()
else:
    with tempfile.TemporaryDirectory() as root:
        for mode,src in zip(['initial','upgrade','again'],[sys.argv[1],sys.argv[2],sys.argv[2]]):
            subprocess.run([sys.executable,'-B',__file__,'--step',root,mode],env=dict(os.environ,PYTHONPATH=str(Path(src).resolve())),check=True)

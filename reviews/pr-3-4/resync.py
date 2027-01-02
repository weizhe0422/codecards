"""python3 resync.py BASE/Layer1 BOTH/Layer1 ; requires Roslyn."""
from pathlib import Path
import sys, os, subprocess, tempfile, json

def step():
    import app, jobs, time, polyglot
    from test_form_sql import form, pas, a
    assert polyglot.ROSLYN.is_file()
    root=Path(sys.argv[2])
    mode=sys.argv[3]
    repo=root/'repo'
    if mode=='initial':
        repo.mkdir()
        jobs.git(repo,'init','-q','-b','main')
        (repo/'uLot.pas').write_text(pas(a('Q.Open;')))
        (repo/'uLot.dfm').write_text(form("  object Q: TQuery\n    SQL.Strings = ('select * from LOT_T'#13'WHERE ID=1')\n  end"))
        (repo/'Example.cs').write_text('class Example {\npublic void Run() {\n'+('#if NEVER_DEFINED\nint x=0;\n#endif\n'*300)+'}\n}\n')
        jobs.git(repo,'add','.')
        jobs.git(repo,'-c','user.name=Test','-c','user.email=test@example.org','-c','commit.gpgSign=false','commit','-qm','sample')
    with app.start_server(root/'runs',private=True) as srv:
        hub=srv.hub
        if mode=='initial':
            hub.dispatch(dict(action='register',name='Test',site='Example',branch='main',repo=str(repo)),True)
        else:
            hub.dispatch(dict(action='sync',sid=1),True)
        start=time.monotonic()
        while hub.running and time.monotonic()-start<90:time.sleep(.05)
        with hub.db() as db:
            assert db.execute('select status from queue order by id desc limit 1').fetchone()[0]=='done'
            rows=[]
            for snap,stats in db.execute('select id,stats from snapshots order by id'):
                s=json.loads(stats)
                tables=[v['name'] for (raw,) in db.execute('select body from cards where snap=?',(snap,)) if (v:=json.loads(raw))['kind']=='DATA']
                rows.append((snap,s['reused'],tables,s['gaps'],len(s['missing'])))
            print(mode,'(snap,reused,tables,gaps,preview)',rows,flush=True)
            assert rows[0]==(1,0,['LOT_TWHERE'],250,250)
            if mode=='upgrade':
                assert rows[1]==(2,3,['LOT_T'],300,250)

if sys.argv[1]=='--step':
    step()
else:
    with tempfile.TemporaryDirectory() as root:
        for mode,src in zip(['initial','upgrade'],sys.argv[1:3],strict=True):
            subprocess.run([sys.executable,'-B',__file__,'--step',root,mode],env=dict(os.environ,PYTHONPATH=str(Path(src).resolve())),check=True)

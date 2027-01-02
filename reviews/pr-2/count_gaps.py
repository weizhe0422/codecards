"""Count unique per-file + canonical gaps for a temporary Git project, inspect fleet summary."""
import tempfile,time,zlib,json,app,jobs
from pathlib import Path
import polyglot
assert polyglot.ROSLYN.is_file(), 'Roslyn required'
failures=[]
with tempfile.TemporaryDirectory() as tmp:
    repo=Path(tmp)/'demo'
    repo.mkdir()
    def git(*args):return jobs.git(repo,*args)
    git('init','-q','-b','main')
    with app.start_server(Path(tmp)/'runs',private=True) as srv:
        hub=srv.hub
        def call(action,**args):return hub.dispatch(dict(action=action,**args),True)
        for i,n in enumerate([249,250,251,300]):
            (repo/'Example.cs').write_text('class Example {\npublic void Run() {\n'+('#if NEVER_DEFINED\nint x=0;\n#endif\n'*n)+'}\n}\n')
            git('add','.')
            git('-c','user.name=Test','-c','user.email=test@example.org','-c','commit.gpgSign=false','commit','-qm',str(n))
            if not i:sid=call('register',name='Demo',site='test',repo=str(repo),branch='main')['sid']
            else:call('sync',sid=sid)
            started=time.monotonic()
            while hub.running and time.monotonic()-started<100:time.sleep(.05)
            with hub.db() as db:
                row=db.execute('select * from snapshots where sid=? order by id desc limit 1',(sid,)).fetchone()
                assert row and row['id']==i+1,dict(db.execute('select * from queue order by id desc limit 1').fetchone())
                doc=json.loads(zlib.decompress(db.execute('select * from originals where snap=?',(row['id'],)).fetchone()[1]))
                gaps={(g['path'],g['start_line'],g['reason']) for g in doc['gap']}
                extra=set()
                for key in json.loads(row['files']).values():
                    body=json.loads(db.execute('select body from cache where key=?',(key,)).fetchone()[0])
                    extra.update((x['file'],x['line'],x['reason']) for x in body['gaps'])
            shown=call('fleet')['items'][0]['gaps']
            print('directives',n,'canonical',len(gaps),'per-file',len(extra),'unique total',len(gaps|extra),'fleet',shown,flush=True)

            assert len(gaps)==n, 'Check the parser and update the fixture if the diagnostic has changed.'
            if shown != len(gaps|extra):
                failures.append((n,len(gaps|extra),shown))
assert not failures, ('directives, expected, actual',failures)

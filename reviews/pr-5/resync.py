"""Run python3 resync.py MAIN/Layer1 PR/Layer1 with git available."""
import sys, os, subprocess, tempfile, json, time, zlib
from pathlib import Path
def step(root,phase):
    import app,jobs
    from test_form_sql import pas,form
    repo=root/'unit'
    if phase=='main':
        repo.mkdir()
        jobs.git(repo,'init','-q','-b','main')
        (repo/'uLot.pas').write_text(pas('procedure TfrmLot.One(Sender: TObject);\nbegin\n  Q.Open;\nend;',fields='Button1: TButton; Q: TQuery;',methods='procedure One(Sender: TObject);'))
        (repo/'uLot.dfm').write_text(form("""  object Button1: TButton
    Caption = #26597#35426 +
      #25209#34399
    OnClick = One
  end
  object Q: TQuery
    SQL.Strings = ('select * from LOT_T'#13'WHERE ID=1')
  end"""))
        jobs.git(repo,'add','.')
        jobs.git(repo,'-c','user.name=Test','-c','user.email=test@example.org','-c','commit.gpgSign=false','commit','-qm','sample')
    with app.start_server(root/'runs',private=True) as srv:
        hub=srv.hub
        def ask(action, **kw):return hub.dispatch(dict(action=action,**kw),True)
        if phase=='main':ask('register',name='Test',site='Example',branch='main',repo=str(repo))
        else:ask('sync',sid=1)
        start=time.monotonic()
        while hub.running and time.monotonic()-start<120:time.sleep(.05)
        with hub.db() as db:
            rows=list(db.execute('select snap,compressed from originals order by snap'))
        assert len(rows)==(1 if phase=='main' else 2)
        if phase=='main':(root/'old').write_bytes(rows[0][1])
        else:assert (root/'old').read_bytes()==rows[0][1]
        original=None
        for snap,blob in rows:
            doc=json.loads(zlib.decompress(blob))
            labels=doc.pop('ui_label')
            if original is None:original=doc
            assert doc==original
            result=ask('state',sid=1,snap=snap,q='查詢批號')
            hits=[c['name'] for c in result['cards']]
            print(phase,'snapshot',snap,'reused',result['reused'],'gaps',result['gaps'],'labels',len(labels),'methods',hits,'raw',len(result['sourceMatches']['items']))
            assert hits==([] if snap==1 else ['TfrmLot.One'])
            assert any(c['name']=='LOT_T' for c in doc['cards'])
            assert result['sourceMatches']['items']==[]
            if snap==2:
                assert result['reused']==2
                title=result['cards'][0]['titles'][0]
                print(title)
                assert (title['line'],title['end'])==(4,5)
if sys.argv[1]=='--step':step(Path(sys.argv[2]),sys.argv[3])
else:
    with tempfile.TemporaryDirectory() as root:
        for phase,src in zip(('main','pr5'),sys.argv[1:3],strict=True):
            subprocess.run([sys.executable,'-B',__file__,'--step',root,phase],env=dict(os.environ,PYTHONPATH=str(Path(src).resolve())),check=True)

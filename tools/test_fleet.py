"""Index 500 distinct local fixture repositories using the production queue."""
import tempfile,sys,time,csv,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'Layer1'))
import app,jobs


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        csvdata=io.StringIO()
        wr=csv.writer(csvdata)
        wr.writerow(['name','site','repo','branch'])
        for i in range(500):
            p=root/f'repo{i:03d}'
            p.mkdir()
            for src in (jobs.HOME/'example').iterdir():
                (p/src.name).write_text(src.read_text().replace('E042',f'E{1000+i}').replace('PKG_BOOK',f'PKG_BOOK_{i}'))
            jobs.git(p,'init','-q','-b','main')
            jobs.git(p,'add','.')
            jobs.git(p,'-c','user.name=Test','-c','user.email=test@example.org','-c','commit.gpgSign=false','commit','-qm','Library fixture')
            wr.writerow([f'Library{i:03d}',f'Fab-{i%5}',str(p),'main'])
        with app.start_server(root/'runs',private=True) as srv:
            h=srv.hub
            def go(action,**kw):return h.dispatch(dict(action=action,**kw),True)
            csvtext=csvdata.getvalue()
            preview=go('bulk_preview',csv=csvtext)
            assert preview['added']==500
            start=time.monotonic()
            summary=go('bulk_register',csv=csvtext,digest=preview['digest'])
            print('registered',summary['added'],flush=True)
            old=-1
            while h.running:
                page=go('fleet')
                count=page['counts']['done']
                if count//100!=old:
                    print(round(time.monotonic()-start,2),page['counts'],flush=True)
                    old=count//100
                assert time.monotonic()-start<1200
                time.sleep(.3)
            print('index seconds',round(time.monotonic()-start,2),go('fleet')['counts'],flush=True)
            assert go('fleet')['counts']['done']==500
            assert not go('fleet')['counts']['gaps']
            assert go('fleet',site='Fab-4')['total']==100
            with h.db() as db:
                print('distinct commits and cards',list(map(tuple,db.execute("select count(distinct rev),sum(json_extract(stats,'$.cards')) from snapshots"))),flush=True)
                assert db.execute("select count(distinct rev) from snapshots").fetchone()[0]==500
            for i in [0,100,249,399,499]:
                sid=go('fleet',filter=f'Library{i:03d}')['items'][0]['id']
                s=go('state',sid=sid,q=f'E{1000+i}')
                c=next(v for v in s['cards'] if v['kind']=='ERROR')
                assert f'E{1000+i}' in c['text']
                r=go('trace',sid=sid,snap=s['snap'],uid=c['id'])
                print('trace',i,[x['name'] for x in r['nodes']])
                assert [x['name'] for x in r['nodes']][1:]==[f'PKG_BOOK_{i}.RESERVE','TReserveForm.Submit',
                    'TReserveForm.btnReserveClick','TReserveForm.btnReserve.OnClick']
            print('500 distinct Git repo index + trace PASS, synthetic examples only',flush=True)


if __name__=='__main__':main()

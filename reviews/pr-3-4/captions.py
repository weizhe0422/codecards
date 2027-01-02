"""Compare real Hub card search and literal source search. Pass --fixed to require resolved captions."""
import app,jobs,time,json,zlib,tempfile,sys
from pathlib import Path
from test_form_sql import form,pas,a,build,data
from dfm import _decode

zh='查詢批號'
en='Release Hold'
def numeric(s):
    return ''.join('#'+str(ord(c)) for c in s)

def run():
    text="'select * from '#25209#34399"
    sqlform=form(f"  object Q: TQuery\n    SQL.Strings = ({text})\n  end")
    result=build({'uLot.pas':pas(a('Q.Open;')), 'uLot.dfm':sqlform})
    print('SQL',text,'decoded:',repr(_decode(text)),'data:',data(result))
    assert data(result)=={('TFRMLOT.A', 'READS', '批號')}
    unit=pas("procedure TfrmLot.Button1Click(Sender: TObject);\nbegin\n  Close;\nend;",
             fields="Button1: TButton;",methods="procedure Button1Click(Sender: TObject);",uses="Classes, Forms, StdCtrls")
    cases=[
      ('en-literal',en,repr(en)),('zh-literal-cp950',zh,repr(zh)),('zh-decimal',zh,numeric(zh)),
      ('en-decimal',en,numeric(en)),('zh-hex',zh,''.join('#$%04X'%ord(c) for c in zh)),
      ('zh-mixed',zh,"'查詢'"+numeric(zh[2:])),('zh-continued',zh,numeric(zh[:2])+' +\n      '+numeric(zh[2:])),
      ('en-continued',en,"'Release ' +\n      'Hold'")]
    failures=[]
    with tempfile.TemporaryDirectory() as tmp:
        repo=Path(tmp)/'repo'
        repo.mkdir()
        def git(*args):return jobs.git(repo,*args)
        git('init','-q','-b','main')
        (repo/'uLot.pas').write_text(unit)
        with app.start_server(Path(tmp)/'runs',private=True) as srv:
            hub=srv.hub
            def call(action,**args):return hub.dispatch(dict(action=action,**args),True)
            for i,(label,q,prop) in enumerate(cases):
                designer=form(f"  object Button1: TButton\n    Caption = {prop}\n    OnClick = Button1Click\n  end")
                (repo/'uLot.dfm').write_bytes(designer.encode('cp950'))
                git('add','.')
                git('-c','user.name=Test','-c','user.email=test@example.org','-c','commit.gpgSign=false','commit','-qm',label)
                if not i:sid=call('register',name='Demo',site='test',repo=str(repo),branch='main')['sid']
                else:call('sync',sid=sid)
                started=time.monotonic()
                while hub.running and time.monotonic()-started<90:time.sleep(.05)
                with hub.db() as db:
                    snap,raw=db.execute('select snap,compressed from originals order by snap desc limit 1').fetchone()
                    assert snap==i+1
                    doc=json.loads(zlib.decompress(raw))
                assert len(doc['binding'])==1,doc['binding']
                state=call('state',sid=sid,q=q)
                labels=[v['caption'] for v in doc['ui_label']]
                cards=[v['name'] for v in state['cards']]
                source=len(state['sourceMatches']['items'])
                print(label,repr(prop),'binding=1','labels=',labels,'cards=',cards,'source=',source,flush=True)
                expected=i<2 or '--fixed' in sys.argv
                found=any(n.upper().endswith('.BUTTON1CLICK') for n in cards)
                if (found,labels,source)!=(expected,[q] if expected else [],int(i<2)):failures.append(label)
    assert not failures,failures
if __name__=='__main__':run()

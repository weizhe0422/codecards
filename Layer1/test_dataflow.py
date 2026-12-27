"""Cross-unit SQL propagation, negative evidence and export contract."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
import bridge
from build_cards import compile_cards
from dataflow import Analysis,MAX_DEPTH
from discovery import assess

HOME=Path(__file__).resolve().parent
def cfg():
    return json.loads((HOME/'flow_config.json').read_text(encoding='utf8'))

def queryunit(unit,table):
    return f"""unit {unit};
interface
function MakeSQL: string;
implementation
function MakeSQL: string;
begin Result := 'select * from {table}'; end;
end."""

class DataFlow(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out=Path(self.temp.name)/'result'
    def analyze(self,code,extra=None,config=None):
        src={'Caller.pas':code.splitlines()}
        src.update({k+'.pas':v.splitlines() for k,v in (extra or {}).items()})
        self.obs=[];self.flows=[]
        c=config or cfg()
        a=Analysis(src,c,bridge.identify).analyze()
        self.edges,self.gaps,self.candidates=bridge.scan(src,c,self.obs,a,self.flows)
        self.gaps+=a.gaps
        return [e['dst'] for e in self.edges]
    def run_expr(self,expr,imports='A, B',extra=None):
        return self.analyze(f"""unit Caller; interface
uses {imports};
implementation
procedure TF.Start;
begin CommonService.Execute({expr}); end;
end.""",extra or {'A':queryunit('A','FIRST_TAB'),'B':queryunit('B','SECOND_TAB')})
    def test_full_demo(self):
        doc=compile_cards(HOME/'flow_demo',HOME/'flow_config.json',self.out)
        q,w,log,bad=doc['flows']
        self.assertEqual([f['state'] for f in doc['flows']],['LINKED','LINKED','EXCLUDED','UNRESOLVED'])
        self.assertEqual(q['sql'],'select LOAN_ID, STATUS from LOAN_INFO where LOAN_ID = :CC_VALUE_1')
        self.assertTrue(q['template'])
        self.assertEqual(q['steps'][0]['symbol'],'TLoanForm.LoadLoan')
        self.assertEqual(w['steps'][0]['symbol'],'TLoanForm.SaveLoan')
        self.assertNotIn('TLoanForm.LoadLoan',[t['symbol'] for t in w['steps']])
        self.assertEqual(q['source_card'],w['source_card'])
        self.assertNotEqual(q['edge_ids'],w['edge_ids'])
        self.assertFalse(log['edge_ids'] or bad['edge_ids'] or bad['sql'])
        self.assertEqual(len({s['path'] for s in q['steps']}),3)
        self.assertTrue(all(s['card_id'] for f in doc['flows'] for s in f['steps']))
        with sqlite3.connect(self.out/'cards.sqlite') as con:
            self.assertFalse(con.execute('pragma foreign_key_check').fetchall())
            rows=con.execute("select path,start_line,snippet from flow_trace where flow_id='F0001' order by seq").fetchall()
            self.assertEqual(len(rows),len(q['steps']))
            for path,n,snippet in rows:self.assertEqual(snippet,(HOME/'flow_demo'/path).read_text().splitlines()[n-1])
            self.assertEqual(con.execute('select flow_id,kind from flow_edge join edge on edge.id=flow_edge.edge_id order by flow_id').fetchall(),[('F0001','READS'),('F0002','UPDATES')])
        con.close()
        self.assertIn('SQL 來源追蹤',(self.out/'SQL-Flow.html').read_text(encoding='utf8'))
    def test_unit_resolution(self):
        self.assertEqual(self.run_expr('b.MakeSQL()'),['SECOND_TAB'])
        self.assertEqual(self.run_expr('MakeSQL','A'),['FIRST_TAB'])
        self.assertFalse(self.run_expr('B.MakeSQL()','A'))
        self.assertFalse(self.run_expr('MakeSQL()'))
        self.assertIn('唯一',self.flows[0]['reason'])
    def test_overloaded(self):
        code="""function TF.Q(x:string):string;
begin Result:='select * from X1'; end;
function TF.Q(x:Integer):string;
begin Result:='select * from X2'; end;
procedure TF.Main;
begin CommonService.Execute(Q(123)); end;"""
        self.assertFalse(self.analyze(code))
        self.assertIn('多載',self.flows[0]['reason'])
    def test_same_owner(self):
        self.assertEqual(self.analyze("""function TF.MakeSQL(id:Integer):string;
begin MakeSQL:='select * from LOAN where id='+IntToStr(id); end;
procedure TF.Main;
begin CommonService.Execute(Self.MakeSQL(42)); end;"""),['LOAN'])
        self.assertIn('id=42',self.flows[0]['sql'])
    def test_receiver(self):
        builder="""unit Builder; interface
type TBuild = class function SQL: string; end;
implementation
function TBuild.SQL:string;
begin Result:='select * from LOANS'; end;
end."""
        self.assertEqual(self.analyze("""unit Caller; interface uses Builder;
implementation
procedure TF.Start;
var b: TBuild;
begin CommonService.Execute(b.SQL); end;
end.""",{'Builder':builder}),['LOANS'])
    def test_list_finally(self):
        self.assertEqual(self.analyze("""function TF.CreateQuery:string;
begin
  Buf:=TStringList.Create;
  try
    Buf.Clear; Buf.Add('select LOAN_ID'); Buf.Add('from BOOK');
    Result:=Buf.Text;
  finally Buf.Free; end;
end;
procedure TF.Main;
begin CommonService.Execute(CreateQuery); end;"""),['BOOK'])
        self.assertEqual(sum(s['kind']=='append' for s in self.flows[0]['steps']),1)
    def test_no_unapproved_edges(self):
        files={f.stem:f.read_text() for f in (HOME/'flow_demo').glob('*.pas')}
        c=cfg();rule=c.pop('patterns')[0]
        self.assertFalse(self.analyze('',files,c))
        self.assertEqual([x['state'] for x in self.flows].count('PENDING'),2)
        obs=next(g for g in self.obs if g['call']==rule['call'])
        self.assertEqual([assess(s,1,'AUTO')[0] for s in obs['sites']],['MATCH','MATCH','UNKNOWN'])
        self.assertTrue(obs['sites'][0]['args'][0]['trace'])
        c['reviewed']=[dict(rule,arity=1,mode='QUERY')]
        self.assertEqual(self.analyze('',files,c),['LOAN_INFO'])
        self.assertEqual(self.edges[0]['kind'],'READS')
    def test_conditional_return(self):
        self.assertEqual(self.analyze("""function TF.BuildQuery:string;
begin if Flag then Result:='select * from A' else Result:='select * from B'; end;
procedure TF.Run;
begin CommonService.Execute(BuildQuery); end;"""),['A','B'])
        self.assertEqual([f['conditions'] for f in self.flows],[['Flag'],['NOT (Flag)']])
    def test_recursion(self):
        self.assertFalse(self.analyze("""function TF.Loop(x:string):string;
begin Result:=Loop(x); end;
procedure TF.Run;
begin CommonService.Execute(Loop('select * from BAD')); end;"""))
        self.assertTrue(any('遞迴' in x['reason'] for x in self.gaps))
    def test_depth(self):
        chain=''.join(f'function TF.F{i}(n:string):string; begin Result:=F{i+1}(n); end;\n' for i in range(MAX_DEPTH+2))
        self.assertFalse(self.analyze("procedure TF.Main; begin CommonService.Execute(F0('select * from A')); end;\n"+chain))
        self.assertTrue(any('深度' in x['reason'] for x in self.gaps))
    def test_out_variable(self):
        for method in ('','procedure TF.Change(var st:string); begin st:=Input; end;\n'):
            self.assertFalse(self.analyze(method+"""procedure TF.Start;
begin S:='select * from OLD'; Change(S); CommonService.Execute(S); end;"""))
            self.assertEqual(self.flows[-1]['state'],'UNRESOLVED')
    def test_scalar_and_table(self):
        for expr in ("'select * from '+IntToStr(Id)","'select * from '+QuotedStr(Id)","'select * from LOAN where id='+Id"):
            self.assertFalse(self.run_expr(expr))
        self.assertEqual(self.run_expr("'select * from LOAN where id='+IntToStr(Id)"),['LOAN'])
        self.assertTrue(self.flows[-1]['template'])
    def test_report_escaping(self):
        src=Path(self.temp.name)/'src';src.mkdir()
        (src/'Test.pas').write_text("""procedure TF.Load;
begin CommonService.Execute('select * from LOAN where id=''</script><script>alert(1)</script>'''); end;""")
        compile_cards(src,HOME/'flow_config.json',self.out)
        html=(self.out/'SQL-Flow.html').read_text(encoding='utf8')
        self.assertNotIn('<script>alert(1)',html)
        self.assertIn(r'\u003c/script>',html)
    def test_standalone_partial_assignment(self):
        self.assertEqual(self.analyze("""unit Caller; interface
implementation
procedure Run;
begin
  if Enabled then S:='select * from A';
  CommonService.Execute(S);
end;
end."""),['A'])
        self.assertEqual([f['state'] for f in self.flows],['LINKED','UNRESOLVED'])
        self.assertEqual(self.flows[1]['conditions'],['NOT (Enabled)'])
    def test_git_review_rescan(self):
        import shutil,time,zipfile
        from jobs import Manager,git
        root=Path(self.temp.name)
        repo=root/'LoanDemo'
        shutil.copytree(HOME/'flow_demo',repo)
        git(repo,'init','-q')
        git(repo,'symbolic-ref','HEAD','refs/heads/release/test')
        git(repo,'add','.')
        git(repo,'-c','user.name=Demo','-c','user.email=test@localhost','-c','commit.gpgSign=false','commit','-qm','demo')
        manager=Manager(root/'test-runs')
        def scan():
            job=manager.start(dict(repo=str(repo),branch='release/test',fab='A',environment='TEST',auto=True))
            for _ in range(600):
                if manager.active is None:break
                time.sleep(.03)
            state=manager.items[job]
            self.assertEqual(state['state'],'done',state)
            folder=manager.folder(job)
            self.assertFalse((folder/'work').exists())
            with zipfile.ZipFile(folder/'result.zip') as z:
                self.assertIn('SQL-Flow.html',z.namelist())
                return json.loads(z.read('cards.json'))
        first=scan()
        self.assertFalse(first['sql_calls'])
        reg=manager.registry
        group=next(g for g in reg.view(False)['groups'] if g['call']=='CommonService.Execute')
        spec=dict(key=group['key'],revision=group['revision'],scopes=[group['scopes'][0]['identity']],
                  actor='Reviewer',note='Demo only',lab=False,mode='AUTO',service='Demo Gateway',pos=1)
        trial=reg.preview(spec)
        self.assertEqual(trial['totals'],dict(MATCH=2,UNKNOWN=1,edges=2))
        reg.publish(dict(spec,token=trial['token']))
        second=scan()
        self.assertNotEqual(first['scope']['snapshot'],second['scope']['snapshot'])
        self.assertEqual(first['scope']['revision'],second['scope']['revision'])
        self.assertEqual(len(second['sql_calls']),2)
        self.assertEqual(second['flows'][0]['service'],'Demo Gateway')
        self.assertTrue((repo/'LoanForm.pas').exists())
    def test_parameterless_public_declaration(self):
        code="""unit Caller;
interface
uses SysUtils;
function BuildQuery: string;
procedure Load;
implementation
function BuildQuery: string;
begin Result := 'select * from BOOK'; end;
procedure Load;
begin CommonService.Execute(BuildQuery); end;
end."""
        self.assertEqual(self.analyze(code),['BOOK'])

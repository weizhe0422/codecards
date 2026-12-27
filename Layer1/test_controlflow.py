"""Behavioral checks for path, caller, provenance and exclusion boundaries."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from build_cards import compile_cards
import bridge
import dataflow
import controlflow

HOME=Path(__file__).resolve().parent
CONFIG=HOME/'branch_config.json'

class Branches(unittest.TestCase):
    def analyze(self,body,init='',params='Site:Char; Flag:Boolean; Mode:Integer',approved=True):
        text=init+'\nprocedure TF.Start('+params+');\nvar SQL: string;\nbegin\n'+body+'\nend;'
        src={'Form.pas':text.splitlines()}
        conf=json.loads(CONFIG.read_text())
        if not approved:conf['patterns']=[]
        a=dataflow.Analysis(src,conf,bridge.identify).analyze()
        self.obs=[];self.flows=[]
        edges,gaps,self.candidates=bridge.scan(src,conf,self.obs,a,self.flows)
        self.gaps=a.gaps+gaps
        return [e['dst'] for e in edges]

    def test_site_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'out'
            result=compile_cards(HOME/'branch_demo',CONFIG,out)
            f=result['flows']
            self.assertEqual([x['state'] for x in f],['LINKED','LINKED','UNRESOLVED','LINKED','LINKED','EXCLUDED'])
            self.assertEqual(f[1]['conditions'],["NOT (Site = 'A')","Site = 'B'"])
            self.assertEqual(f[4]['conditions'],["Site = 'B'"])
            self.assertTrue(all(x['source_card']==f[0]['source_card'] for x in f[:5]))
            self.assertFalse(f[2]['edge_ids'] or f[5]['edge_ids'])
            self.assertEqual([e['kind'] for e in result['edge'] if e['kind']!='CALLS'],['READS','READS','UPDATES','UPDATES'])
            db=sqlite3.connect(out/'cards.sqlite')
            try:
                self.assertFalse(db.execute('pragma foreign_key_check').fetchall())
                self.assertEqual(db.execute("select origin,test_line,arm_line,predicate from branch_trace where flow_id='F0005'").fetchone(),('TLoanForm.SaveLoan',22,24,"Site = 'B'"))
                self.assertEqual(db.execute("select count(*) from branch_trace").fetchone()[0],8)
            finally:db.close()
            self.assertIn('路徑條件',(out/'SQL-Flow.html').read_text(encoding='utf8'))

    def test_literal_pruning(self):
        init="""function TF.Build(Site:Char):string;
begin if Site='A' then Result:='select * from A' else Result:='select * from B'; end;"""
        self.assertEqual(self.analyze("CommonService.Execute(Build('B'));",init),['B'])
        self.assertEqual(self.flows[0]['steps'][0]['basis'],'literal')

    def test_forwarded_guard(self):
        init="""procedure TF.Send(const X:string; Site:Char);
begin if Site='A' then CommonService.Execute(X); end;"""
        self.assertEqual(self.analyze("""if Site='A' then SQL:='select * from A' else SQL:='select * from B';
        Send(SQL,Site);""",init),['A'])
        self.assertEqual(self.flows[0]['conditions'],["Site = 'A'","Site = 'A'"])

    def test_repeated_guard(self):
        self.assertEqual(self.analyze("""if Site='A' then SQL:='select * from A' else SQL:='select * from B';
        if Site <> 'A' then CommonService.Execute(SQL);"""),['B'])

    def test_overwrite(self):
        self.assertEqual(self.analyze("""if Flag then SQL:='select * from A' else SQL:='select * from B';
        Flag:=false;
        if not Flag then CommonService.Execute(SQL);"""),['A','B'])

    def test_nested_dangling_else(self):
        self.assertEqual(self.analyze("""SQL:='select * from DEFAULT_TAB';
        if Flag then if Site='A' then SQL:='select * from A' else SQL:='select * from B';
        CommonService.Execute(SQL);"""),['A','B','DEFAULT_TAB'])
        self.assertEqual(self.flows[-1]['conditions'],['NOT (Flag)'])

    def test_case_list_default(self):
        self.assertEqual(self.analyze("""case Mode of
           1,2: begin SQL:='select * '; SQL:=SQL+'from LOANS'; end;
           3: SQL:='select * from SCRAP';
           else SQL:='select * from OTHER_TAB';
        end;
        CommonService.Execute(SQL);"""),['LOANS','SCRAP','OTHER_TAB'])
        self.assertEqual(self.flows[0]['conditions'],['Mode IN (1, 2)'])
        self.assertEqual(self.flows[-1]['conditions'],['Mode NOT IN (1, 2, 3)'])

    def test_case_without_else(self):
        self.assertEqual(self.analyze("""case Mode of 1: SQL:='select * from A'; end;
        CommonService.Execute(SQL);"""),['A'])
        self.assertEqual(self.flows[1]['state'],'UNRESOLVED')

    def test_exit_and_parameterless(self):
        init="""procedure TF.SendA; begin CommonService.Execute('select * from A'); end;
procedure TF.SendB; begin CommonService.Execute('select * from B'); end;"""
        self.assertEqual(self.analyze("""Site:='A';
        if Site='A' then begin SendA; Exit; end;
        SendB;""",init),['A'])
        self.assertEqual(self.flows[0]['conditions'],["Site = 'A'"])

    def test_no_prefix_duplication(self):
        self.assertEqual(self.analyze("""CommonService.Execute('select * from FIRST_TAB');
        if Flag then CommonService.Execute('select * from A') else CommonService.Execute('select * from B');"""),['FIRST_TAB','A','B'])
        self.assertFalse(self.flows[0]['conditions'])

    def test_unsupported(self):
        for start in ("if CheckSite() then ", "if Flag and Ready then ", "while Flag do "):
            self.assertFalse(self.analyze(start+"CommonService.Execute('select * from BAD');"))
            self.assertEqual(self.flows[0]['state'],'UNRESOLVED')
            self.assertTrue(self.gaps)

    def test_unknown_bridge(self):
        self.assertFalse(self.analyze("""if Flag then SQL:='select * from A' else SQL:='select * from B';
            CommonService.Execute(SQL);""",approved=False))
        self.assertEqual([f['state'] for f in self.flows],['PENDING','PENDING'])
        self.assertEqual(len(self.obs[0]['sites']),2)

    def test_limit_reported(self):
        self.analyze(''.join(f"if Flag{i} then X:={i};" for i in range(8))+"CommonService.Execute('select * from A');")
        self.assertEqual(len(self.flows),controlflow.MAX_PATHS)
        self.assertTrue(any('未完整分析' in g['reason'] for g in self.gaps))
    def test_no_conflicting_guard_for_free_variable(self):
        self.assertFalse(self.analyze("""if Site='A' then TrySend(Site);""","""procedure TF.TrySend(Site:Char);
begin if Site='B' then CommonService.Execute('select * from WRONG'); end;""",params='LoanID:Integer'))

    def test_literal_condition_false(self):
        self.assertFalse(self.analyze("if False then CommonService.Execute('delete from WRONG');"))

    def test_conditional_assembly(self):
        self.assertEqual(self.analyze("""SQL:='select * from ';
         if Flag then SQL:=SQL+'A' else SQL:=SQL+'B';
         SQL:=SQL+' where ID = :id';
         CommonService.Execute(SQL);"""),['A','B'])
        self.assertEqual([f['sql'] for f in self.flows],['select * from A where ID = :id','select * from B where ID = :id'])

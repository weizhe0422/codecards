"""SQL links in the way old Delphi 7 and PL/SQL systems are really written.

Every source is synthetic. Nothing connects to a database or a model. Each
Delphi case lists the complete set of data links, so a wrong extra table fails
the test as well as a missing one.
"""
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import parser_port
from build_cards import compile_cards

RULES = [dict(id='q', call='FDb.Query', sql_arg=1, service='DBSVC', mode='QUERY'),
         dict(id='x', call='FDb.ExecSQL', sql_arg=1, service='DBSVC', mode='AUTO')]


def build(files, patterns=(), **setting):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, text in files.items():
            path = root/'src'/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf8')
        cfg = dict(system='S', fab='F1', environment='T', revision='r1', parser='builtin', preprocess=False, defines=[],
                   languages=['pas', 'sql'], wrappers=[], patterns=list(patterns), reviewed=[], engine='cards-2.1',
                   parser_version=parser_port.BUILD['builtin'], allow_empty=True, db_service=None)
        cfg.update(setting)
        (root/'cfg.json').write_text(json.dumps(cfg), encoding='utf8')
        result = compile_cards(root/'src', root/'cfg.json', root/'out', cards_only=True)
        result['knowledge'] = json.loads((root/'out'/'Knowledge.json').read_text(encoding='utf8'))
        return result


def links(r):
    name = {c['id']: c['name'].upper() for c in r['cards']}
    return {(name[e['src']], e['kind'], name[e['dst']]) for e in r['edge']}


def data(r):
    return {x for x in links(r) if x[1] != 'CALLS'}


def unit(body, methods='procedure A;', uses='Classes', head='', name='U1'):
    return f'''unit {name};
interface
uses {uses};
type
  TF = class(TForm)
    Q: TQuery; SP: TStoredProc; FDb: TDbBridge;
    {methods}
  end;
implementation
{head}
{body}
end.
'''


UPDATES = {('TF.A', 'UPDATES', 'LOT_T')}
READS = {('TF.A', 'READS', 'LOT_T')}

# Found with registered components and also before anything is registered.
DELPHI = {
    'literal': (unit('''procedure TF.A;
begin
  FDb.ExecSQL('UPDATE LOT_T SET x=1');
end;'''), UPDATES),
    'empty statements': (unit('''procedure TF.A;
begin
  case Tag of 1: ; 2: Beep; else ; end;
  if Tag = 3 then ;
  if Tag = 4 then Beep else ;
  FDb.ExecSQL('UPDATE LOT_T SET x=1');
end;'''), UPDATES),
    'try except around a variable': (unit('''procedure TF.A;
var s: string;
begin
  s := 'UPDATE LOT_T SET x=1';
  try
    FDb.ExecSQL(s);
  except
    on E: Exception do ShowMessage(E.Message);
  end;
end;'''), UPDATES),
    'with': (unit('''procedure TF.A;
begin
  with Q do
  begin
    Close; SQL.Clear;
    SQL.Add('SELECT id FROM LOT_T');
    SQL.Add('WHERE st = 1');
    Open;
  end;
end;'''), READS),
    'with a component and its SQL': (unit('''procedure TF.A;
begin
  with Q, Q.SQL do
  begin
    Close; Clear;
    Add('SELECT id');
    Add('FROM LOT_T');
    Open;
  end;
  with Q, SQL do
  begin
    Clear;
    Add('UPDATE LOT_T SET x = 1');
    ExecSQL;
  end;
end;'''), READS | UPDATES),
    'loop builds an IN list': (unit('''procedure TF.A;
var s: string; i: Integer;
begin
  s := 'SELECT id FROM LOT_T WHERE id IN (';
  for i := 0 to 3 do s := s + IntToStr(i) + ',';
  s := s + '0)';
  FDb.Query(s);
end;'''), READS),
    'while not Eof': (unit('''procedure TF.A;
begin
  Q.SQL.Text := 'SELECT id FROM LOT_T';
  Q.Open;
  while not Q.Eof do
  begin
    FDb.ExecSQL('UPDATE STAT_T SET x=1');
    Q.Next;
  end;
end;'''), READS | {('TF.A', 'UPDATES', 'STAT_T')}),
    'branches choose the table': (unit('''procedure TF.A(n: Integer);
var s: string;
begin
  if n = 1 then s := 'SELECT id FROM LOT_T'
  else if n = 2 then s := 'SELECT id FROM EQP_T'
  else s := 'SELECT id FROM WAFER_T';
  s := s + ' WHERE id = ' + IntToStr(n);
  try
    FDb.Query(s);
  except
    raise;
  end;
end;''', 'procedure A(n: Integer);'), READS | {('TF.A', 'READS', 'EQP_T'), ('TF.A', 'READS', 'WAFER_T')}),
    'Format': (unit("""procedure TF.A(id: string);
var s: string;
begin
  s := Format('SELECT id FROM LOT_T WHERE id = ''%s''', [id]);
  FDb.Query(s);
end;""", 'procedure A(id: string);'), READS),
    'constant of the unit': (unit('''procedure TF.A;
begin
  FDb.Query(SQL_LOT);
end;''', head="const SQL_LOT = 'SELECT id FROM LOT_T';"), READS),
    'value between quotes': (unit("""procedure TF.A(id: string);
var s: string;
begin
  s := 'SELECT id FROM LOT_T WHERE id = ''' + id + ''' AND st = 1';
  FDb.Query(s);
end;""", 'procedure A(id: string);'), READS),
    'IFDEF elsewhere in the unit': (unit('''procedure TF.A;
begin
  FDb.ExecSQL('UPDATE LOT_T SET x=1');
end;''', head="{$IFDEF SITE12}\nconst SITE='A';\n{$ENDIF}"), UPDATES),
    'nested routine keeps its neighbours': (unit('''procedure TF.A;
  procedure Inner; begin FDb.ExecSQL('DELETE FROM X_T'); end;
begin
  Inner;
  FDb.ExecSQL('UPDATE LOT_T SET x=1');
end;
procedure TF.B;
begin
  FDb.ExecSQL('UPDATE B_T SET x=1');
end;''', 'procedure A; procedure B;'), UPDATES | {('TF.A', 'DELETES', 'X_T'), ('TF.B', 'UPDATES', 'B_T')}),
    'raise in the same method': (unit('''procedure TF.A(n: Integer);
begin
  if n < 0 then
    raise Exception.Create('E042 bad n');
  FDb.ExecSQL('UPDATE LOT_T SET x=1');
end;''', 'procedure A(n: Integer);'), UPDATES | {('TF.A', 'RAISES', 'E042 BAD N')}),
    'Add starts a new line after Text': (unit('''procedure TF.A;
begin
  Q.SQL.Text := 'SELECT id FROM LOT_T';
  Q.SQL.Add('ORDER BY id');
  Q.Open;
end;'''), READS),
    'set in one event and opened in another': (unit('''procedure TF.A;
begin
  Q.SQL.Text := 'SELECT id FROM LOT_T';
  Refresh;
end;
procedure TF.B;
begin
  Q.Close; Q.Open;
end;''', 'procedure A; procedure B;'), READS),
    'settings in front of the statement': (unit('''procedure TF.A;
begin
  with Q do
  begin
    SQL.Clear;
    SQL.Add('SET DATEFORMAT ymd');
    SQL.Add('SELECT id');
    SQL.Add('FROM LOT_T');
    Open;
  end;
end;'''), READS),
    'opened through a provider': (unit('''procedure TF.A;
begin
  Q.CommandText := 'SELECT id FROM LOT_T';
  Provider.DataSet := Q;
  ClientData.Open;
end;'''), READS),
    'fragment added to a statement of the form': (unit('''procedure TF.A;
begin
  Q.SQL.Add(' AND id IN (SELECT id FROM LOT_T WHERE st = 1)');
  Q.Open;
end;'''), READS),
    'Chinese names and SQL Server brackets': (unit("""procedure TF.A;
begin
  try
    Q.SQL.Text := 'SELECT a.id 批號, b.名稱 FROM [LOT_T] a LEFT JOIN 設備主檔 b ON a.id = b.批號 WHERE a.狀態 = ''完成''';
    Q.Open;
  except
    raise;
  end;
end;"""), READS | {('TF.A', 'READS', '設備主檔')}),
    'same table read and written': (unit('''procedure TF.A;
begin
  try
    Q.SQL.Text := 'UPDATE LOT_T SET x = (SELECT MAX(x) FROM LOT_T)';
    Q.ExecSQL;
  finally
    Beep;
  end;
end;'''), READS | UPDATES),
}

# Components and routines of the company. Their source is usually in another repository.
IN_HOUSE = {
    'statement handed over in parts': (unit('''procedure TF.A;
begin
  ClearSQL(Q);
  AddSQL(Q, 0, 'SELECT id, qty');
  AddSQL(Q, 1, 'FROM LOT_T L, EQP_T E');
  if Edit1.Text <> '' then AddSQL(Q, 2, 'WHERE L.id = ' + Edit1.Text);
  OpenTable(Q);
end;'''), READS | {('TF.A', 'READS', 'EQP_T')}),
    'parts given to the component itself': (unit('''procedure TF.A;
begin
  Service.AddLine('UPDATE LOT_T');
  Service.AddLine('SET qty = 1');
  Service.Send;
end;'''), UPDATES),
    'property with a name of its own': (unit('''procedure TF.A;
begin
  Chart.Info.Command := 'SELECT id FROM LOT_T';
  Chart.Run;
end;'''), READS),
    'string list property': (unit('''procedure TF.A;
begin
  Lookup.SelectText.Clear;
  Lookup.SelectText.Add('SELECT id');
  Lookup.SelectText.Add('FROM LOT_T');
end;'''), READS),
}

# A text that only looks like SQL, is shown or logged, or has no known name.
NOT_SQL = {
    'list of keywords': unit('''procedure TF.A;
begin
  Words.Add('delete'); Words.Add('do'); Words.Add('from');
  Syntax.Words.Add('select'); Syntax.Words.Add('from'); Syntax.Words.Add('where');
  AddWord('update'); AddWord('set'); AddWord('lot');
end;'''),
    'log': unit('''procedure TF.A;
begin
  try
    WriteLog('UPDATE LOT_T SET x=1');
    Memo.Lines.Add('DELETE FROM LOT_T');
    ShowMessage('Select a lot from the list');
  except
    raise;
  end;
end;'''),
    'table name typed by the user': unit('''procedure TF.A;
begin
  try
    Q.SQL.Text := 'DELETE FROM ' + Edit1.Text;
    Q.ExecSQL;
    Q.SQL.Text := 'TRUNCATE TABLE LOT_' + Edit1.Text;
    Q.ExecSQL;
    SP.StoredProcName := 'PKG_' + Edit1.Text;
    SP.ExecProc;
  except
    raise;
  end;
end;'''),
    'SQL is set and never executed': unit('''procedure TF.A;
begin
  Q.SQL.Text := 'DELETE FROM LOT_T';
end;'''),
}

# Local helpers. The table belongs to the caller that names it.
HELPERS = {
    'default parameter': ('''procedure TF.Run(const S: string; Silent: Boolean = False);
begin
  try
    Q.SQL.Text := S;
    Q.ExecSQL;
  except
    if not Silent then raise;
  end;
end;
procedure TF.A;
begin
  Run('UPDATE LOT_T SET x=1');
end;''', 'procedure A; procedure Run(const S: string; Silent: Boolean = False);', UPDATES),
    'caller supplies the table': ('''procedure TF.Purge(const T: string; const W: string = ' WHERE x=1');
begin
  try
    Q.SQL.Text := 'DELETE FROM ' + T + W;
    Q.ExecSQL;
  except
    raise;
  end;
end;
procedure TF.A;
begin
  Purge('LOT_T');
end;
procedure TF.B;
begin
  Purge('EQP_T', '');
  Purge(Edit1.Text);
end;''', "procedure A; procedure B; procedure Purge(const T: string; const W: string = ' WHERE x=1');",
        {('TF.A', 'DELETES', 'LOT_T'), ('TF.B', 'DELETES', 'EQP_T')}),
    'two helpers in a row': ('''procedure TF.C(const T: string);
begin
  try Q.SQL.Text := 'DELETE FROM ' + T; Q.ExecSQL; finally Beep; end;
end;
procedure TF.B(const T: string);
begin
  try C(T); finally Beep; Beep; end;
end;
procedure TF.A;
begin
  B('LOT_T');
end;''', 'procedure A; procedure B(const T: string); procedure C(const T: string);', {('TF.A', 'DELETES', 'LOT_T')}),
    'a value is not a table': ('''procedure TF.Load(const Id: string);
begin
  try Q.SQL.Text := 'SELECT * FROM LOT_T WHERE id=' + Id; Q.Open; except raise; end;
end;
procedure TF.A;
begin
  Load('EQP_T');
end;''', 'procedure A; procedure Load(const Id: string);', {('TF.LOAD', 'READS', 'LOT_T')}),
    'function returns the statement': ('''function TF.Sql(const T: string = 'LOT_T'): string;
begin
  Result := 'SELECT id FROM ' + T;
end;
procedure TF.A;
begin
  try FDb.Query(Sql); except raise; end;
end;''', "procedure A; function Sql(const T: string = 'LOT_T'): string;", READS),
    'helper only writes a log': ('''procedure TF.Note(const T: string);
begin
  WriteLog('DELETE FROM ' + T);
end;
procedure TF.A;
begin
  Note('LOT_T');
end;''', 'procedure A; procedure Note(const T: string);', set()),
}


class Delphi(unittest.TestCase):
    maxDiff = None

    def clean(self, r):
        names = [c['name'] for c in r['cards']]+[n['name'] for n in r['knowledge']['nodes'] if n['kind'] != 'QUERY']
        self.assertFalse([n for n in names if 'CC_HOLE' in n or 'CC_GIVEN' in n or '⟨?⟩' in n and not n.startswith('E')])

    def test_common_forms(self):
        for mode, patterns in (('nothing registered', ()), ('registered components', RULES)):
            for name, (source, want) in DELPHI.items():
                with self.subTest(name, mode=mode):
                    r = build({'U1.pas': source}, patterns)
                    self.assertEqual(data(r), want)
                    self.clean(r)

    def test_in_house_components(self):
        for name, (source, want) in IN_HOUSE.items():
            with self.subTest(name):
                r = build({'U1.pas': source})
                self.assertEqual(data(r), want)
                self.clean(r)
                self.assertEqual({e['resolution'] for e in r['edge']}, {'CANDIDATE'})

    def test_text_that_is_not_a_link(self):
        for name, source in NOT_SQL.items():
            with self.subTest(name):
                self.assertEqual(data(build({'U1.pas': source})), set())

    def test_sql_server_scripts(self):
        """Scripts without semicolons, texts run by EXEC and brackets inside comments."""
        call = 'DB_CALL 找不到唯一目標 '
        for sql, expected, gaps in (
                ("declare @x int set @x = :x select * from LOT_T where a = @x", {('TF.A', 'READS', 'LOT_T')}, []),
                ("exec('select * from LOT_T where a = ' + @x)", {('TF.A', 'READS', 'LOT_T')}, []),
                ("declare @s int; set @s = 1 execute ('update LOT_T set a = ''1'' where b = ' + @s) select 1 from STEP_T",
                 {('TF.A', 'UPDATES', 'LOT_T'), ('TF.A', 'READS', 'STEP_T')}, []),
                ("exec sp_executesql N'update LOT_T set a = @x', N'@x int', @x", {('TF.A', 'UPDATES', 'LOT_T')}, []),
                ("select * from LOT_T /* old: ) from OLD_T */ where a = (select max(a) from STEP_T) -- (",
                 {('TF.A', 'READS', 'LOT_T'), ('TF.A', 'READS', 'STEP_T')}, []),
                ("exec @rc = dbo.usp_move @lot", set(), [call+'DBO.USP_MOVE']),
                ("exec usp_a @x; exec usp_b", set(), [call+'USP_A', call+'USP_B']),
                ("execute procedure MOVE_LOT(:x)", set(), [call+'MOVE_LOT']),
                ("exec('select * from ' + @t)", set(), ['TF.A · Q.ExecSQL · 看得出是 SQL，資料表由執行期決定或無法解析。']),
                ("declare @s int exec(@s)", set(), ['TF.A · Q.ExecSQL · 看得出是 SQL，資料表由執行期決定或無法解析。'])):
            with self.subTest(sql):
                r = build({'U1.pas': unit("procedure TF.A;\nbegin\n  Q.SQL.Text := '"+sql.replace("'", "''")+"';\n  Q.ExecSQL;\nend;")})
                self.assertEqual(data(r), expected)
                self.assertEqual(sorted(g['reason'] for g in r['gap'] if 'DB_CALL' in g['reason'] or '看得出是 SQL' in g['reason']), gaps)

    def test_unknown_table_is_reported(self):
        r = build({'U1.pas': NOT_SQL['table name typed by the user']})
        self.assertTrue(any('看得出是 SQL' in g['reason'] for g in r['gap']))
        self.assertTrue(any(n['kind'] == 'QUERY' and n['status'] == 'unresolved' for n in r['knowledge']['nodes']))

    def test_unexecuted_sql_is_reported(self):
        r = build({'U1.pas': NOT_SQL['SQL is set and never executed']})
        self.assertTrue(any('沒看到執行' in g['reason'] for g in r['gap']))

    def test_data_calls_are_not_mistaken_for_logs(self):
        import delphi_text
        for name in ('DM.GetRecordEx', 'OpenRecords', 'ShowQuery', 'LogDb.ExecSQL'):
            self.assertFalse(delphi_text.quiet(name), name)
        for name in ('WriteLog', 'RecordAction', 'Memo1.ShowText', 'ShowMessage', 'Trace.Add'):
            self.assertTrue(delphi_text.quiet(name), name)

    def test_helpers(self):
        for name, (body, methods, want) in HELPERS.items():
            with self.subTest(name):
                r = build({'U1.pas': unit(body, methods)})
                self.assertEqual(data(r), want)
                self.clean(r)

    def test_registered_components_limit_the_links(self):
        """Once components are registered, an unknown receiver stays open for review."""
        r = build({'U1.pas': unit('''procedure TF.A;
begin
  try
    FDb.ExecSQL('UPDATE LOT_T SET x=1');
    Other.Send('DELETE FROM EQP_T');
  except
    raise;
  end;
end;''')}, RULES)
        self.assertEqual(data(r), UPDATES)

    def test_every_recovered_link_is_a_candidate(self):
        r = build({'U1.pas': DELPHI['with'][0]})
        self.assertEqual({e['resolution'] for e in r['edge'] if e['kind'] == 'READS'}, {'CANDIDATE'})
        query = next(n for n in r['knowledge']['nodes'] if n['kind'] == 'QUERY')
        self.assertEqual(query['status'], 'candidate')

    def test_stored_procedures(self):
        body = 'CREATE OR REPLACE PACKAGE BODY PK AS\n  PROCEDURE DO_IT(n NUMBER) IS BEGIN UPDATE LOT_T SET x=n; END;\nEND;\n/\n'
        cases = {
            'block in a string': ("  FDb.ExecSQL('BEGIN PK.DO_IT(1); END;');", 'procedure A;', ''),
            'component property': ("  with SP do begin StoredProcName := 'PK.DO_IT'; ExecProc; end;", 'procedure A;', ''),
            'name passed to a helper': ("  Call('PK.DO_IT');", 'procedure A; procedure Call(const N: string);',
                                        'procedure TF.Call(const N: string);\nbegin\n  SP.StoredProcName := N;\n  SP.ExecProc;\nend;\n'),
        }
        for name, (line, methods, extra) in cases.items():
            with self.subTest(name):
                r = build({'U1.pas': unit(extra+'procedure TF.A;\nbegin\n'+line+'\nend;', methods), 'pk.pkb': body})
                self.assertIn(('TF.A', 'DB_CALL', 'PK.DO_IT'), links(r))

    def test_calls_through_another_unit(self):
        module = '''unit DMU;
interface
type
  TDM = class
    Q: TQuery;
    procedure Save(const S: string; Quiet: Boolean = False);
  end;
var DM: TDM;
implementation
procedure TDM.Save(const S: string; Quiet: Boolean = False);
begin
  try
    Q.SQL.Text := S;
    Q.ExecSQL;
  except
    raise;
  end;
end;
end.
'''
        r = build({'DMU.pas': module, 'U1.pas': unit('''procedure TF.A;
begin
  if Assigned(DM) then DM.Save('UPDATE LOT_T SET x=1');
end;''', uses='Classes, DMU')})
        self.assertEqual(links(r), UPDATES | {('TF.A', 'CALLS', 'TDM.SAVE')})

    def test_overloads(self):
        r = build({'U1.pas': unit('''procedure TF.Fit;
begin
  Fit(not Busy);
end;
procedure TF.Fit(a: Boolean; b: Integer = 1);
begin
  Beep;
end;
procedure TF.A;
begin
  Fit; Fit(True, 2);
end;''', 'procedure A; procedure Fit; overload; procedure Fit(a: Boolean; b: Integer = 1); overload;')})
        line = {v['id']: v['start_line'] for v in r['evidence']}
        card = {c['id']: line[c['evidence_id']] for c in r['cards']}
        first, second, a = sorted(card.values())
        self.assertEqual({(card[e['src']], card[e['dst']]) for e in r['edge']}, {(first, second), (a, first), (a, second)})

    def test_one_directive_does_not_hide_the_file(self):
        body = '''procedure TF.A;
begin
  FDb.ExecSQL('UPDATE LOT_T SET x=1');
end;'''
        for name, head in {'missing include': '{$I compiler.inc}', 'expression': '{$IF CompilerVersion >= 18}\nconst V=1;\n{$IFEND}',
                           'option': '{$IFOPT D+}\nconst V=1;\n{$ENDIF}'}.items():
            with self.subTest(name):
                r = build({'U1.pas': unit(body, head=head)}, preprocess=True)
                self.assertEqual(data(r), UPDATES)
                self.assertTrue(any('前處理未完成' in g['reason'] for g in r['gap']))

    def test_one_broken_string_does_not_hide_the_file(self):
        r = build({'U1.pas': DELPHI['literal'][0]+"It's a note after the unit.\n"})
        self.assertEqual(data(r), UPDATES)
        self.assertTrue(any('字串未結束' in g['reason'] for g in r['gap']))


PLSQL = {
    'cursor FOR loop': ('''CREATE OR REPLACE PROCEDURE P AS
BEGIN
  FOR r IN (SELECT id FROM SRC_T WHERE st='A') LOOP
    INSERT INTO DST_T(id) VALUES (r.id);
    UPDATE STAT_T SET cnt=cnt+1 WHERE id=r.id;
  END LOOP;
END;
/
''', {('P', 'READS', 'SRC_T'), ('P', 'INSERTS', 'DST_T'), ('P', 'UPDATES', 'STAT_T')}),
    'cursor of the package': ('''CREATE OR REPLACE PACKAGE BODY PK AS
  CURSOR c_lot(p NUMBER) IS SELECT id FROM LOT_T l JOIN EQP_T e ON e.id=l.eqp;
  PROCEDURE a IS BEGIN FOR r IN c_lot(1) LOOP UPDATE B_T SET x=r.id; END LOOP; END a;
  PROCEDURE b IS v c_lot%ROWTYPE; BEGIN OPEN c_lot(2); FETCH c_lot INTO v; CLOSE c_lot; END b;
  PROCEDURE c IS BEGIN NULL; END c;
END;
/
''', {('PK.A', 'READS', 'LOT_T'), ('PK.A', 'READS', 'EQP_T'), ('PK.A', 'UPDATES', 'B_T'), ('PK.B', 'READS', 'LOT_T'), ('PK.B', 'READS', 'EQP_T')}),
    'nested routine keeps the rest of the package': ('''CREATE OR REPLACE PACKAGE BODY PK AS
  PROCEDURE a IS BEGIN INSERT INTO A_T(x) VALUES(1); END a;
  PROCEDURE b IS
    PROCEDURE note(m VARCHAR2) IS BEGIN INSERT INTO LOG_T(m) VALUES(m); END;
  BEGIN
    note('x'); UPDATE B_T SET x=1;
  END b;
  PROCEDURE c IS BEGIN DELETE FROM C_T; END c;
END PK;
/
''', {('PK.A', 'INSERTS', 'A_T'), ('PK.B.NOTE', 'INSERTS', 'LOG_T'), ('PK.B', 'UPDATES', 'B_T'), ('PK.C', 'DELETES', 'C_T')}),
    'one broken routine keeps its neighbours': ('''CREATE OR REPLACE PACKAGE BODY PK AS
  PROCEDURE a IS BEGIN INSERT INTO A_T(x) VALUES(1); END a;
  PROCEDURE bad IS BEGIN IF x THEN NULL; END; END bad;
  PROCEDURE c IS BEGIN DELETE FROM C_T; END c;
END;
/
''', {('PK.A', 'INSERTS', 'A_T'), ('PK.C', 'DELETES', 'C_T')}),
    'quoted names of a DDL export': ('''CREATE OR REPLACE EDITIONABLE PACKAGE BODY "FAB"."PK4" AS
  PROCEDURE a IS BEGIN INSERT INTO "FAB"."A_T"(x) VALUES(1); END a;
END PK4;
/
''', {('FAB.PK4.A', 'INSERTS', 'FAB.A_T')}),
    'trigger': ('''CREATE OR REPLACE TRIGGER TR AFTER INSERT ON SRC_T FOR EACH ROW WHEN (NEW.st='A')
BEGIN
  INSERT INTO AUDIT_T(id) VALUES(:NEW.id);
END;
/
''', {('TR', 'READS', 'SRC_T'), ('TR', 'INSERTS', 'AUDIT_T')}),
    'compound trigger': ('''CREATE OR REPLACE TRIGGER TR FOR UPDATE OF st, qty ON LOT_T COMPOUND TRIGGER
  BEFORE EACH ROW IS BEGIN IF :NEW.st<>:OLD.st THEN INSERT INTO HIST_T(x) VALUES(:NEW.st); END IF; END BEFORE EACH ROW;
  AFTER STATEMENT IS BEGIN UPDATE SUM_T SET n=n+1; END AFTER STATEMENT;
END TR;
/
''', {('TR', 'READS', 'LOT_T'), ('TR', 'INSERTS', 'HIST_T'), ('TR', 'UPDATES', 'SUM_T')}),
    'views': ('''CREATE OR REPLACE VIEW V1 AS SELECT a.id FROM SRC_T a JOIN REF_T b ON a.id=b.id;
/
CREATE MATERIALIZED VIEW MV1 REFRESH COMPLETE AS SELECT id FROM MSRC_T;
/
''', {('V1', 'READS', 'SRC_T'), ('V1', 'READS', 'REF_T'), ('MV1', 'READS', 'MSRC_T')}),
    'type body': ('''CREATE OR REPLACE TYPE BODY T_LOT AS
  MEMBER PROCEDURE save IS BEGIN UPDATE LOT_T SET x=1; END save;
END;
/
''', {('T_LOT.SAVE', 'UPDATES', 'LOT_T')}),
    'dynamic SQL by branch': ('''CREATE OR REPLACE PROCEDURE P(p NUMBER) AS s VARCHAR2(200); c SYS_REFCURSOR;
BEGIN
  s := 'SELECT * FROM LOT_';
  IF p=1 THEN s := s||'A'; ELSE s := s||'B'; END IF;
  OPEN c FOR s||' WHERE x='||TO_CHAR(p);
  EXECUTE IMMEDIATE 'TRUNCATE TABLE TMP_T';
END;
/
''', {('P', 'READS', 'LOT_A'), ('P', 'READS', 'LOT_B'), ('P', 'TRUNCATES', 'TMP_T')}),
    'dynamic name stays unknown': ('''CREATE OR REPLACE PROCEDURE P(p VARCHAR2) AS
BEGIN
  EXECUTE IMMEDIATE 'DELETE FROM LOT_'||p||' WHERE x=1';
  EXECUTE IMMEDIATE 'TRUNCATE TABLE '||p;
END;
/
''', set()),
    'multi table insert': ('''CREATE OR REPLACE PROCEDURE P AS
BEGIN
  INSERT ALL INTO A_T(x) VALUES(1) INTO B_T(x) VALUES(2) SELECT id FROM SRC_T;
END;
/
''', {('P', 'INSERTS', 'A_T'), ('P', 'INSERTS', 'B_T'), ('P', 'READS', 'SRC_T')}),
    'conditional compilation': ('''CREATE OR REPLACE PACKAGE BODY PK AS
  PROCEDURE a IS BEGIN
    $IF $$NO_OP $THEN NULL; $ELSE INSERT INTO A_T(x) VALUES(1); $END
  END a;
  PROCEDURE b IS BEGIN DELETE FROM C_T; END b;
END;
/
''', {('PK.A', 'INSERTS', 'A_T'), ('PK.B', 'DELETES', 'C_T')}),
    'Chinese names': ('''CREATE OR REPLACE PROCEDURE P AS
BEGIN
  UPDATE MES.訂單主檔 SET 數量 = 1 WHERE 編號 = 'A';
  FOR r IN (SELECT 批號 FROM 批次表) LOOP NULL; END LOOP;
END;
/
''', {('P', 'UPDATES', 'MES.訂單主檔'), ('P', 'READS', '批次表')}),
    'apostrophe in a PROMPT line': ("PROMPT Creating Ray's package\nCREATE OR REPLACE PROCEDURE P AS BEGIN UPDATE A_T SET x='it''s'; END;\n/\n",
                                    {('P', 'UPDATES', 'A_T')}),
}


class PlSql(unittest.TestCase):
    maxDiff = None

    def test_data_links(self):
        for name, (source, want) in PLSQL.items():
            with self.subTest(name):
                self.assertEqual(data(build({'x.sql': source})), want)

    def test_routines_after_a_nested_one(self):
        r = build({'x.sql': PLSQL['nested routine keeps the rest of the package'][0]})
        self.assertEqual({c['name'] for c in r['cards'] if c['type'] == 'CODE'}, {'PK.A', 'PK.B', 'PK.B.NOTE', 'PK.C'})
        self.assertIn(('PK.B', 'CALLS', 'PK.B.NOTE'), links(r))

    def test_calls_inside_expressions(self):
        r = build({'x.sql': '''CREATE OR REPLACE PACKAGE BODY PK AS
  FUNCTION chk(p NUMBER) RETURN NUMBER IS BEGIN RETURN 1; END chk;
  PROCEDURE a(p NUMBER) IS v NUMBER; BEGIN v := chk(p); END a;
  PROCEDURE b(p NUMBER) IS BEGIN IF chk(p) = 1 THEN NULL; END IF; END b;
  PROCEDURE c IS v NUMBER; BEGIN SELECT PK.CHK(id) INTO v FROM A_T; END c;
  PROCEDURE d IS BEGIN EXECUTE IMMEDIATE 'BEGIN PK.A(:1); END;' USING 1; END d;
END;
/
'''})
        self.assertEqual({x for x in links(r) if x[1] == 'CALLS'},
                         {('PK.A', 'CALLS', 'PK.CHK'), ('PK.B', 'CALLS', 'PK.CHK'), ('PK.C', 'CALLS', 'PK.CHK'), ('PK.D', 'CALLS', 'PK.A')})

    def test_inner_routine_wins_over_the_package(self):
        r = build({'x.sql': '''CREATE OR REPLACE PACKAGE BODY PK AS
  PROCEDURE w IS BEGIN NULL; END w;
  PROCEDURE a IS PROCEDURE w IS BEGIN NULL; END w; BEGIN w; END a;
  PROCEDURE b IS BEGIN w; END b;
END;
/
'''})
        self.assertEqual(links(r), {('PK.A', 'CALLS', 'PK.A.W'), ('PK.B', 'CALLS', 'PK.W')})

    def test_one_broken_string_costs_one_block(self):
        r = build({'x.sql': '''CREATE OR REPLACE PROCEDURE P1 AS BEGIN UPDATE A_T SET x=1; END;
/
CREATE OR REPLACE PROCEDURE P2 AS BEGIN UPDATE B_T SET x='broken; END;
/
CREATE OR REPLACE PROCEDURE P3 AS
BEGIN
  DELETE FROM C_T;
END;
/
'''})
        self.assertEqual(data(r), {('P1', 'UPDATES', 'A_T'), ('P3', 'DELETES', 'C_T')})
        self.assertEqual([g['start_line'] for g in r['gap'] if '略過這一段' in g['reason']], [3])
        line = {v['id']: v['start_line'] for v in r['evidence']}
        self.assertEqual({c['name']: line[c['evidence_id']] for c in r['cards'] if c['type'] == 'CODE'}, {'P1': 1, 'P3': 5})

    def test_wrapped_source_is_reported(self):
        r = build({'x.sql': 'CREATE OR REPLACE PACKAGE BODY PK wrapped\na000000\n1\nabcd\n/\n'})
        self.assertTrue(any('wrapped' in g['reason'] for g in r['gap']))

    def test_unreadable_routine_leaves_a_gap(self):
        r = build({'x.sql': PLSQL['one broken routine keeps its neighbours'][0]})
        self.assertTrue(any('BAD' in g['reason'].upper() or 'BAD' in g.get('src', '').upper() or g['start_line'] == 3 for g in r['gap']), r['gap'])


class TeamWorkspace(unittest.TestCase):
    """Git index of the shared workspace, before any component is registered."""

    def test_delphi_tables_are_indexed(self):
        import gap_review
        import jobs
        import team
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root/'repo'
            repo.mkdir()
            (repo/'U1.pas').write_text(DELPHI['with'][0], encoding='utf8')
            (repo/'U2.pas').write_text('{$IF CompilerVersion > 1}{$IFEND}\n'+unit('''procedure TF.B;
begin
  try Q.SQL.Text := 'DELETE FROM EQP_T'; Q.ExecSQL; except raise; end;
end;''', 'procedure B;', name='U2'), encoding='utf8')
            (repo/'U3.pas').write_text(unit('procedure TF.C;\nbegin\n  Q.Open;\nend;', 'procedure C;', name='U3'), encoding='utf8')
            (repo/'U3.dfm').write_text("object F: TF\n  object Q: TQuery\n    SQL.Strings = (\n      'select 1 from FORM_T')\n  end\nend\n", encoding='utf8')
            for args in (['init', '-q', '-b', 'main'], ['add', '.'],
                         ['-c', 'user.name=t', '-c', 'user.email=t@example.org', '-c', 'commit.gpgSign=false', 'commit', '-qm', 'x']):
                subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True)
            manager = jobs.Manager(root/'runs')
            hub = team.Hub(manager, gap_review.Desk(manager))
            sid = hub.dispatch(dict(action='register', name='S', site='F1', repo=str(repo), branch='main'), True)['sid']
            deadline = time.monotonic()+60
            while hub.running and time.monotonic() < deadline:
                time.sleep(.05)
            state = hub.dispatch(dict(action='state', sid=sid), True)
            self.assertEqual({c['name'] for c in state['cards'] if c['kind'] == 'DATA'}, {'LOT_T', 'EQP_T', 'FORM_T'})


if __name__ == '__main__':
    unittest.main()

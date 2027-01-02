"""SQL that a designer stored in Delphi form files (.dfm).

Every source is synthetic. Each case lists the complete set of data links, so a
wrong extra table fails the test as well as a missing one.
"""
import json
import random
import unittest

import dfm
import delphi_text
from test_legacy_sql import RULES, build, data


def pas(body='', name='uLot', cls='TfrmLot', var='frmLot', base='TForm', uses='Classes', fields='', methods='procedure A;'):
    return f'''unit {name};
interface
uses {uses};
type
  {cls} = class({base})
    {fields}
    {methods}
  end;
var {var}: {cls};
implementation
{{$R *.dfm}}
{body}
end.
'''


def form(parts, cls='TfrmLot', var='frmLot', kind='object'):
    return f'{kind} {var}: {cls}\n  Left = 0\n{parts}\nend\n'


def query(name, *rows, cls='TQuery', more='', kind='object', prop='SQL.Strings'):
    text = '\n'.join("      '"+r.replace("'", "''")+"'" for r in rows)
    return f'  {kind} {name}: {cls}\n{more}    {prop} = (\n{text})\n  end'


def a(body, var=''):
    return f'procedure TfrmLot.A;\n{var}\nbegin\n  {body}\nend;'


LOT = query('Q', 'select LOT_ID', 'from LOT_T')
READS = {('TFRMLOT.A', 'READS', 'LOT_T')}
UNSEEN = {('TFRMLOT.Q', 'READS', 'LOT_T')}     # the component has a card, no method opens it
REPORT = LOT+'\n  object R: TQuickRep\n    DataSet = Q\n  end'
UPDATE = '''  object Q: TQuery
    SQL.Strings = (
      'select * from LOT_T')
    UpdateObject = U
  end
  object U: TUpdateSQL
    ModifySQL.Strings = (
      'update LOT_T set QTY = :QTY where ID = :OLD_ID')
    InsertSQL.Strings = (
      'insert into LOT_T (ID) values (:ID)')
    DeleteSQL.Strings = (
      'delete from LOT_T where ID = :OLD_ID')
  end'''

# name: (unit, form, links)
CASES = {
    'open': (a('Q.Close; Q.Open;'), LOT, READS),
    'active': (a('Q.Active := True;'), LOT, READS),
    'close only': (a('Q.Active := False; Q.Close;'), LOT, UNSEEN),
    'state and events are only read': (a('if Assigned(Q.BeforeOpen) then Q.Active;'), LOT, UNSEEN),
    'parameters only': (a('Q.FetchParams;'), LOT, UNSEEN),
    'with': (a("with Q do begin Close; ParamByName('X').AsString := '1'; Open; end;"), LOT, READS),
    'with and an unusual member': (a('with Q do begin Close; ExecOrOpen; end;'), LOT, READS),
    'with and a function of the unit': ('function ExecOrOpen: Boolean;\nbegin\nend;\n'+a('with Q do begin Close; ExecOrOpen; end;'), LOT, {('TFRMLOT.Q', 'READS', 'LOT_T')}),
    'with and an event handler': ('procedure TfrmLot.B(D: TDataSet);\nbegin\nend;\nprocedure QueryDone(D: TDataSet);\nbegin\nend;\n'+
                                  a('with Q do begin AfterOpen := QueryDone; BeforePost := frmLot.B; end;'), LOT, {('TFRMLOT.Q', 'READS', 'LOT_T')}),
    'with and a routine of a library': (a('with Q do begin Close; SendMessage(Handle, 1, 0, 0); end;'), LOT, UNSEEN),
    'with and an in-house component': (a('with B do SendLot(1);'), query('B', 'delete from LOT_T', cls='TDbBridge', prop='Statement.Strings'), {('TFRMLOT.A', 'DELETES', 'LOT_T')}),
    'report': (a('R.Preview;'), REPORT, READS),
    'report with a layout from a file': (a("R.LoadFromFile('x.frf'); R.ShowReport;"), REPORT, READS),
    'report that is only prepared': (a("R.LoadFromFile('x.frf'); R.PrinterSetup; R.SaveToFile('y.frf');"), REPORT, UNSEEN),
    'with and a string function': (a('with Q do Delete(S, 1, 2);', 'var S: string;'), UPDATE, {('TFRMLOT.Q', 'READS', 'LOT_T'), *(('TFRMLOT.U', k, 'LOT_T') for k in ('INSERTS', 'UPDATES', 'DELETES'))}),
    'own variable': (a('frmLot.Q.Open;'), LOT, READS),
    'alias': (a('L := Q; L.Open;', 'var L: TQuery;'), LOT, READS),
    'variable set to something else': (a('Q := Other; Q.Open;'), LOT, {('TFRMLOT.Q', 'READS', 'LOT_T')}),
    'local variable hides the component': (a('Make(Q); Q.Open;', 'var Q: TQuery;'), LOT, {('TFRMLOT.Q', 'READS', 'LOT_T')}),
    'line added': (a("Q.SQL.Add('where exists (select 1 from HOLD_T)'); Q.Open;"), LOT, READS | {('TFRMLOT.A', 'READS', 'HOLD_T')}),
    'line replaced': (a("Q.SQL[1] := 'from HIST_T'; Q.Open;"), LOT, {('TFRMLOT.A', 'READS', 'HIST_T')}),
    'line replaced in one branch': (a("if B then Q.SQL.Strings[1] := 'from HIST_T'; Q.Open;"), LOT, READS | {('TFRMLOT.A', 'READS', 'HIST_T')}),
    'line inserted': (a("Q.SQL.Insert(2, ', STEP_T'); Q.Open;"), query('Q', 'select LOT_ID', 'from LOT_T', 'where A = 1'),
                      READS | {('TFRMLOT.A', 'READS', 'STEP_T')}),
    'line removed': (a("Q.SQL.Delete(1); Q.SQL.Add('from HIST_T'); Q.Open;"), LOT, {('TFRMLOT.A', 'READS', 'HIST_T')}),
    'loaded from a file': (a("Q.SQL.LoadFromFile('x.sql'); Q.Open;"), LOT, set()),
    'template': (a("Q.SQL.Text := StringReplace(Q.SQL.Text, '#TAB#', 'HIST_T', [rfReplaceAll]); Q.Open;"), query('Q', 'select * from #TAB#'),
                 {('TFRMLOT.A', 'READS', 'HIST_T')}),
    'format': (a("Q.SQL.Text := Format(Q.SQL.Text, ['2020']); Q.Open;"), query('Q', 'select * from HIST_%s'), {('TFRMLOT.A', 'READS', 'HIST_2020')}),
    'replaced': (a("Q.SQL.Text := 'select 1 from NEW_T'; Q.Open;"), LOT, {('TFRMLOT.A', 'READS', 'NEW_T')}),
    'replaced after opening': (a("Q.Open; Q.SQL.Text := 'select 1 from NEW_T'; Q.Open;"), LOT, READS | {('TFRMLOT.A', 'READS', 'NEW_T')}),
    'replaced by a helper': (a("GetRec(Q, 'select 1 from NEW_T');"), LOT, {('TFRMLOT.A', 'READS', 'NEW_T')}),
    'copied to another query': (a('R.SQL.Assign(Q.SQL); R.Open;', 'var R: TQuery;'), LOT, READS),
    'memo as a store': (a('R.SQL.Text := M.Lines.Text; R.Open;', 'var R: TQuery;'), query('M', 'select 1 from MEMO_T', cls='TMemo', prop='Lines.Strings'),
                        {('TFRMLOT.A', 'READS', 'MEMO_T')}),
    'text for display': (a('M.Show;'), query('M', 'select 1 from MEMO_T', cls='TMemo', prop='Lines.Strings')+
                         "\n  object L: TLabel\n    Caption = 'select 1 from CAPTION_T'\n    Hint = 'delete from HINT_T'\n  end", set()),
    'update component': (a('Q.ApplyUpdates;'), UPDATE, {('TFRMLOT.Q', 'READS', 'LOT_T'), *(('TFRMLOT.A', k, 'LOT_T') for k in ('INSERTS', 'UPDATES', 'DELETES'))}),
    'post': (a('Q.Open; Q.Post;'), UPDATE, READS | {('TFRMLOT.A', 'INSERTS', 'LOT_T'), ('TFRMLOT.A', 'UPDATES', 'LOT_T'), ('TFRMLOT.U', 'DELETES', 'LOT_T')}),
    'changed row': (a('Q.Open; Q.Edit; Q.Post;'), UPDATE, READS | {('TFRMLOT.A', 'UPDATES', 'LOT_T'), *(('TFRMLOT.U', k, 'LOT_T') for k in ('INSERTS', 'DELETES'))}),
    'changed row in a with': (a('Q.Open; with Q do begin Edit; Post; end;'), UPDATE, READS | {('TFRMLOT.A', 'UPDATES', 'LOT_T'), *(('TFRMLOT.U', k, 'LOT_T') for k in ('INSERTS', 'DELETES'))}),
    'new row': (a('Q.Open; Q.Append; Q.Post;'), UPDATE, READS | {('TFRMLOT.A', 'INSERTS', 'LOT_T'), *(('TFRMLOT.U', k, 'LOT_T') for k in ('UPDATES', 'DELETES'))}),
    'saved row is read again': (a('Q.ApplyUpdates;'), LOT.replace('  end', '    UpdateObject = U\n  end')+
                                "\n  object U: TUpdateSQL\n    RefreshSQL.Strings = (\n      'select 1 from VIEW_T')\n  end",
                                {('TFRMLOT.Q', 'READS', 'LOT_T'), ('TFRMLOT.A', 'READS', 'VIEW_T')}),
    'removed row': (a('Q.Open; Q.Delete;'), UPDATE, READS | {('TFRMLOT.A', 'DELETES', 'LOT_T'), *(('TFRMLOT.U', k, 'LOT_T') for k in ('UPDATES', 'INSERTS'))}),
    'client dataset': (a('C.Open;'), LOT+'''
  object P: TDataSetProvider
    DataSet = Q
  end
  object C: TClientDataSet
    ProviderName = 'P'
  end''', READS),
    'client dataset with new text': (a("Q.SQL.Text := 'select 1 from NEW_T'; C.Open;"), LOT+'''
  object P: TDataSetProvider
    DataSet = Q
  end
  object C: TClientDataSet
    ProviderName = 'P'
  end''', {('TFRMLOT.A', 'READS', 'NEW_T')}),
    'through a data source': (a('S.DataSet.Open;'), LOT+'\n  object S: TDataSource\n    DataSet = Q\n  end', READS),
    'command text': (a('Q.Execute;'), "  object Q: TADOCommand\n    CommandText = \n      'update LOT_T set '#13#10'QTY = 1 ' +\n      'where ID = 2'\n  end", {('TFRMLOT.A', 'UPDATES', 'LOT_T')}),
    'text of an inner dataset': (a('D.Open;'), "  object D: TSimpleDataSet\n    DataSet.CommandText = 'select 1 from LOT_T'\n  end", READS),
    'new text of an inner dataset': (a("D.DataSet.CommandText := 'select 1 from NEW_T'; D.Open;"),
                                     "  object D: TSimpleDataSet\n    DataSet.CommandText = 'select 1 from LOT_T'\n  end", {('TFRMLOT.A', 'READS', 'NEW_T')}),
    'command text names a table': (a('Q.Open;'), "  object Q: TADODataSet\n    CommandText = 'LOT_T'\n    CommandType = cmdTable\n  end", READS),
    'table component': (a('T.Open;'), "  object T: TTable\n    TableName = 'LOT_T'\n  end", READS),
    'table name set in code': (a("T.TableName := 'NEW_T'; T.Open;"), "  object T: TTable\n    TableName = 'LOT_T'\n  end", {('TFRMLOT.A', 'READS', 'NEW_T')}),
    'table of a part of the component': (a("B.Send('x');"), "  object B: TUserControl\n    LogTable.TableName = 'LOT_T'\n  end", set()),
    'in-house component that only logs': (a("B.WriteLog('x');"), query('B', 'delete from LOT_T', cls='TDbBridge', prop='Statement.Strings'),
                                          {('TFRMLOT.B', 'DELETES', 'LOT_T')}),
    'memory table': (a('T.Open;'), "  object T: TkbmMemTable\n    TableName = 'LOT_T'\n  end", set()),
    'in-house component': (a('B.Go;'), query('B', 'delete from LOT_T', cls='TDbBridge', prop='Statement.Strings'), {('TFRMLOT.A', 'DELETES', 'LOT_T')}),
    'character codes': (a('Q.Open;'), "  object Q: TQuery\n    SQL.Strings = (\n      'select * from '#25209#27425' where A = '#39'x'#39)\n  end", {('TFRMLOT.A', 'READS', '批次')}),
    'insert or update': (a('Q.ExecSQL;'), query('Q', 'update or insert into LOT_T (A) values (1)'), {('TFRMLOT.A', 'INSERTS', 'LOT_T')}),
    'same text twice': (a('Q.Open; R.Open;'), LOT+'\n'+LOT.replace('object Q', 'object R'), READS),
    'macro as table name': (a('Q.Open;'), query('Q', 'select * from &TAB, LOT_T'), READS),
    'collection of scripts': (a('X.ExecuteAll;'), """  object X: TFDScript
    SQLScripts = <
      item
        Name = 'one'
        SQL.Strings = (
          'delete from LOT_T;')
      end
      item
        SQL.Strings = (
          'delete from HOLD_T;')
      end>
  end""", {('TFRMLOT.A', 'DELETES', 'LOT_T'), ('TFRMLOT.A', 'DELETES', 'HOLD_T')}),
}


class FormFiles(unittest.TestCase):
    maxDiff = None

    def reasons(self, r):
        return [g['reason'] for g in r['gap']]

    def test_components(self):
        for name, (body, parts, expected) in CASES.items():
            for rules in ((), RULES):       # before and after components are registered
                with self.subTest(name, registered=bool(rules)):
                    r = build({'uLot.pas': pas(body), 'uLot.dfm': form(parts)}, rules)
                    # A helper in another unit has to be registered before its text counts.
                    self.assertEqual(data(r), set() if rules and name == 'replaced by a helper' else expected)

    def test_other_parser(self):
        import parser_port
        for name in ('open', 'line added', 'replaced', 'close only'):
            body, parts, expected = CASES[name]
            with self.subTest(name):
                r = build({'uLot.pas': pas(body), 'uLot.dfm': form(parts)}, parser='ast', parser_version=parser_port.BUILD['ast'])
                self.assertEqual(data(r), expected)
                self.assertTrue(all('SQL.Strings' not in (c['fields'].get('signature_raw') or '') for c in r['cards']))

    def test_evidence_shows_the_table(self):
        """qryLot.Open does not prove which table is read. The rows of the form do."""
        r = build({'uLot.pas': pas(a('Q.Open;')), 'uLot.dfm': form(LOT)})
        edge = next(e for e in r['edge'] if e['kind'] == 'READS')
        ev = {e['id']: e for e in r['evidence']}[edge['evidence_id']]
        self.assertEqual((ev['path'], ev['start_line'], ev['end_line']), ('uLot.dfm', 4, 6))
        self.assertIn('LOT_T', ev['snippet'])
        self.assertEqual((edge['resolution'], edge['literal']), ('CANDIDATE', 'LOT_T · uLot.pas:15'))
        found = next(n for n in r['knowledge']['nodes'] if n['kind'] == 'QUERY')
        self.assertEqual((found['file'], found['name']), ('uLot.pas', 'Q.Open · TfrmLot.A'))
        self.assertIn('SQL 寫在表單檔 uLot.dfm 第 4 行', found['reasons'])
        nodes = {n['id']: n for n in r['knowledge']['nodes']}
        self.assertTrue(any(nodes[e['src']]['kind'] == 'QUERY' and nodes[e['dst']]['name'] == 'LOT_T' for e in r['knowledge']['edges']))
        self.assertFalse([i for i in r['knowledge']['issues'] if i['group'] == 'inventory'])
        self.assertFalse([x for x in self.reasons(r) if '僅完成全文切片' in x])

    def test_two_components_with_the_same_text(self):
        """One link is enough. Both statements still appear, so that no row of the form looks forgotten."""
        r = build({'uLot.pas': pas(a('Q.Open; R.Open; Q.Close; Q.Open;')), 'uLot.dfm': form(LOT+'\n'+LOT.replace('object Q', 'object R'))})
        self.assertEqual(data(r), READS)
        self.assertEqual(sorted(n['name'] for n in r['knowledge']['nodes'] if n['kind'] == 'QUERY'), ['Q.Open · TfrmLot.A', 'R.Open · TfrmLot.A'])
        self.assertFalse([i for i in r['knowledge']['issues'] if i['group'] == 'inventory'])

    def test_component_card(self):
        """Nobody opens the query in code. The component is the source, not a step and not a call target."""
        for more, note in (('', '沒看到開啟這個元件的程式'), ('    Active = True\n', '表單載入時自動開啟')):
            r = build({'uLot.pas': pas(a('Beep;')), 'uLot.dfm': form(query('Q', 'select 1 from LOT_T', more=more))})
            card = next(c for c in r['cards'] if c['name'] == 'TfrmLot.Q')
            self.assertEqual((card['type'], card['fields']['kind'], card['fields']['language']), ('CODE', 'component', 'Delphi'))
            self.assertEqual(data(r), {('TFRMLOT.Q', 'READS', 'LOT_T')})
            node = next(n for n in r['knowledge']['nodes'] if n['kind'] == 'QUERY')
            self.assertTrue(any(x.startswith(note) for x in node['reasons']), node['reasons'])
            self.assertFalse([n for n in r['knowledge']['nodes'] if n['kind'] == 'FEATURE' and n['name'] == 'TfrmLot.Q'])

    def test_login_is_never_quoted(self):
        parts = '''  object D: TDatabase
    Params.Strings = (
      'USER NAME=scott'
      'PASSWORD=tiger-secret')
  end
  object Q: TADOQuery
    ConnectionString = 'Provider=X;Password=tiger-secret'
    SQL.Strings = (
      'select 1 from LOT_T')
  end
  object B: TDbBridge
    LoadSQL.Strings = (
      'select 1 from STEP_T')
    Password = 'tiger-secret'
    SaveSQL.Strings = (
      'select 1 from HOLD_T')
  end'''
        r = build({'uLot.pas': pas(a('Beep;')), 'uLot.dfm': form(parts)})
        self.assertEqual({x[2] for x in data(r)}, {'LOT_T', 'STEP_T', 'HOLD_T'})
        self.assertNotIn('tiger', json.dumps([r['evidence'], r['cards'], r['edge']]))
        self.assertNotIn('tiger', json.dumps(r['knowledge']))
        # One statement made of two components. The rows between them are not evidence.
        parts = [query(n, 'select 1 from '+t, cls='TMemo', prop='Lines.Strings') for n, t in (('M', 'LOT_T'), ('N', 'HOLD_T'))]
        login = "  object D: TDatabase\n    Params.Strings = (\n      'PASSWORD=tiger-secret')\n  end"
        r = build({'uLot.pas': pas(a("R.SQL.Text := M.Lines.Text + ' union ' + N.Lines.Text; R.Open;", 'var R: TQuery;')),
                   'uLot.dfm': form('\n'.join((parts[0], login, parts[1])))})
        self.assertEqual({x[2] for x in data(r)}, {'LOT_T', 'HOLD_T'})
        self.assertNotIn('tiger', json.dumps(r['evidence']))

    def test_replaced_text_is_reported(self):
        r = build({'uLot.pas': pas(a("Q.SQL.Text := 'select 1 from NEW_T'; Q.Open;")), 'uLot.dfm': form(LOT)})
        self.assertIn('TfrmLot.Q · TfrmLot.A 會先換掉表單裡的 SQL 再執行，未建立關聯。', self.reasons(r))
        self.assertFalse([c for c in r['cards'] if c['name'] == 'TfrmLot.Q'])

    def test_unknown_table_is_reported(self):
        r = build({'uLot.pas': pas(a('Q.Open;')), 'uLot.dfm': form(query('Q', 'delete from &TAB'))})
        self.assertEqual(data(r), set())
        self.assertTrue([x for x in self.reasons(r) if '資料表由執行期決定' in x])

    @staticmethod
    def unknown(r):
        return sorted((n['name'], n['sql'], *n['reasons']) for n in r['knowledge']['nodes'] if n['kind'] == 'QUERY' and n['status'] == 'unresolved')

    def test_a_command_that_is_no_query(self):
        """CommandText can hold anything. What it means may only be known to the server, or to another program."""
        told = '執行的語句不是可解析的查詢或增刪改'
        for kind in ('', 'cmdUnknown', 'cmdText', 'cmdFile'):
            parts = "  object Q: TADODataSet\n    CommandText = 'GET_LOT'\n"+f'    CommandType = {kind}\n'*bool(kind)+'  end'
            for body, name in (('Beep;', 'CommandText · TfrmLot.Q'), ('Q.Open;', 'Q.Open · TfrmLot.A')):
                with self.subTest(kind, body=body):
                    r = build({'uLot.pas': pas(a(body)), 'uLot.dfm': form(parts)})
                    self.assertEqual((data(r), self.unknown(r)), (set(), [(name, 'GET_LOT', told)]))
        # One path replaces it, and the other one still sends it.
        r = build({'uLot.pas': pas(a("if Tag = 1 then Q.CommandText := 'select 1 from LOT_T'; Q.Open;")), 'uLot.dfm': form(parts)})
        self.assertEqual((data(r), self.unknown(r)), (READS, [('Q.Open · TfrmLot.A', 'GET_LOT', told)]))

    def test_names_that_nobody_can_read(self):
        """A table or a routine that is only known at run time stays visible beside the one that is known."""
        parts = "  object T: TTable\n    TableName = 'LOT_T'\n  end\n  object P: TStoredProc\n    StoredProcName = 'GET_LOT'\n  end"
        table, routine = ('T.Open · TfrmLot.A', '資料表名稱由執行期決定或無法解析'), ('P.StoredProcName · TfrmLot.A', '程序名稱由執行期決定或無法解析')
        for body, found, unknown in (
                ('if Tag = 1 then T.TableName := Edit1.Text; T.Open;', READS, [(table, '⟨?⟩')]),
                ('T.TableName := Edit1.Text; T.Open;', set(), [(table, '⟨?⟩')]),
                ("T.TableName := 'LOT_' + Edit1.Text; T.Open;", set(), [(table, 'LOT_⟨?⟩')]),
                ("if Tag = 1 then T.TableName := 'Lot Details'; T.Open;", READS, [(table, 'Lot Details')]),
                ("T.TableName := ''; T.Open;", set(), []),
                ('T.Open;', READS, []),
                ('P.StoredProcName := Edit1.Text; P.ExecProc;', set(), [(routine, '⟨?⟩')]),
                ("if Tag = 1 then P.StoredProcName := 'GET_' + Edit1.Text else P.StoredProcName := 'GET_LOT'; P.ExecProc;", {('TFRMLOT.A', 'DB_CALL', 'GET_LOT')}, [(routine, 'GET_⟨?⟩')])):
            with self.subTest(body):
                r = build({'uLot.pas': pas(a(body)), 'uLot.dfm': form(parts), 'p.sql': 'CREATE OR REPLACE PROCEDURE GET_LOT IS\nBEGIN\nNULL;\nEND;\n/\n'})
                linked = {x for x in data(r) if x[0] == 'TFRMLOT.A'}
                self.assertEqual((linked, self.unknown(r)), (found, [(who, text, why) for (who, why), text in unknown]))
        # The caller knows the name, and lists what it does not know.
        run = 'procedure TfrmLot.Run(const AName: string);\nbegin\n  P.StoredProcName := AName;\n  P.ExecProc;\nend;\n'
        for call, unknown in (("Run('GET_LOT');", []), ('Run(Edit1.Text);', [('Run · TfrmLot.A', '⟨?⟩', routine[1])]), ('Beep;', [('P.StoredProcName · TfrmLot.Run', '⟨?⟩', routine[1])])):
            with self.subTest(call):
                r = build({'uLot.pas': pas(run+a(call), methods='procedure Run(const AName: string); procedure A;'), 'uLot.dfm': form(parts)})
                self.assertEqual(self.unknown(r), unknown)
        # Nobody opens them, and the form itself holds no usable name.
        r = build({'uLot.pas': pas(a('Beep;')), 'uLot.dfm': form(parts.replace('LOT_T', 'Lot Details').replace('GET_LOT', 'dbo."Get Lot"'))})
        self.assertEqual(self.unknown(r), [('StoredProcName · TfrmLot.P', 'dbo."Get Lot"', routine[1]), ('TableName · TfrmLot.T', 'Lot Details', table[1])])

    def test_rows_of_a_routine(self):
        """FROM ROUTINE(..) has no table. An unknown routine is reported by name."""
        files = {'uLot.pas': pas(a('Q.Open;')), 'uLot.dfm': form(query('Q', "select trim(both ' ' from upper(P.A)) from GET_LOTS(:ID) P"))}
        r = build(files)
        self.assertEqual(data(r), set())
        self.assertEqual([x for x in self.reasons(r) if 'DB_CALL' in x], ['DB_CALL 找不到唯一目標 GET_LOTS'])
        r = build({**files, 'f.sql': 'CREATE OR REPLACE FUNCTION GET_LOTS(ID NUMBER) RETURN T IS\nBEGIN\nRETURN NULL;\nEND;\n/\n'})
        self.assertEqual(data(r), {('TFRMLOT.A', 'DB_CALL', 'GET_LOTS')})

    def test_stored_procedures(self):
        body = 'CREATE OR REPLACE PACKAGE BODY PKG_LOT IS\nPROCEDURE MOVE_LOT IS\nBEGIN\nUPDATE LOT_T SET A=1;\nEND;\nEND;\n/\n'
        for parts in ("    StoredProcName = 'PKG_LOT.MOVE_LOT;1'", "    ProcedureName = 'MES.PKG_LOT.MOVE_LOT'",
                      "    PackageName = 'PKG_LOT'\n    StoredProcName = 'MOVE_LOT'"):
            with self.subTest(parts):
                r = build({'uLot.pas': pas(a('P.ExecProc;')), 'uLot.dfm': form('  object P: TStoredProc\n'+parts+'\n  end'), 'p.sql': body})
                self.assertEqual(data(r), {('TFRMLOT.A', 'DB_CALL', 'PKG_LOT.MOVE_LOT'), ('PKG_LOT.MOVE_LOT', 'UPDATES', 'LOT_T')})

    def test_data_module(self):
        """DM.Q belongs to another unit. The variable, its type and WITH all lead there."""
        module = {'uDM.pas': pas(name='uDM', cls='TDM', var='DM', base='TDataModule', methods=''), 'uDM.dfm': form(LOT, 'TDM', 'DM')}
        for body, var in (('DM.Q.Open;', ''), ('uDM.DM.Q.Open;', ''), ('with DM do begin Q.Close; Q.Open; end;', ''),
                          ('with DM, Q do Open;', ''), ('M := TDM.Create(nil); M.Q.Open;', 'var M: TDM;')):
            with self.subTest(body):
                r = build({**module, 'uLot.pas': pas(a(body, var), uses='uDM'), 'uLot.dfm': form('')})
                self.assertEqual(data(r), READS)
        # A report that reads the query of the data module, and a method that the project added to the query class.
        r = build({**module, 'uLot.pas': pas(a('R.Preview;'), uses='uDM'), 'uLot.dfm': form('  object R: TQuickRep\n    DataSet = DM.Q\n  end')})
        self.assertEqual(data(r), READS)
        helper = 'unit uHelp;\ninterface\ntype TQueryHelper = class helper for TQuery\n  procedure ExecOrOpen;\nend;\nimplementation\nprocedure TQueryHelper.ExecOrOpen;\nbegin\n  Open;\nend;\nend.\n'
        r = build({**module, 'uHelp.pas': helper, 'uLot.pas': pas(a('with DM.Q do begin Close; ExecOrOpen; end;'), uses='uDM, uHelp'), 'uLot.dfm': form('')})
        self.assertEqual(data(r), READS)
        # A component of the same name in the own form is another one.
        r = build({**module, 'uLot.pas': pas(a('Q.Open;'), uses='uDM'), 'uLot.dfm': form(query('Q', 'select 1 from OWN_T'))})
        self.assertEqual(data(r), {('TFRMLOT.A', 'READS', 'OWN_T'), ('TDM.Q', 'READS', 'LOT_T')})

    def test_same_form_in_two_folders(self):
        files = {}
        for folder, table in (('v1', 'OLD_T'), ('v2', 'NEW_T')):
            files[folder+'/uLot.pas'] = pas(a('Q.Open;'))
            files[folder+'/uLot.dfm'] = form(query('Q', 'select 1 from '+table))
        r = build(files)
        ev = {e['id']: e['path'] for e in r['evidence']}
        card = {c['id']: ev[c['evidence_id']] for c in r['cards']}
        name = {c['id']: c['name'] for c in r['cards']}
        self.assertEqual({(card[e['src']], name[e['dst']]) for e in r['edge']}, {('v1/uLot.pas', 'OLD_T'), ('v2/uLot.pas', 'NEW_T')})
        # Two programs in one repository, each with its own data module. The unit stands in a folder below.
        files = {'Shop/forms/uLot.pas': pas(a('DM.Q.Open;'), uses='uDM')}
        for folder, table in (('Office', 'OLD_T'), ('Shop', 'NEW_T')):
            files[folder+'/data/uDM.pas'] = pas(name='uDM', cls='TDM', var='DM', base='TDataModule', methods='')
            files[folder+'/data/uDM.dfm'] = form(query('Q', 'select 1 from '+table), 'TDM', 'DM')
        self.assertEqual(data(build(files)), {('TFRMLOT.A', 'READS', 'NEW_T'), ('TDM.Q', 'READS', 'OLD_T')})
        # The copy beside the unit wins over copies in folders below it, also at the top of the repository.
        top = {'uLot.pas': pas(a('DM.Q.Open;'), uses='uDM'), 'uDM.dfm': form(query('Q', 'select 1 from TOP_T'), 'TDM', 'DM'),
               'old/uDM.dfm': form(query('Q', 'select 1 from OLD_T'), 'TDM', 'DM')}
        self.assertEqual(data(build(top)), {('TFRMLOT.A', 'READS', 'TOP_T'), ('TDM.Q', 'READS', 'OLD_T')})
        files['main/uLot.pas'] = files.pop('Shop/forms/uLot.pas')       # equally far from both
        self.assertEqual(data(build(files)), {('TDM.Q', 'READS', 'NEW_T'), ('TDM.Q', 'READS', 'OLD_T')})

    def test_parent_form(self):
        base = {'uBase.pas': pas('procedure TfrmBase.Load;\nbegin\n  Q.Open;\nend;', 'uBase', 'TfrmBase', 'frmBase', methods='procedure Load;'),
                'uBase.dfm': form('  object Q: TQuery\n  end\n'+query('H', 'select 1 from HIST_T'), 'TfrmBase', 'frmBase')}
        child = dict(base='TfrmBase', uses='uBase')
        # The child opens a component whose SQL stands in the parent form.
        r = build({**base, 'uLot.pas': pas(a('H.Open;'), **child), 'uLot.dfm': form('  inherited H: TQuery\n  end', kind='inherited')})
        self.assertEqual(data(r), {('TFRMLOT.A', 'READS', 'HIST_T')})
        # The parent opens a component whose SQL stands in the child form.
        r = build({**base, 'uLot.pas': pas(a('Beep;'), **child), 'uLot.dfm': form(query('Q', 'select 1 from LOT_T', kind='inherited'), kind='inherited')})
        self.assertEqual(data(r), {('TFRMLOT.Q', 'READS', 'LOT_T'), ('TFRMBASE.H', 'READS', 'HIST_T')})
        notes = [x for n in r['knowledge']['nodes'] if n['kind'] == 'QUERY' for x in n['reasons']]
        self.assertIn('由父表單的 TfrmBase.Load 開啟', notes)

    def test_parent_form_that_handles_every_table(self):
        """The parent opens and saves through its data source. Each child only stores other SQL."""
        base = {'uBase.pas': pas('procedure TfrmBase.Load;\nbegin\n  S.DataSet.Open;\nend;\nprocedure TfrmBase.Save;\nbegin\n  Q.ApplyUpdates;\nend;',
                                 'uBase', 'TfrmBase', 'frmBase', methods='procedure Load; procedure Save;'),
                'uBase.dfm': form('  object S: TDataSource\n    DataSet = Q\n  end\n  object Q: TQuery\n    UpdateObject = U\n  end\n  object U: TUpdateSQL\n  end',
                                  'TfrmBase', 'frmBase')}
        parts = query('Q', 'select 1 from LOT_T', kind='inherited')+"""
  inherited U: TUpdateSQL
    RefreshSQL.Strings = (
      'select 2 from LOT_T')
    ModifySQL.Strings = (
      'update LOT_T set A = 1')
  end"""
        r = build({**base, 'uLot.pas': pas(a('Beep;'), base='TfrmBase', uses='uBase'), 'uLot.dfm': form(parts, kind='inherited')})
        self.assertEqual(data(r), {('TFRMLOT.Q', 'READS', 'LOT_T'), ('TFRMLOT.U', 'READS', 'LOT_T'), ('TFRMLOT.U', 'UPDATES', 'LOT_T')})
        notes = [(n['name'], n['reasons'][-1]) for n in r['knowledge']['nodes'] if n['kind'] == 'QUERY']
        self.assertEqual(sorted(notes), [('ModifySQL.Strings · TfrmLot.U', '由父表單的 TfrmBase.Save 儲存資料列時送出'),
            ('RefreshSQL.Strings · TfrmLot.U', '由父表單的 TfrmBase.Save 儲存資料列時送出'), ('SQL.Strings · TfrmLot.Q', '由父表單的 TfrmBase.Load 開啟')])
        # The child changes the update component only. Its own code saves through the inherited query.
        only = parts[parts.index('  inherited U'):]
        r = build({**base, 'uLot.pas': pas(a('Q.ApplyUpdates;'), base='TfrmBase', uses='uBase'), 'uLot.dfm': form(only, kind='inherited')})
        self.assertEqual(data(r), {('TFRMLOT.A', 'READS', 'LOT_T'), ('TFRMLOT.A', 'UPDATES', 'LOT_T')})

    def test_frame(self):
        frame = {'uFra.pas': pas('procedure TFra.B;\nbegin\n  Q.Open;\nend;', 'uFra', 'TFra', 'Fra', 'TFrame', methods='procedure B;'),
                 'uFra.dfm': form(LOT, 'TFra', 'Fra')}
        r = build({**frame, 'uLot.pas': pas(a('F1.Q.Open;'), uses='uFra'), 'uLot.dfm': form('  inline F1: TFra\n    Left = 1\n  end')})
        self.assertEqual(data(r), READS | {('TFRA.B', 'READS', 'LOT_T')})
        inner = '  inline F1: TFra\n'+query('Q', 'select 1 from OWN_T', kind='inherited').replace('\n', '\n  ').replace('  inherited', '    inherited')+'\n  end'
        r = build({**frame, 'uLot.pas': pas(a('F1.Q.Open;'), uses='uFra'), 'uLot.dfm': form(inner)})
        self.assertEqual(data(r), {('TFRMLOT.A', 'READS', 'OWN_T'), ('TFRA.B', 'READS', 'LOT_T')})

    def test_opened_by_a_helper(self):
        """The helper that opens its parameter is not the reader. The method that passes the component is."""
        helper = '''procedure Reopen(D: TDataSet);
begin
  D.Close; D.Open;
end;
procedure Twice(D: TDataSet);
begin
  Reopen(D);
end;
procedure Shut(D: TDataSet);
begin
  D.Close;
end;
'''
        for call, expected in (('Reopen(Q);', READS), ('Twice(Q);', READS), ('OpenAll(Q);', READS), ('Shut(Q);', {('TFRMLOT.Q', 'READS', 'LOT_T')})):
            with self.subTest(call):
                self.assertEqual(data(build({'uLot.pas': pas(helper+a(call)), 'uLot.dfm': form(LOT)})), expected)

    def test_set_in_one_method_and_opened_in_another(self):
        """The text of the form is only one of the statements that the second method may run."""
        body = a("Q.SQL.Text := 'select 1 from NEW_T';")+'\nprocedure TfrmLot.B;\nbegin\n  Q.Open;\nend;'
        r = build({'uLot.pas': pas(body, methods='procedure A; procedure B;'), 'uLot.dfm': form(LOT)})
        self.assertEqual(data(r), {('TFRMLOT.A', 'READS', 'NEW_T'), ('TFRMLOT.B', 'READS', 'LOT_T')})

    def test_a_method_that_only_names_the_component(self):
        body = a('Q.Close; Q.First; if Q.IsEmpty then Beep;')+'\nprocedure TfrmLot.B;\nbegin\n  Q.Open;\nend;'
        r = build({'uLot.pas': pas(body, methods='procedure A; procedure B;'), 'uLot.dfm': form(LOT)})
        self.assertEqual(data(r), {('TFRMLOT.B', 'READS', 'LOT_T')})
        self.assertFalse([x for x in self.reasons(r) if '設定了 SQL' in x])

    def test_broken_and_binary_forms(self):
        good = {'uLot.pas': pas(a('Q.Open;'))}
        r = build({**good, 'uLot.dfm': form(LOT)[:-6]})
        self.assertEqual(data(r), set())
        self.assertTrue([x for x in self.reasons(r) if '文字 DFM 結構不完整' in x])
        for text in ('item\n  Active = True\nend\n', 'item\n  DataSet = Q\n'+form(LOT), form(LOT).split('\n', 1)[1]):     # the first rows are gone
            with self.subTest(text):
                self.assertEqual(data(build({**good, 'uLot.dfm': text})), set())

    def test_damaged_text(self):
        """A quote that never ends hides the table. The method reports it."""
        r = build({'uLot.pas': pas(a('Q.Open;')), 'uLot.dfm': form(query('Q', "select 'A as B", 'from LOT_T'))})
        self.assertEqual(data(r), set())
        self.assertTrue([x for x in self.reasons(r) if '看得出是 SQL' in x])
        r = build({'uLot.pas': pas(a('Q.Open;')), 'uLot.dfm': form(query('Q', 'select SEQ.NEXTVAL from DUAL'))})
        self.assertFalse([x for x in self.reasons(r) if '看得出是 SQL' in x])

    def test_reader(self):
        rows = '''object F: TF
  Picture.Data = {
    0A544A5045
    4749}
  Font.Name = 'Tahoma'
  object Q: TQuery
    ParamData = <
      item
        Name = 'select 1 from X_T'
      end>
    SQL.Strings = (
      'select '#39'a+b'#39', x +'
      '  y from ' +
        'LOT_T'
      ')')
    object QX: TStringField
    end
  end
end'''.split('\n')
        found = dfm.read('f.dfm', rows, delphi_text.is_sql)
        text = found.parts['q'].texts['sql']
        self.assertEqual((text.value, text.first, text.last), ("select 'a+b', x +\n  y from LOT_T\n)\n", 11, 15))
        self.assertEqual(set(found.parts), {'q'})
        self.assertIsNone(dfm.read('f.dfm', rows[:-1], delphi_text.is_sql))

    def stored(self, value):
        """What the reader takes from CommandText, written as in the file."""
        rows = form(f'  object Q: TADOQuery\n    CommandText = {value}\n  end').split('\n')
        return dfm.read('f.dfm', rows, delphi_text.is_sql).parts['q'].texts['commandtext'].value[:-1]

    def reads(self, value):
        return data(build({'uLot.pas': pas(a('Q.Open;')), 'uLot.dfm': form(f'  object Q: TADOQuery\n    CommandText = {value}\n  end')}))

    def test_line_breaks(self):
        """#13 alone separates two words like #13#10. Without it LOT_T and the word behind it were one name."""
        for code in ('#13#10', '#13', '#10', '#$D', '#$0D#$0A', '#13 +\n      #10', '#13 +\n      '):
            with self.subTest(code):
                self.assertEqual(self.stored(f"'from LOT_T'{code}'where A = 1'"), 'from LOT_T\nwhere A = 1')
                self.assertEqual(self.reads(f"'select LOT_ID from LOT_T'{code}'where A = 1'"), READS)
                self.assertEqual(self.reads(f"'select LOT_ID -- the lot'{code}'from LOT_T'"), READS)
        self.assertEqual(self.stored("'A'#13#13#10#10'B'#9'C'#13"), 'A\n\n\nB\tC\n')
        r = build({'uLot.pas': pas(a('Q.Open;')), 'uLot.dfm': form(query('Q', "select LOT_ID from LOT_T'#13'where A = 1", 'and B = 2').replace("''", "'"))})
        self.assertEqual(data(r), READS)
        for prop in ('TableName', 'CommandType = cmdTable\n    CommandText'):
            r = build({'uLot.pas': pas(a('Q.Open;')), 'uLot.dfm': form(f"  object Q: TADODataSet\n    {prop} = 'LOT_T'#13\n  end")})
            self.assertEqual(data(r), READS, prop)

    def test_codes_of_the_analysis(self):
        """The analysis marks its own places with \\x01 to \\x05. A form cannot write them, and nothing disappears between two words."""
        for n in range(6):
            self.assertEqual(self.stored(f"'LOT'#{n}'_T'"), 'LOT\ufffd_T')
            self.assertNotIn('LOT_T', {x[2] for x in self.reads(f"'select LOT_ID from LOT'#{n}'_T'")})
        self.assertEqual(self.stored("'LOT'#1114112'_T'"), 'LOT\ufffd_T')

    def test_what_delphi_writes(self):
        """Delphi breaks a long text after a number of characters, wherever that is. Reading gives the same text again."""
        def written(text, width):
            units = text.encode('utf-16-le', 'surrogatepass')
            units = [units[i]+256*units[i+1] for i in range(0, len(units), 2)]
            rows = []
            for at in range(0, len(units), width):
                row, inside = '', False
                for c in units[at:at+width]:
                    plain = 32 <= c < 127 and c != 39
                    row += "'"*(plain != inside)+(chr(c) if plain else f'#{c}')
                    inside = plain
                rows.append(row+"'"*inside)
            return '\n      '+' +\n      '.join(rows)
        rnd = random.Random(13)
        for _ in range(400):
            text = ''.join(rnd.choice(['\r\n', '\r', '\n', '\t', "'", ' ', '+', ')', 'A', 'LOT_T', '批號', '\U00020BB7', 'é']) for _ in range(rnd.randint(1, 30)))
            self.assertEqual(ascii(self.stored(written(text, rnd.randint(1, 9)))), ascii(text.replace('\r\n', '\n').replace('\r', '\n')))


if __name__ == '__main__':
    unittest.main()

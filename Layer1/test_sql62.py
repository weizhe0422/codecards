"""SQL purpose, statement boundaries and evidence checks. Synthetic code only."""
import unittest
from test_sql_paths import build, delphi, package, nodes, tables, data
import oracle_sql

class SQL62(unittest.TestCase):
    def test_symbolic_sources(self):
        r=build(package("""  update &&owner..LOTS set id=1;
  insert into &schema..HIST select * from &&owner..LOTS;
  execute immediate 'delete from &&fab..WIP_T';"""))
        self.assertEqual(tables(r), {'&&OWNER..LOTS','&SCHEMA..HIST','&&FAB..WIP_T'})
        self.assertEqual(len(nodes(r)),3)
        for x in nodes(r):
            self.assertEqual((x['status'],x['purpose']),('candidate','substitution'))
        self.assertTrue(all(e['resolution']=='CANDIDATE' for e in r['edge'] if e['kind'] in ('READS','UPDATES','INSERTS','DELETES')))
        self.assertEqual({(op,name) for _,op,name in data(r)},{
            ('UPDATES','&&OWNER..LOTS'),('READS','&&OWNER..LOTS'),
            ('INSERTS','&SCHEMA..HIST'),('DELETES','&&FAB..WIP_T')})

    def test_no_guessed_macro(self):
        for text in ["select 'from &&x..T1' from dual", "select * from &&x.T1",
                     "select * from &&x..&table", "select * from &&x..",
                     "select * from &&x..f(:n)", "select 1 from dual /* from &&x..x */"]:
            self.assertEqual(oracle_sql.analyze(text)[1],[],text)

    def test_purposes(self):
        r=build(package("""  select 1 into s from dual;
  select x into t from table(my_rows()) z;
  execute immediate 'grant select on A to B';
  execute immediate 'create table XT(a number)';
  execute immediate 'begin pkg.run(); end;';"""))
        self.assertEqual({x['purpose'] for x in nodes(r)}, {'dual','table_function','privilege','ddl','block'})
        self.assertFalse(tables(r))
        self.assertEqual(r['knowledge']['summary']['sqlQuality']['queries'],5)

    def test_mixed_dual(self):
        r=build(package("  select * into s from dual d join PRODUCTS p on 1=1;"))
        self.assertEqual(tables(r),{'PRODUCTS'})
        self.assertEqual(nodes(r)[0]['purpose'],'dml')

    def test_text_receivers(self):
        r=build(delphi("""  Stream.WriteString('SELECT * FROM FILE_T');
  Tab.Memo.Text := 'DELETE FROM UI_T';
  rx.Exec('UPDATE RX_T SET id=1');"""))
        self.assertFalse(tables(r))
        self.assertFalse(nodes(r))
        self.assertEqual({x['purpose'] for x in nodes(r,'SQL_TEXT')},{'editor','export','regex'})
        self.assertEqual(r['knowledge']['summary']['sqlQuality']['textOnly'],3)

    def test_later_execution(self):
        r=build(delphi("""  Tab.Memo.Text := 'SELECT * FROM LOT_T';
  Q.SQL.Text := Tab.Memo.Text;
  Q.Open;"""))
        self.assertEqual(tables(r),{'LOT_T'})
        self.assertEqual(len(nodes(r,'SQL_TEXT')),1)
        self.assertEqual(len(nodes(r)),1)
        self.assertIn('Open',nodes(r)[0]['name'])

    def test_registered_override(self):
        r=build(delphi("  S.WriteString('SELECT * FROM DB_T');"),
                [dict(id='write',call='S.WriteString',sql_arg=1,service='MES',mode='QUERY')])
        self.assertEqual(tables(r),{'DB_T'})
        self.assertFalse(nodes(r,'SQL_TEXT'))

    def test_commands_are_not_appended(self):
        r=build(delphi("""  Conn.GetResults('SELECT * FROM LOT_T');
  Conn.Query('DROP TABLE TEMP_T');
  Conn.GetResults('SHOW VARIABLES');
  Conn.Query('SELECT * FROM EQP_T');"""))
        self.assertEqual(tables(r),{'LOT_T','EQP_T'})
        self.assertEqual([x['sql'] for x in nodes(r)],['SELECT * FROM LOT_T','DROP TABLE TEMP_T','SHOW VARIABLES','SELECT * FROM EQP_T'])

    def test_fragment_buffers(self):
        r=build(delphi("""  Service.AddLine('SELECT *');
  Service.Other('FROM WRONG_TABLE');
  Service.AddLine('FROM RIGHT_TABLE');
  Service.Send;"""))
        self.assertEqual(tables(r),{'RIGHT_TABLE'})

    def test_quote_identifier_choice(self):
        r=build(delphi("""  if Flag then s := 'WIP_T' else s := 'LOT_T';
  Q.SQL.Text := 'SELECT * FROM '+Conn.QuoteIdent('MES')+'.'+QuoteIdent(s);
  Q.Open;"""))
        self.assertEqual(tables(r),{'MES.WIP_T','MES.LOT_T'})
        self.assertTrue(all(x['status']=='candidate' for x in nodes(r)))

    def test_quote_identifier_unknown(self):
        for expr in ('Edit1.Text',"'A.B'","'LOT JOIN WRONG'","'LOT; DROP TABLE X'"):
            r=build(delphi("  Q.SQL.Text := 'SELECT * FROM '+QuoteIdent("+expr+"); Q.Open;"))
            self.assertFalse(tables(r))
            self.assertEqual(nodes(r)[0]['status'],'unresolved')

    def test_location_accounting(self):
        r=build(delphi("""  if Flag then s := 'SELECT * FROM '+Edit1.Text
  else s := 'DELETE FROM '+Edit2.Text;
  Q.SQL.Text := s;
  Q.Open;"""))
        q=r['knowledge']['summary']['sqlQuality']
        self.assertEqual((q['unresolved'],q['unresolvedLocations'],q['extraPaths']),(2,1,1))
        self.assertEqual(sum(q['purposes'].values()),q['queries']+q['textOnly'])

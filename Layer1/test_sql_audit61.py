"""Static analysis only. Regression checks for three PL/SQL recognition errors."""
import unittest
import plsql

def queries(body):
    return plsql.extract({'demo.pkb': 'create or replace package body demo as\n' + body +
                         '\nend demo;\n/\n'})['queries']

class Audit61(unittest.TestCase):
    def test_first_local_result(self):
        rows = queries("""procedure p as
  result boolean;
begin
  begin null; exception when others then null; end;
  select id into result from demo_view;
end;
procedure q as begin delete from another_table; end;""")
        self.assertEqual([(r['method'],r['line'],r['refs'][0]['name']) for r in rows],
                         [('DEMO.P',6,'DEMO_VIEW'), ('DEMO.Q',8,'ANOTHER_TABLE')])

    def test_constructor_header(self):
        words = 'CONSTRUCTOR FUNCTION C RETURN SELF AS RESULT IS BEGIN RETURN ; END ;'.split()
        start, end = plsql._bounds(words, 2)
        self.assertEqual((words[start],end),('IS',len(words)-1))

    def test_default_inside_sql(self):
        rows = queries("""procedure p as x number; begin
  select a into x from xmltable(xmlnamespaces(default 'urn:a'),'/a' passing v columns a number path '.') z;
  insert into real_table(id) values(default);
  update real_table set id = default;
end;""")
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[0]['status'],'unresolved')
        self.assertEqual([r['refs'][0]['kind'] for r in rows[1:]],['INSERTS','UPDATES'])

    def test_timestamp_and_real_cte(self):
        rows = queries("""procedure p as
  v timestamp with time zone;
  w timestamp(6) with local time zone;
  stmt varchar2(100) default 'delete from DYNAMIC_T';
begin
  with z as (select id from BASE_T) select id into v from z;
  execute immediate stmt;
end;""")
        self.assertEqual(len(rows),2)
        self.assertEqual([r['refs'][0]['name'] for r in rows],['BASE_T','DYNAMIC_T'])

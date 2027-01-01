"""Release gates for PR #1. All input programs are synthetic, and never run."""
import json
import zipfile
import tempfile
import unittest
from pathlib import Path

import card_contract
from test_sql_paths import build, data, delphi, nodes, package, tables
from test_v6 import compile_fixture

def handler(operation, error, table):
    return package(f"""  s := 'DELETE FROM START_T';
  BEGIN
    s := 'DELETE FROM {table}';
    {operation}
    s := 'DELETE FROM END_T';
  EXCEPTION WHEN {error} THEN
    EXECUTE IMMEDIATE s;
  END;""", inner='    n NUMBER;\n    small_text VARCHAR2(2);')

def parse(args):
    return package(f"""  c := DBMS_SQL.OPEN_CURSOR;
  s := 'SELECT * FROM EQP_X';
  DBMS_SQL.PARSE({args});
  DBMS_SQL.CLOSE_CURSOR(c);""", inner='    c INTEGER;')

def replace(flags, init='', pattern='LOT_'):
    return delphi(f"""  {init}
  s := StringReplace('SELECT a.id FROM LOT_A a JOIN LOT_B b ON a.id=b.id',
                     '{pattern}', 'WIP_', {flags});
  Q.SQL.Text := s;
  Q.Open;""", var='s: string; flags, other: TReplaceFlags; i: Integer;')

class SQL61(unittest.TestCase):
    def exact(self, files, op, target, site, parser='builtin'):
        r = build(files, parser=parser)
        self.assertEqual(tables(r), {target})
        self.assertEqual({(k, name) for _, k, name in data(r)}, {(op, target)})
        q, = nodes(r)
        self.assertNotEqual(q['status'], 'unresolved')
        self.assertEqual([(x['kind'], x['name']) for x in q['references']], [(op, target)])
        self.assertIn(site, files[q['file']].splitlines()[q['line']-1])

    def test_stringreplace_variable_empty(self):
        for parser in ('builtin','ast','tree'):
            with self.subTest(parser=parser):
                import parser_port
                if not parser_port.available(parser):
                    continue
                files = replace('flags', 'flags := [];')
                r = build(files, parser=parser, parser_version=parser_port.BUILD[parser])
                self.assertEqual(tables(r), {'WIP_A','LOT_B'})
                q, = nodes(r)
                self.assertIn('WIP_A a JOIN LOT_B b', q['sql'])
                self.assertIn('Q.Open;', files[q['file']].splitlines()[q['line']-1])

    def test_plsql_zero_divide(self):
        self.exact(handler('n := 10 / flag;', 'ZERO_DIVIDE', 'AUDIT_ZERO'),
                   'DELETES','AUDIT_ZERO','EXECUTE IMMEDIATE')

        self.exact(handler("n := 8 / 2; s := 'DELETE FROM LATE_T'; n := 4 / flag;",
                           'ZERO_DIVIDE','WRONG_T'),'DELETES','LATE_T','EXECUTE IMMEDIATE')

    def test_plsql_value_error(self):
        self.exact(handler('small_text := input_sql;', 'VALUE_ERROR', 'AUDIT_LEN'),
                   'DELETES','AUDIT_LEN','EXECUTE IMMEDIATE')

    def test_delphi_division(self):
        f = delphi("""  s := 'SELECT * FROM START_T';
  try
    s := 'SELECT * FROM AUDIT_ZERO';
    i := 10 div divisor;
    s := 'SELECT * FROM END_T';
  except
    Q.SQL.Text := s;
    Q.Open;
  end;""", args='(divisor: Integer)', methods='procedure A(divisor: Integer);')
        self.exact(f,'READS','AUDIT_ZERO','Q.Open;')
        for op in ('mod', 'div'):
            with self.subTest(op=op):
                variant={k:v.replace('10 div divisor', "10 div 2; s := 'SELECT * FROM LATE_T'; i := 10 "+op+" divisor")
                         for k,v in f.items()}
                self.exact(variant,'READS','LATE_T','Q.Open;')

    def test_length_scope(self):
        self.exact(handler("small_text := 'XYZ';", 'OTHERS', 'AUDIT_LIT'),
                   'DELETES','AUDIT_LIT','EXECUTE IMMEDIATE')
        self.exact(handler("""DECLARE small_text VARCHAR2(32);
    BEGIN small_text := 'SAFE'; END;
    s := 'DELETE FROM AUDIT_SCOPE';
    small_text := 'XYZ';""", 'VALUE_ERROR', 'WRONG_T'),
                   'DELETES','AUDIT_SCOPE','EXECUTE IMMEDIATE')
        self.exact(handler("""small_text := 'AB';
    s := 'DELETE FROM AUDIT_LATE';
    small_text := input_sql;""", 'VALUE_ERROR', 'WRONG_T'),
                   'DELETES','AUDIT_LATE','EXECUTE IMMEDIATE')

    def test_dbms_named(self):
        self.exact(parse('c => c, statement => s, language_flag => DBMS_SQL.NATIVE'),
                   'READS','EQP_X','DBMS_SQL.PARSE')

    def test_dbms_named_reordered(self):
        self.exact(parse('statement => s, language_flag => DBMS_SQL.NATIVE, c => c'),
                   'READS','EQP_X','DBMS_SQL.PARSE')

    def test_dbms_mixed(self):
        for args in ('c, s, DBMS_SQL.NATIVE', 'c, statement => TRIM(s), language_flag => DBMS_SQL.NATIVE',
                     "c, s, language_flag => DBMS_SQL.NATIVE",
                     "language_flag => DBMS_SQL.NATIVE, c => c, statement => 'SELECT a,b FROM EQP_X'"):
            with self.subTest(args=args):
                self.exact(parse(args),'READS','EQP_X','DBMS_SQL.PARSE')

    def test_dbms_unknown_not_cursor(self):
        for args in ('statement => input_sql, c => c, language_flag => DBMS_SQL.NATIVE',
                     'c => c, language_flag => DBMS_SQL.NATIVE'):
            r = build(parse(args))
            self.assertFalse(tables(r))
            self.assertEqual([q['status'] for q in nodes(r)], ['unresolved'])

    def test_replace_flags(self):
        for init, pattern, expected in [
                ('flags := [rfReplaceAll];', 'LOT_', {'WIP_A','WIP_B'}),
                ('flags := [rfIgnoreCase];', 'lot_', {'WIP_A','LOT_B'}),
                ('flags := [rfIgnoreCase,rfReplaceAll];', 'lot_', {'WIP_A','WIP_B'}),
                ('other := []; flags := other;', 'LOT_', {'WIP_A','LOT_B'}),
                ('flags := []; Include(flags,rfReplaceAll);','LOT_',{'WIP_A','WIP_B'}),
                ('flags := [rfReplaceAll]; Exclude(flags,rfReplaceAll);','LOT_',{'WIP_A','LOT_B'}),
                ('flags := [rfReplaceAll]; flags := [];','LOT_',{'WIP_A','LOT_B'})]:
            with self.subTest(init=init):
                self.assertEqual(tables(build(replace('flags', init, pattern))),expected)

    def test_uncertain_flags_never_invent_a_table(self):
        for init in ('flags := LoadFlags;', 'flags := []; if i = 1 then flags := [rfReplaceAll];'):
            r = build(replace('flags',init))
            self.assertFalse(tables(r))
            self.assertTrue(any(q['status']=='unresolved' and '⟨?⟩' in q['sql'] for q in nodes(r)))
            self.assertTrue(r['gap'])


def compatible_examples():
    yield 'procedure', package('    NULL;')
    yield 'view', {'v.sql':'CREATE VIEW V_X AS SELECT * FROM LOT_T;\n/'}
    yield 'trigger', {'tr.sql':"""CREATE OR REPLACE TRIGGER TR_X BEFORE INSERT ON LOT_T
FOR EACH ROW
BEGIN INSERT INTO AUD_T(X) VALUES(1); END;
 /"""}
    yield 'component', dict(delphi('  i := 1;'), **{'uLot.dfm':"""object F: TF
  object Q: TQuery
    SQL.Strings = (
      'select * from LOT_T')
  end
end"""})

class Compatibility(unittest.TestCase):
    def test_export(self):
        for kind,files in compatible_examples():
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                doc,_,_=compile_fixture(root,files)
                version='1.1.0' if kind=='procedure' else '1.2.0'
                self.assertEqual(doc['schema_version'],version)
                self.assertTrue(card_contract.validate(doc))
                self.assertIn(kind,{c['fields'].get('kind') for c in doc['cards']})
                card_contract.shape(doc,json.loads((root/'out/layer1.schema.json').read_bytes()))
                old=root/'copy.zip'
                card_contract.export_v60(doc,old)
                with zipfile.ZipFile(old) as archive:
                    original=json.loads(archive.read('original-kinds.json'))
                    copy=json.loads(archive.read('layer1.json'))
                self.assertEqual(doc,json.loads((root/'out/layer1.json').read_bytes()))
                self.assertEqual(copy['schema_version'],'1.1.0')
                self.assertEqual(copy['edge'],doc['edge'])
                self.assertEqual([c['uid'] for c in copy['cards']],[c['uid'] for c in doc['cards']])
                self.assertTrue(card_contract.validate(copy))
                if version=='1.2.0':
                    self.assertIn(kind,original.values())
                    self.assertGreater(len(copy['gap']),len(doc['gap']))
                    self.assertTrue(card_contract.validate(dict(doc,schema_version='1.1.0')))
                with self.assertRaises(ValueError):
                    card_contract.validate(dict(doc,schema_version='2.0.0'))

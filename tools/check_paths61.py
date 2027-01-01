"""Offline differential checks for CodeCards. Pass the repository directory as argv[1].
Only the Python compiler in that checkout runs. All fixture files and cards live
in temporary directories. No Delphi, SQL or database client is executed.
An exit code of 1 means at least one expected behaviour did not hold.
"""
import argparse
import zipfile
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

args = argparse.ArgumentParser(description=__doc__)
args.add_argument('repository', type=Path)
args.add_argument('--old-reader', type=Path, help='Optional 6.0.0 repository to verify import compatibility')
opts = args.parse_args()
sys.path.insert(0, str(opts.repository.resolve() / 'Layer1'))
import build_cards
import card_contract
import parser_port

def compile_fixture(files, parser='builtin'):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base/'src').mkdir()
        for name, src in files.items():
            (base/'src'/name).write_text(src, encoding='utf-8')
        cfg = dict(system='Review', fab='Trial', environment='TEST', revision='check',
                   parser=parser, parser_version=parser_port.BUILD[parser],
                   languages=['pas','sql'], wrappers=[], patterns=[], reviewed=[],
                   preprocess=False, defines=[], allow_empty=True, db_service=None)
        config = base/'cfg.json'
        config.write_text(json.dumps(cfg), encoding='utf-8')
        build_cards.compile_cards(base/'src', config, base/'out', cards_only=True)
        def read(name):
            return json.loads((base/'out'/name).read_bytes())
        return read('layer1.json'), read('Knowledge.json')

def pas(body, params=''):
    return {'uTest.pas': f"""unit uTest;
interface
uses SysUtils, Classes, Forms, DB, DBTables;
type
  TF = class(TForm)
    Q: TQuery;
    procedure A{params};
  end;
implementation
procedure TF.A{params};
var
  s: string;
  flags: TReplaceFlags;
  i: Integer;
begin
{body}
end;
end.
"""}

def pls(body):
    return {'demo.sql': f"""CREATE OR REPLACE PROCEDURE run_trace(flag IN NUMBER, input_sql IN VARCHAR2)
IS
  s VARCHAR2(4000);
  n NUMBER;
  c INTEGER;
  small_text VARCHAR2(2);
BEGIN
{body}
END run_trace;
/
"""}

def flags(value):
    return pas(f"""  flags := [];
  s := StringReplace('SELECT a.id FROM LOT_A a JOIN LOT_B b ON a.id=b.id',
                     'LOT_', 'WIP_', {value});
  Q.SQL.Text := s;
  Q.Open;""")

def handler(statement, exc, target):
    return pls(f"""  s := 'DELETE FROM START_T';
  BEGIN
    s := 'DELETE FROM {target}';
    {statement}
    s := 'DELETE FROM END_T';
  EXCEPTION
    WHEN {exc} THEN
      EXECUTE IMMEDIATE s;
  END;""")

def parse_call(arguments):
    return pls(f"""  c := DBMS_SQL.OPEN_CURSOR;
  s := 'SELECT * FROM EQP_X';
  DBMS_SQL.PARSE({arguments});
  DBMS_SQL.CLOSE_CURSOR(c);""")

cases = [
    ('Repeated read, distinct locations', pas("""  Q.SQL.Text := 'SELECT * FROM LOT_T';
  Q.Open;
  Q.Close;
  Q.SQL.Text := 'SELECT * FROM LOT_T WHERE k=1';
  Q.Open;"""), ['READS LOT_T'], 'sites'),
    ('Known and unknown SQL', pls("""  IF flag = 1 THEN s := 'DELETE FROM EQP_T';
  ELSE s := input_sql; END IF;
  EXECUTE IMMEDIATE s;"""), ['DELETES EQP_T'], 'unknown'),
    ('Nested query, joined tables', pls("""  EXECUTE IMMEDIATE 'INSERT INTO FINAL_T SELECT * FROM A_T WHERE EXISTS (SELECT 1 FROM B_T, C_T WHERE B_T.a=C_T.a)';"""),
      ['INSERTS FINAL_T','READS A_T','READS B_T','READS C_T'], 'exact'),
    ('StringReplace literal []', flags('[]'), ['READS WIP_A','READS LOT_B'], 'exact'),
    ('StringReplace literal [rfReplaceAll]', flags('[rfReplaceAll]'), ['READS WIP_A','READS WIP_B'], 'exact'),
    ('StringReplace variable assigned []', flags('flags'), ['READS WIP_A','READS LOT_B'], 'exact'),
    ('PL/SQL ZERO_DIVIDE', handler('n := 10 / flag;', 'ZERO_DIVIDE','AUDIT_ZERO'), ['DELETES AUDIT_ZERO'], 'exact'),
    ('PL/SQL VALUE_ERROR', handler('small_text := input_sql;', 'VALUE_ERROR','AUDIT_LEN'), ['DELETES AUDIT_LEN'], 'exact'),
    ('Delphi div by zero', pas("""  s := 'SELECT * FROM START_T';
  try
    s := 'SELECT * FROM AUDIT_ZERO';
    i := 10 div divisor;
    s := 'SELECT * FROM END_T';
  except
    Q.SQL.Text := s;
    Q.Open;
  end;""", '(divisor: Integer)'), ['READS AUDIT_ZERO'], 'exact'),
    ('DBMS_SQL positional', parse_call('c, s, DBMS_SQL.NATIVE'), ['READS EQP_X'], 'exact'),
    ('DBMS_SQL named', parse_call('c => c, statement => s, language_flag => DBMS_SQL.NATIVE'), ['READS EQP_X'], 'exact'),
    ('DBMS_SQL named reordered', parse_call('statement => s, language_flag => DBMS_SQL.NATIVE, c => c'), ['READS EQP_X'], 'exact'),
]

def check(item):
    name, files, expected, policy = item
    doc, graph = compile_fixture(files)
    tables = {c['id']:c['name'].upper() for c in doc['cards'] if c['type']=='DATA'}
    edges = sorted(e['kind']+' '+tables[e['dst']] for e in doc['edge'] if e['dst'] in tables)
    queries = [{k:n[k] for k in ('file','line','sql','status','reasons')} for n in graph['nodes'] if n['kind']=='QUERY']
    passed = set(expected) <= set(edges) if policy=='contains' else sorted(expected)==sorted(set(edges))
    if policy == 'unknown':
        passed &= any(q['status']=='unresolved' and q['reasons'] for q in queries) and len(queries)==2
    if policy == 'sites':
        rows = next(iter(files.values())).splitlines()
        expected_lines = {i for i,line in enumerate(rows,1) if line.strip()=='Q.Open;'}
        passed &= len(queries)==2 and {q['line'] for q in queries}==expected_lines
    return dict(case=name, passed=passed, policy=policy, expected=sorted(expected),
                actual=sorted(set(edges)), raw_edges=edges, queries=queries)

def check_compat(path):
    spec = importlib.util.spec_from_file_location('old_contract',path/'Layer1'/'card_contract.py')
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    for kind, files in [
        ('procedure', pls('  NULL;')),
        ('view',{'test.sql':'CREATE OR REPLACE VIEW V_X AS SELECT * FROM LOT_T;' + '\n/'}),
        ('trigger',{'test.sql':'CREATE OR REPLACE TRIGGER TR_X BEFORE INSERT ON LOT_T FOR EACH ROW\nBEGIN\n INSERT INTO AUD_T(X) VALUES(1);\nEND;\n/'}),
        ('component',dict(pas('  i := 1;'), **{'uTest.dfm':"""object F: TF
  object Q: TQuery
    SQL.Strings = (
      'select * from LOT_T')
  end
end""" }))]:
        doc, _ = compile_fixture(files)
        card_contract.validate(doc)
        assert kind in {c['fields'].get('kind') for c in doc['cards'] if c['type']=='CODE'}
        with tempfile.TemporaryDirectory() as temp:
            copy=Path(temp)/'v60.zip'
            card_contract.export_v60(doc,copy)
            with zipfile.ZipFile(copy) as z:
                projected=json.loads(z.read('layer1.json'))
            reader.validate(projected)
            assert projected['edge']==doc['edge']
            assert [c['uid'] for c in projected['cards']]==[c['uid'] for c in doc['cards']]
        try:
            reader.validate(doc)
        except ValueError:
            accepted=False
        else:
            accepted=True
        assert accepted==(kind=='procedure'),kind
        yield dict(kind=kind, accepts_native=accepted, accepts_projection=True, schema=doc['schema_version'])

if __name__=='__main__':
    rows = [check(case) for case in cases]
    result = dict(passed=sum(x['passed'] for x in rows), total=len(rows), cases=rows)
    if opts.old_reader:
        result['compatibility']=list(check_compat(opts.old_reader))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    sys.exit(int(result['passed']!=len(rows)))

"""Every statement, every path and every unknown part stays visible.

A statement is known by its place and its text, a table link by method, operation
and table. Each case lists all statements and all tables. A path that gets lost
fails the test, and so does a table name that no path can produce. '? ' marks a
statement whose tables nobody can read. Every source is synthetic.
"""
import ast
import itertools
import os
import re
import unittest
import unittest.mock
from collections import Counter

import delphi_text
import parser_port
import polyglot
import pp_engine
import query6
from test_form_sql import form, pas, query
from test_legacy_sql import RULES, build, data, unit

PREPARE = "procedure TF.Prepare;\nbegin\n  Q.SQL.Text := 'SELECT *';\n  Q.SQL.Add('FROM LOT_T');\nend;\n"
EQP_LINES = PREPARE.replace('LOT_T', 'EQP_T').replace('end;', "  Q.SQL.Add('WHERE A = 1');\nend;")
CHOOSES = "procedure TF.{0}{1};\nbegin\n  if Tag = 1 then begin a := 'FABA.'; b := 'LOT_T' end else begin a := 'FABB.'; b := 'WIP_T' end;\nend;\n"
TWO_TABLES = "  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.SQL.Add('JOIN EQP_T ON 1 = 1');\n"
MANY = 70       # more branches than any limit used to allow


def nodes(r, kind='QUERY'):
    return [n for n in r['knowledge']['nodes'] if n['kind'] == kind]


def listed(r, method=''):
    """The text of every statement. Repeated ones stay in the list."""
    return sorted(('? ' if n['status'] == 'unresolved' else '')+' '.join(n['sql'].split()) for n in nodes(r) if n['name'].endswith(method))


def tables(r):
    return {name for _, kind, name in data(r) if kind != 'RAISES'}


def limited(files, module=query6, **limits):
    """Build with smaller limits."""
    with unittest.mock.patch.multiple(module, **limits):
        return build(files)


def gaps(r):
    return ' '.join(g['reason'] for g in r['gap'])


def method(body, var='s, t, w: string; i: Integer; L: TStringList;', name='A', head='procedure', args=''):
    return f'{head} TF.{name}{args};\nvar {var}\nbegin\n{body}\nend;\n'


def delphi(body, *others, methods='procedure A;', **setting):
    return {'uLot.pas': unit('\n'.join(others)+method(body, **setting), methods+' Q2: TQuery; FSQL: string;')}


def package(body, others='', args='flag NUMBER, input_sql VARCHAR2', inner=''):
    return {'pkg.sql': f'''CREATE OR REPLACE PACKAGE BODY PKG IS
  g_sql VARCHAR2(4000);
{others}
  PROCEDURE A({args}) IS
    s VARCHAR2(4000);
    t VARCHAR2(30);
{inner}
  BEGIN
{body}
  END A;
END PKG;
/
'''}


def sets(table, target='Q'):
    return f"  {target}.SQL.Text := 'SELECT * FROM {table}';\n"


def several(body, *others, more='', **setting):
    """A and the other methods of its form: name, body and parameters."""
    heads = ' '.join(f"procedure {name}{''.join(args)};" for name, _, *args in others)
    return delphi(body, more, *(method(text, name=name, args=''.join(args)) for name, text, *args in others), methods=heads+' procedure A;', **setting)


def runs(r):
    """Every statement with the methods that set or run it. A method can do that in several places."""
    name = {n['id']: n for n in r['knowledge']['nodes']}
    found = {}
    for e in r['knowledge']['edges']:
        if e['kind'] == 'USES_SQL':
            found.setdefault(' '.join(name[e['dst']]['sql'].split()), set()).add((name[e['src']]['name'].rpartition('.')[2], e['line']))
    return {text: ' '.join(sorted(x for x, _ in places)) for text, places in found.items()}


def case_of(n, arm, start='case i of', end='end;'):
    return '\n'.join([start, *(arm(i) for i in range(n)), end])


# What runs SQL in Delphi. Both forms have to give the same statements.
DIRECT, WITH = 'Q.SQL.Text := {0}; Q.Open;', 'with Q do begin SQL.Text := {0}; Open; end;'
LOT, EQP = 'SELECT * FROM LOT_T', 'SELECT * FROM EQP_T'

NESTED = """  s := 'x';
  <<outer_>>
  FOR i IN 1..3 LOOP
    <<inner_>>
    LOOP
      s := 'SELECT * FROM LOT_T';
      {} WHEN flag = 1;
      s := 'SELECT * FROM EQP_T';
      EXIT;
    END LOOP inner_;
    s := 'SELECT * FROM EQP_T';
  END LOOP outer_;
"""


def attempt(body, handler, after='', error='OTHERS', before="s := 'x';"):
    return package(f'  {before}\n  BEGIN\n    {body}\n  EXCEPTION\n    WHEN {error} THEN {handler}\n  END;\n{after}')


# body with <text> for "run this text" -> statements, tables
SHARED = {'FABA.LOT_1', 'FABA.WIP_2', 'FABB.WIP_3'}
DELPHI = {
    'both branches': ("if i = 1 then s := 'SELECT * FROM LOT_T' else s := 'SELECT * FROM EQP_T'; <s>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    # Whatever only one branch sets keeps its earlier value on the other one.
    'field that one branch sets': ("if i = 1 then FTable := 'LOT_T'; <'SELECT * FROM ' + FTable>", ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'property that one branch sets': ("if i = 1 then Edit1.Text := 'LOT_T'; <'SELECT * FROM ' + Edit1.Text>", ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'field that a CASE without ELSE sets': ("case i of 1: FTable := 'LOT_T'; 2: FTable := 'EQP_T'; end; <'SELECT * FROM ' + FTable>",
                                            ['? SELECT * FROM ⟨?⟩', EQP, LOT], {'LOT_T', 'EQP_T'}),
    'field that a loop sets': ("while Next do FTable := 'LOT_T'; <'SELECT * FROM ' + FTable>", ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'field that an attempt sets': ("try FTable := LoadName; FTable := 'LOT_T'; except end; <'SELECT * FROM ' + FTable>", ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'field that is set before': ("FTable := 'LOT_T'; if i = 1 then FTable := 'EQP_T'; <'SELECT * FROM ' + FTable>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'one branch is unknown': ("if i = 1 then s := 'SELECT * FROM LOT_T' else s := Edit1.Text; <s>", ['? ⟨?⟩', LOT], {'LOT_T'}),
    'CASE with an unknown default': ("case i of 1: s := 'SELECT * FROM LOT_T'; 2: s := 'SELECT * FROM EQP_T'; else s := Edit1.Text; end; <s>",
                                     ['? ⟨?⟩', EQP, LOT], {'LOT_T', 'EQP_T'}),
    'unknown table name in one branch': ("t := 'LOT_T'; if i = 1 then t := Edit1.Text; <'SELECT * FROM ' + t>",
                                         ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'optional filter': ("s := 'SELECT * FROM LOT_T'; if i = 1 then s := s + ' WHERE A = 1'; <s>", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'optional table': ("s := 'SELECT * FROM LOT_T'; if i = 1 then s := s + ' JOIN EQP_T ON 1 = 1'; <s>",
                       [LOT, LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    # Variables that one branch sets together are never mixed with those of another.
    'schema and table belong together': ('''if i = 1 then begin s := 'FABA.'; t := 'LOT_T' end else begin s := 'FABB.'; t := 'WIP_T' end;
  <'SELECT * FROM ' + s + t>''', ['SELECT * FROM FABA.LOT_T', 'SELECT * FROM FABB.WIP_T'], {'FABA.LOT_T', 'FABB.WIP_T'}),
    'CASE of schema and table': (case_of(5, lambda i: f"  {i}: begin s := 'FAB{i}.'; t := 'T{i}' end;")+" <'SELECT * FROM ' + s + t>",
                                 [f'SELECT * FROM FAB{i}.T{i}' for i in range(5)], {f'FAB{i}.T{i}' for i in range(5)}),
    'arms that share some of their values': ('''case i of 1: begin s := 'FABA.'; t := 'LOT'; w := '_1' end; 2: begin s := 'FABA.'; t := 'WIP'; w := '_2' end;
  else begin s := 'FABB.'; t := 'WIP'; w := '_3' end; end; <'SELECT * FROM ' + s + t + w>''', [f'SELECT * FROM {x}' for x in SHARED], SHARED),
    'every branch of a long CASE': (case_of(MANY, lambda i: f"  {i}: s := 'T{i:02}';")+" <'SELECT * FROM ' + s>",
                                    [f'SELECT * FROM T{i:02}' for i in range(MANY)], {f'T{i:02}' for i in range(MANY)}),
    'long CASE, two texts in each arm': (case_of(20, lambda i: f"  {i}: if t = '' then s := 'T{i:02}_A' else s := 'T{i:02}_B';")+" <'SELECT * FROM ' + s>",
                                         [f'SELECT * FROM T{i:02}_{x}' for i in range(20) for x in 'AB'], {f'T{i:02}_{x}' for i in range(20) for x in 'AB'}),
    'CASE after an optional filter': ("s := 'SELECT * FROM LOT_T'; if i = 1 then s := s + ' L'; "+case_of(40, lambda i: f"  {i}: s := s + ' JOIN T{i:02} ON 1 = 1';")+' <s>',
                                      None, {'LOT_T', *(f'T{i:02}' for i in range(40))}),
    'EXIT ends a path': ("s := 'SELECT * FROM LOT_T'; if i = 1 then begin s := 'SELECT * FROM ERR_T'; Exit; end; <s>", [LOT], {'LOT_T'}),
    'RAISE ends a path': ("s := 'SELECT * FROM LOT_T'; if i = 1 then begin s := 'wrong'; raise Exception.Create(s); end; <s>", [LOT], {'LOT_T'}),
    'TRY .. EXCEPT': ("try s := 'SELECT * FROM LOT_T'; Check; except s := 'SELECT * FROM EQP_T'; end; <s>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    # An exception leaves the block at a statement that calls something. Setting a text cannot fail.
    'text of a failed attempt': ("s := 'SELECT * FROM LOT_T'; try s := 'SELECT * FROM EQP_T'; Check; except <s> end;", [EQP], {'EQP_T'}),
    'every text that an attempt can fail with': ("s := 'x'; try s := 'SELECT * FROM LOT_T'; Check; s := 'SELECT * FROM EQP_T'; Check; s := 'y'; except <s> end;", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'text after an attempt': ("s := 'x'; try s := 'SELECT * FROM LOT_T'; Check; s := 'SELECT * FROM EQP_T'; except end; <s>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'attempt that calls nothing': ("try s := 'SELECT * FROM LOT_T'; except s := 'SELECT * FROM EQP_T'; end; <s>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'schema and table of a failed attempt': ("""try s := 'FABA.'; t := 'LOT_T'; Check; s := 'FABB.'; t := 'WIP_T'; Check; except <'SELECT * FROM ' + s + t> end;""",
                                             ['SELECT * FROM FABA.LOT_T', 'SELECT * FROM FABB.WIP_T'], {'FABA.LOT_T', 'FABB.WIP_T'}),
    'RAISE in one branch of an attempt': ("try s := 'SELECT * FROM LOT_T'; if i = 1 then begin s := 'SELECT * FROM EQP_T'; raise Exception.Create('x'); end; s := 'y'; except <s> end;", [EQP], {'EQP_T'}),
    'Abort in one branch of an attempt': ("try s := 'SELECT * FROM LOT_T'; if i = 1 then begin s := 'SELECT * FROM EQP_T'; Abort; end; s := 'y'; except <s> end;", [EQP], {'EQP_T'}),
    'Exit does not reach the handler': ("try s := 'SELECT * FROM LOT_T'; Check; if i = 1 then begin s := 'SELECT * FROM EQP_T'; Exit; end; except <s> end;", [LOT], {'LOT_T'}),
    'condition that fails': ("try s := 'SELECT * FROM LOT_T'; if Check(1) then s := 'SELECT * FROM EQP_T'; except <s> end;", [LOT], {'LOT_T'}),
    'function that fails': ("s := 'SELECT * FROM LOT_T'; try s := Load(1); s := 'SELECT * FROM EQP_T'; except <s> end;", [LOT], {'LOT_T'}),
    'function that cannot fail': ("s := 'SELECT * FROM LOT_T'; try t := IntToStr(i); s := 'SELECT * FROM EQP_T'; Check; except <s> end;", [EQP], {'EQP_T'}),
    'property that fails': ("try s := 'SELECT * FROM LOT_T'; t := Grid.Cells[1, 2]; s := 'SELECT * FROM EQP_T'; except <s> end;", [LOT], {'LOT_T'}),
    'property that is set and fails': ("try s := 'SELECT * FROM LOT_T'; Obj.Mode := 1; s := 'SELECT * FROM EQP_T'; except <s> end;", [LOT], {'LOT_T'}),
    'component that cannot be opened': ("try s := 'SELECT * FROM LOT_T'; Q2.Active := True; s := 'SELECT * FROM EQP_T'; except <s> end;", [LOT], {'LOT_T'}),
    'failure in a loop': ("try for i := 1 to 3 do begin s := 'SELECT * FROM LOT_T'; Check; s := 'SELECT * FROM EQP_T'; end; except <s> end;", [LOT], {'LOT_T'}),
    'failure in a later round': ("s := ''; try while Next do begin Check; s := 'SELECT * FROM LOT_T'; end; except <s> end;", [LOT], {'LOT_T'}),
    'condition that fails after a round': ("s := 'SELECT * FROM EQP_T'; try while Next do s := 'SELECT * FROM LOT_T'; except <s> end;", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'constant in a set': ("s := 'SELECT * FROM LOT_T'; try t := StringReplace(t, 'a', 'b', [rfReplaceAll]); s := 'SELECT * FROM EQP_T'; Check; except <s> end;", [EQP], {'EQP_T'}),
    # A text that is still being put together is no statement of its own.
    'failure while a text is put together': ("try s := 'SELECT * FROM '; s := s + 'LOT_T WHERE A = ' + Load(1); Check; except <s> end;", [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    'failure while a condition is added': ("try s := 'SELECT * FROM LOT_T'; s := s + ' WHERE A = ' + Load(1); Check; except <s> end;", [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    'exception that ON Exception handles': ("try try s := 'SELECT * FROM LOT_T'; Check; s := ''; except on E: Exception do s := 'SELECT * FROM EQP_T'; end; Check; except <s> end;", [EQP], {'EQP_T'}),
    'exception of an inner loop': ("s := 'SELECT * FROM LOT_T'; try while Next do begin while i < 3 do Check; s := 'SELECT * FROM EQP_T'; end; except <s> end;", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'exception in a later round, with nothing before': ("s := ''; try for i := 1 to 3 do begin Check; s := 'SELECT * FROM LOT_T'; end; except <s> end;", [LOT], {'LOT_T'}),
    'the same in an inner loop': ("s := ''; try for i := 1 to 3 do begin while i < 2 do Check; s := 'SELECT * FROM LOT_T'; end; except <s> end;", [LOT], {'LOT_T'}),
    'variable that cannot fail': ("try s := 'SELECT * FROM LOT_T'; if Q = nil then t := ''; s := 'SELECT * FROM EQP_T'; Check; except <s> end;", [EQP], {'EQP_T'}),
    'attempt that ends before an exception': ("try s := 'SELECT * FROM LOT_T'; Check; Exit; s := 'SELECT * FROM EQP_T'; Check; except <s> end;", [LOT], {'LOT_T'}),
    'text that has grown when a later round fails': ("s := 'SELECT * FROM LOT_T'; try for i := 1 to 3 do begin Check; s := s + ' UNION SELECT * FROM EQP_T'; end; except <s> end;",
                                                     [LOT, LOT+' UNION '+EQP], {'LOT_T', 'EQP_T'}),
    # MAKE(S) has not changed S when it fails.
    'function that gets the text and fails': ("s := 'SELECT * FROM LOT_T'; try s := Decorate(s); s := 'SELECT * FROM EQP_T'; except <s> end;", [LOT, LOT], {'LOT_T'}),
    'function that gets its length and fails': ("s := 'SELECT * FROM LOT_T'; try s := Load(Length(s)); s := 'SELECT * FROM EQP_T'; except <s> end;", [LOT], {'LOT_T'}),
    'failure behind a function of the text': ("s := 'SELECT * FROM LOT_T'; try s := UpperCase(s) + ' WHERE A = ' + Load(1); s := 'SELECT * FROM EQP_T'; except <s> end;", [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    'failure in the method of the parent form': ("try s := 'SELECT * FROM LOT_T'; inherited; s := 'SELECT * FROM EQP_T'; except <s> end;", [LOT], {'LOT_T'}),
    'failure while a list is put together': ("L := TStringList.Create; try L.Add('SELECT *'); L.Add('FROM LOT_T WHERE A = ' + Load(1)); except <L.Text> end;", [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    'other text at that time': ("try t := 'LOT_T'; s := s + Load(1); t := 'EQP_T'; except <'SELECT * FROM ' + t> end;", [LOT], {'LOT_T'}),
    'one handler of several': ("t := 'EQP_T'; try Check; except on E: EDatabaseError do t := 'LOT_T'; on E: Exception do t := 'WIP_T'; end; <'SELECT * FROM ' + t>",
                               [EQP, LOT, 'SELECT * FROM WIP_T'], {'LOT_T', 'EQP_T', 'WIP_T'}),
    'no handler follows another': ("t := 'EQP_T'; try Check; except on E: EDatabaseError do t := 'LOT_T'; on E: Exception do begin <'SELECT * FROM ' + t> end; end;", [EQP], {'EQP_T'}),
    'handler that raises again': ("s := 'SELECT * FROM EQP_T'; try Check; except on E: EDatabaseError do raise; on E: Exception do s := 'SELECT * FROM LOT_T'; end; <s>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'handler for all other errors': ("t := 'EQP_T'; try Check; except on E: EDatabaseError do t := 'LOT_T' else t := 'WIP_T'; end; <'SELECT * FROM ' + t>",
                                     [EQP, LOT, 'SELECT * FROM WIP_T'], {'LOT_T', 'EQP_T', 'WIP_T'}),
    'error that nobody handles there': ("try try s := 'SELECT * FROM LOT_T'; Check; s := 'x'; except on E: EDatabaseError do s := 'y'; end; s := 'z'; except <s> end;", [LOT], {'LOT_T'}),
    'error that somebody handles there': ("try try s := 'SELECT * FROM LOT_T'; Check; except on E: Exception do s := 'SELECT * FROM EQP_T'; end; Check; except <s> end;", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'error that a handler passes on': ("try try Check; except s := 'SELECT * FROM LOT_T'; raise; end; s := 'x'; except <s> end;", [LOT], {'LOT_T'}),
    'FINALLY after an error': ("try s := 'SELECT * FROM LOT_T'; Check; s := 'SELECT * FROM EQP_T'; finally <s> end;", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'text behind FINALLY': ("try s := 'SELECT * FROM LOT_T'; Check; s := 'SELECT * FROM EQP_T'; finally Q2.ExecSQL; end; <s>", [EQP], {'EQP_T'}),
    'error that passes FINALLY': ("try try s := 'SELECT * FROM LOT_T'; Check; s := 'x'; finally Q2.Free; end; except <s> end;", [LOT], {'LOT_T'}),
    'error that FINALLY uses first': ("try try s := 'SELECT * FROM LOT_T'; Check; s := 'x'; finally Q2.SQL.Text := s; Q2.ExecSQL; end; except <s> end;", ['? x', '? x', LOT, LOT], {'LOT_T'}),
    'FINALLY changes the text of a failed attempt': ("try try s := 'SELECT * FROM LOT_T'; Check; s := 'x'; finally s := s + ' WHERE A = 1'; end; except <s> end;", [LOT+' WHERE A = 1'], {'LOT_T'}),
    'texts that belong together after FINALLY': ("""try if i = 1 then begin s := 'FABA.'; Check; t := 'LOT_T' end else begin s := 'FABB.'; Check; t := 'WIP_T' end; finally Q2.ExecSQL; end;
  <'SELECT * FROM ' + s + t>""", ['SELECT * FROM FABA.LOT_T', 'SELECT * FROM FABB.WIP_T'], {'FABA.LOT_T', 'FABB.WIP_T'}),
    # GOTO is a jump like any other.
    'GOTO': ("s := 'SELECT * FROM LOT_T'; if i = 1 then goto done; s := 'SELECT * FROM EQP_T'; done: <s>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'GOTO skips a text': ("s := 'SELECT * FROM LOT_T'; goto 1; s := 'SELECT * FROM EQP_T'; 1: <s>", [LOT], {'LOT_T'}),
    # Another reader may have proven the query already. That says nothing about the other paths.
    'other command on one path': ("s := 'SELECT * FROM LOT_T'; if i = 1 then s := 'DROP TABLE EQP_T' else if i = 2 then s := 'COMMIT'; <s>", ['? COMMIT', '? DROP TABLE EQP_T', LOT], {'LOT_T'}),
    'GOTO out of a loop': ("for i := 1 to 3 do begin s := 'SELECT * FROM LOT_T'; if Tag = 1 then goto done; s := 'SELECT * FROM EQP_T'; end; s := 'x'; done: <s>", ['? x', LOT], {'LOT_T'}),
    'GOTO back': ("s := 'SELECT * FROM LOT_T'; again: <s> s := 'SELECT * FROM EQP_T'; if i = 1 then goto again;", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'GOTO back in a loop': ("while Next do begin t := 'LOT_T'; again: <'SELECT * FROM ' + t> if i = 1 then Continue; if Tag = 1 then begin t := 'EQP_T'; goto again; end; t := 'x'; end; <'SELECT * FROM ' + t>",
                            [EQP, LOT, 'SELECT * FROM x'], {'LOT_T', 'EQP_T', 'X'}),
    'GOTO back to the beginning of an attempt': ("again: s := 'SELECT * FROM LOT_T'; try <s> except t := 'x'; end; if t = 'x' then goto again;", [LOT], {'LOT_T'}),
    'label in front of a statement': ("s := 'SELECT * FROM LOT_T'; again: <s>", [LOT], {'LOT_T'}),
    # A method without a name can run here, later or never. What follows it is read in any case.
    'method without a name': ("Each(procedure begin s := 'SELECT * FROM LOT_T'; <s> end); <'SELECT * FROM EQP_T'>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'method without a name in a variable': ("s := 'SELECT * FROM LOT_T'; Run := procedure(x: string) var a, b: Integer; begin s := 'SELECT * FROM EQP_T'; Exit; end; <s>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'function without a name': ("Result := 'LOT_T'; Each(function: string begin Result := 'EQP_T'; end, 1); <'SELECT * FROM ' + Result>", [LOT], {'LOT_T'}),
    'subject of a CASE': ("case Fetch('SELECT * FROM LOT_T') of 1: Beep; end;", [LOT], {'LOT_T'}),
    'index of an array': ("Grid.Cells[1, Fetch('SELECT * FROM LOT_T')] := 'x';", [LOT], {'LOT_T'}),
    # A loop: no round, one round, and the next one when a text was replaced.
    'loop adds conditions': ("s := 'SELECT * FROM LOT_T WHERE 1 = 0'; for i := 0 to 3 do s := s + ' OR A = ' + L[i]; <s>",
                             [LOT+' WHERE 1 = 0', LOT+' WHERE 1 = 0 OR A = ⟨?⟩'], {'LOT_T'}),
    'loop with a separator': ("s := 'SELECT * FROM LOT_T'; w := ' WHERE '; for i := 0 to 3 do begin s := s + w + L[i]; w := ' AND '; end; <s>",
                              [LOT, LOT+' WHERE ⟨?⟩', LOT+' WHERE ⟨?⟩ AND ⟨?⟩'], {'LOT_T'}),
    'next round of a loop': ("t := 'LOT_T'; for i := 1 to 2 do begin <'SELECT * FROM ' + t> t := 'EQP_T'; end;", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'REPEAT': ("t := 'LOT_T'; repeat <'SELECT * FROM ' + t> t := 'EQP_T'; until i = 1;", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    # What a round uses before it is replaced is another text in the next one, also when it was empty at first.
    'text that is replaced after its use': ("repeat <'SELECT * FROM LOT_T' + w> w := ' WHERE A = 1'; until i = 1;", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'unknown text after its use': ("repeat <'SELECT * FROM LOT_T ' + w> GetFilter(w); until i = 1;", [LOT, LOT+' ⟨?⟩'], {'LOT_T'}),
    'longer name after its use': ("t := 'LOT_T'; for i := 1 to 2 do begin <'SELECT * FROM ' + t> t := 'LOT_T_HIST'; end;", [LOT, LOT+'_HIST'], {'LOT_T', 'LOT_T_HIST'}),
    'condition that every round adds': ("s := 'SELECT * FROM LOT_T WHERE A = 1'; for i := 0 to 3 do begin <s> s := s + ' AND B = 2'; end;",
                                        [LOT+' WHERE A = 1', LOT+' WHERE A = 1 AND B = 2'], {'LOT_T'}),
    'text that comes through another name': ("repeat <'SELECT * FROM LOT_T' + t> t := w; w := ' WHERE A = 1'; until i = 1;", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'text that comes through another name, used behind the loop': ("repeat t := w; w := ' WHERE A = 1'; until i = 1; <'SELECT * FROM LOT_T' + t>",
                                                                  [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'part of a text that is in use': ("s := 'SELECT * FROM LOT_T'; for i := 0 to 3 do begin s := s + w; <s> w := ' WHERE A = 1'; end;", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'text that starts anew in every round': ("for i := 0 to 3 do begin s := 'SELECT * FROM LOT_T'; s := s + w; w := ' WHERE A = 1'; end; <s>", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'added to, used and then replaced': ("repeat s := s + ' WHERE A = 1'; <s> s := 'SELECT * FROM EQP_T'; until i = 1;", ['? WHERE A = 1', EQP+' WHERE A = 1'], {'EQP_T'}),
    'empty text that a library fills': ("s := ''; GetFilter(s); <'SELECT * FROM LOT_T ' + s>", [LOT+' ⟨?⟩'], {'LOT_T'}),
    'empty text that a library fills in a loop': ("repeat s := s + ' WHERE A = 1'; <s> s := ''; GetTable(s); until i = 1;", ['? WHERE A = 1', '? ⟨?⟩ WHERE A = 1'], set()),
    'list that is added to, used and then replaced': ("L := TStringList.Create; repeat L.Add('WHERE A = 1'); <L.Text> L.Text := 'SELECT * FROM EQP_T'; until i = 1;",
                                                      ['? WHERE A = 1', EQP+' WHERE A = 1'], {'EQP_T'}),
    'list that is replaced after its use': ("L := TStringList.Create; repeat <'SELECT * FROM LOT_T ' + L.Text> L.Clear; L.Add('WHERE A = 1'); until i = 1;",
                                            [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'set in front of CONTINUE': ("repeat <'SELECT * FROM LOT_T' + w> if i = 2 then begin w := ' WHERE A = 1'; Continue; end; w := ' WHERE B = 1'; until i = 1;",
                                 [LOT, LOT+' WHERE A = 1', LOT+' WHERE B = 1'], {'LOT_T'}),
    'inner loop': ("repeat for i := 0 to 1 do begin <'SELECT * FROM LOT_T' + w> end; w := ' WHERE A = 1'; until Tag = 1;", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'inner loop that collects': ("repeat s := ''; for i := 0 to 1 do s := s + w; <'SELECT * FROM LOT_T' + s> w := ' WHERE A = 1'; until Tag = 1;", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'field that is set after its use': ("repeat <'SELECT * FROM LOT_T ' + FCond> FCond := 'WHERE A = 1'; until i = 1;", [LOT+' WHERE A = 1', LOT+' ⟨?⟩'], {'LOT_T'}),
    'texts of two loops': ("repeat for i := 0 to 1 do begin <'SELECT * FROM LOT_T' + w + t> w := ' WHERE A = 1'; end; t := ' ORDER BY A'; until Tag = 1;",
                           [LOT, LOT+' ORDER BY A', LOT+' WHERE A = 1', LOT+' WHERE A = 1 ORDER BY A'], {'LOT_T'}),
    'WHILE runs a statement': ("while Fetch('SELECT * FROM LOT_T' + w) do w := ' WHERE A = 1';", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'text that a condition hands to a routine': ("repeat if Exists('SELECT * FROM LOT_T' + w) then Beep; w := ' WHERE A = 1'; until i = 1;", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    # What a loop only repeats is listed once: columns with a separator between them.
    'separator that starts empty': ("for i := 0 to 3 do begin s := s + w + L[i]; w := ','; end; <'SELECT * FROM LOT_T WHERE A IN (' + s + ')'>",
                                    [LOT+' WHERE A IN ()', LOT+' WHERE A IN (⟨?⟩)'], {'LOT_T'}),
    'separator of a list': ("L := TStringList.Create; for i := 0 to 3 do begin L.Add(w + Names[i]); w := ','; end; <'SELECT * FROM LOT_T WHERE A IN (' + L.Text + ')'>",
                            [LOT+' WHERE A IN ()', LOT+' WHERE A IN (⟨?⟩ )'], {'LOT_T'}),
    'the same loop twice': (2*"s := ''; w := ''; for i := 0 to 3 do begin t := ''; if i = 1 then Continue; t := L[i]; s := s + w + t; if w = '' then w := ','; end; "+"<'SELECT * FROM LOT_T WHERE A IN (' + s + ')'>",
                            [LOT+' WHERE A IN ()', LOT+' WHERE A IN (⟨?⟩)'], {'LOT_T'}),
    'list that a loop clears': ("for i := 0 to 9 do begin s := s + L[i] + ','; if i = 5 then s := ''; end; <'SELECT * FROM LOT_T WHERE A IN (' + s + ')'>",
                                [LOT+' WHERE A IN ()', LOT+' WHERE A IN (⟨?⟩,)'], {'LOT_T'}),
    'text that only a condition reads': ("for i := 0 to 3 do begin if w = '' then w := ' WHERE ' else w := ' AND '; s := s + w + 'A = 1'; end; <'SELECT * FROM LOT_T' + s>",
                                         [LOT, LOT+' AND A = 1', LOT+' WHERE A = 1'], {'LOT_T'}),
    'separator with a table': ("for i := 0 to 3 do begin s := s + w + 'SELECT * FROM LOT_T'; w := ' UNION SELECT * FROM EQP_T UNION '; end; <s>",
                               [LOT, LOT+' UNION '+EQP+' UNION '+LOT], {'LOT_T', 'EQP_T'}),
    'unknown part of a later round': ("for i := 0 to 3 do begin s := s + w; w := Edit1.Text; end; <'SELECT * FROM LOT_T' + s>", ['? SELECT * FROM LOT_T⟨?⟩', LOT], {'LOT_T'}),
    'BREAK keeps the text': ("while True do begin s := 'SELECT * FROM LOT_T'; if i = 1 then Break; s := 'SELECT * FROM EQP_T'; end; <s>",
                             [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'CONTINUE': ("t := 'LOT_T'; for i := 0 to 3 do begin if i = 1 then begin t := 'EQP_T'; Continue; end; <'SELECT * FROM ' + t> end;",
                 [EQP, LOT], {'LOT_T', 'EQP_T'}),
    # A list ends every line with a line break, an edit does not.
    'text of a list': ("L.Text := 'SELECT * FROM LOT_T'; <L.Text + 'WHERE A = 1'>", [LOT+' WHERE A = 1'], {'LOT_T'}),
    'text of an edit': ("Edit1.Text := 'LOT_'; <'SELECT * FROM ' + Edit1.Text + 'T'>", [LOT], {'LOT_T'}),
    'list and string belong together': ('''if i = 1 then begin L.Text := 'SELECT * FROM LOT_T'; s := 'JOIN EQP_T ON 1 = 1' end
  else begin L.Text := 'SELECT * FROM WIP_T'; s := 'WHERE A = 1' end; L.Add(s); s := L.Text; <s>''', [LOT+' JOIN EQP_T ON 1 = 1', 'SELECT * FROM WIP_T WHERE A = 1'], {'LOT_T', 'EQP_T', 'WIP_T'}),
    # A control character separates words. A printed one belongs to the name.
    'line breaks that become blanks': ("s := 'SELECT *'#13#10'FROM LOT_T'#13#10'WHERE A = 1'; <StringReplace(s, #13#10, ' ', [rfReplaceAll])>", [LOT+' WHERE A = 1'], {'LOT_T'}),
    'line breaks that lose a half': ("s := 'SELECT *'#13#10'FROM LOT_T'#13#10'WHERE A = 1'; <StringReplace(s, #10, '', [rfReplaceAll])>", [LOT+' WHERE A = 1'], {'LOT_T'}),
    'first line break': ("s := 'SELECT *'#13#10'FROM LOT_T'#13#10'WHERE A = 1'; <StringReplace(s, #13#10, ' /* X */ ', [])>", ['SELECT * /* X */ FROM LOT_T WHERE A = 1'], {'LOT_T'}),
    'character codes': ("<'SELECT * FROM LOT'#95'T'#13#10'WHERE A = '#39'X'#39>", [LOT+" WHERE A = 'X'"], {'LOT_T'}),
    'Chr': ("<'SELECT * FROM LOT' + Chr(95) + 'T' + Chr($0D) + 'WHERE A = 1'>", [LOT+' WHERE A = 1'], {'LOT_T'}),
    'Chr of a variable': ("<'SELECT * FROM LOT' + Chr(i) + 'T'>", ['? SELECT * FROM LOT⟨?⟩T'], set()),
    'Chr above 127 depends on the code page': ("<'SELECT * FROM LOT'#200'T'>", ['? SELECT * FROM LOT⟨?⟩T'], set()),
    'Trim joins the parts of a name': ("<'SELECT * FROM LOT' + Trim(' _T ')>", [LOT], {'LOT_T'}),
    'TrimLeft keeps the space behind': ("<'SELECT * FROM LOT' + TrimLeft(' _T ') + 'WHERE A = 1'>", [LOT+' WHERE A = 1'], {'LOT_T'}),
    'UpperCase of a part': ("<UpperCase('select * from lot_t where a = ') + Edit1.Text>", [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    'Format with a width': ("<Format('SELECT * FROM LOT_%.3d', [7])>", ['SELECT * FROM LOT_007'], {'LOT_007'}),
    'Format cuts a text': ("<Format('SELECT * FROM %.5s', ['LOT_TEMP'])>", [LOT], {'LOT_T'}),
    'Format of an unknown value': ("<Format('SELECT * FROM LOT_%d', [i])>", ['? SELECT * FROM LOT_⟨?⟩'], set()),
    'StringReplace changes the first match': ("<StringReplace('SELECT * FROM #T, #T', '#T', 'LOT_T', [])>", [LOT+', #T'], {'LOT_T'}),
    'StringReplace of an unknown part': ("s := Edit1.Text; <StringReplace('SELECT * FROM LOT_T', s, 'EQP_T', [])>", ['? ⟨?⟩'], set()),
    'QuotedStr': ("<'SELECT * FROM LOT_T WHERE A = ' + QuotedStr('it''s')>", [LOT+" WHERE A = 'it''s'"], {'LOT_T'}),
    'Delete at a known place': ("s := 'SELECT * FROM XLOT_T'; Delete(s, 15, 1); <s>", [LOT], {'LOT_T'}),
    'Delete at an unknown place': ("s := 'SELECT * FROM XLOT_T'; Delete(s, Pos('X', s), 1); <s>", ['? ⟨?⟩'], set()),
    'Delete behind an unknown part': ("s := 'SELECT * FROM ' + Edit1.Text + 'XLOT_T'; Delete(s, 16, 1); <s>", ['? ⟨?⟩'], set()),
    'last word cut off': ("s := 'SELECT * FROM LOT_T WHERE A = ' + Edit1.Text + ' AND '; SetLength(s, Length(s) - 5); <s>",
                          [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    'one character replaced': ("s := 'SELECT * FROM XOT_T'; s[15] := 'L'; <s>", ['? ⟨?⟩'], set()),
    'string that nobody filled': ("LoadSql(s); <s>", ['? ⟨?⟩'], set()),
    'condition that fills a string': ("if not LoadSql(s) then s := 'SELECT * FROM LOT_T'; <s>", ['? ⟨?⟩', LOT], {'LOT_T'}),
    'condition that only reads a string': ("if Length(s) = 0 then t := 'x'; if i = 1 then s := ' WHERE A = 1'; <'SELECT * FROM LOT_T' + s>", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'local string that is empty': ("<'SELECT * FROM LOT_T' + s>", [LOT], {'LOT_T'}),
    # Build settings are chosen by the compiler. The source shows every build, never a mixture of two.
    'build setting': ("{$IFDEF X}t := 'LOT_T';{$ELSE}t := 'EQP_T';{$ENDIF} <'SELECT * FROM ' + t>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'build setting inside an expression': ("t := {$IFDEF X}'LOT_T'{$ELSE}'EQP_T'{$ENDIF}; <'SELECT * FROM ' + t>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'build setting without ELSE': ("s := 'SELECT * FROM LOT_T'; (*$IFDEF X*)s := s + ' WHERE A = 1';(*$ENDIF*) <s>", [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'build setting with an unknown part': ("{$IFDEF X}s := 'SELECT * FROM LOT_T';{$ELSE}s := Edit1.Text;{$ENDIF} <s>", ['? ⟨?⟩', LOT], {'LOT_T'}),
    'build setting that is asked in three ways': ('''{$IFDEF X}s := 'FABA';{$ELSE}s := 'FABB';{$ENDIF}
  {$IF NOT DEFINED(X)}t := '.WIP';{$ELSE}t := '.LOT';{$IFEND} {$IFNDEF X}w := '_2';{$ELSE}w := '_1';{$ENDIF} <'SELECT * FROM ' + s + t + w>''',
                                                  ['SELECT * FROM FABA.LOT_1', 'SELECT * FROM FABB.WIP_2'], {'FABA.LOT_1', 'FABB.WIP_2'}),
    'build settings inside each other': ("{$IFDEF X}t := 'LOT_T';{$IFDEF Y}t := t + '_TEST';{$ENDIF}{$ELSE}t := 'EQP_T';{$ENDIF} <'SELECT * FROM ' + t>",
                                         [EQP, LOT, LOT+'_TEST'], {'LOT_T', 'LOT_T_TEST', 'EQP_T'}),
    'build setting for a branch': ("if i = 1 then t := 'LOT_T' {$IFDEF X}else t := 'EQP_T'{$ENDIF}; <'SELECT * FROM ' + t>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'ELSEIF': ("{$IF DEFINED(X)}t := 'LOT_T';{$ELSEIF DEFINED(Y)}t := 'EQP_T';{$ELSE}t := 'WIP_T';{$IFEND} <'SELECT * FROM ' + t>",
               [EQP, LOT, 'SELECT * FROM WIP_T'], {'LOT_T', 'EQP_T', 'WIP_T'}),
    'a setting for each site': (''.join(f"{{$IFDEF SITE{i}}}t := 'T{i}';{{$ENDIF}}" for i in range(12))+" <'SELECT * FROM ' + t>",
                                [f'SELECT * FROM T{i}' for i in range(12)], {f'T{i}' for i in range(12)}),
    # No site, or two at once, leaves something that nobody can compile.
    'a text for each site': ("t := "+''.join(f"{{$IFDEF SITE{i}}}'T{i}'{{$ENDIF}} " for i in range(5))+"; <'SELECT * FROM ' + t>",
                             [f'SELECT * FROM T{i}' for i in range(5)], {f'T{i}' for i in range(5)}),
    'a variable for each site': ("s := 'LOT_T'; w := 'EQP_T'; t := {$IFDEF X} s {$ENDIF}{$IFDEF Y} w {$ENDIF}; <'SELECT * FROM ' + t>", [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'directive that is switched off': ("t := 'EQP_T'; { $IFDEF X} t := 'LOT_T'; { $ENDIF} <'SELECT * FROM ' + t>", [LOT], {'LOT_T'}),
    'directive behind a dot': ("t := 'EQP_T'; {.$IFDEF X} t := 'LOT_T'; {.$ENDIF} <'SELECT * FROM ' + t>", [LOT], {'LOT_T'}),
    'names side by side': ("s := 'LOT'; w := '_T'; t := s w; <'SELECT * FROM ' + t>", ['? SELECT * FROM ⟨?⟩'], set()),
    'texts side by side': ("t := 'LOT' '_T'; <'SELECT * FROM ' + t>", ['? SELECT * FROM ⟨?⟩'], set()),
}
CONSTANTS = "unit {0};\ninterface\nconst T_LOT = '{1}';\nimplementation\nend.\n"
BY_CONSTANT = method("  with Q do begin SQL.Text := 'SELECT * FROM ' + T_LOT; Open; end;")

# Complete sources: components, helpers and other methods.
FORMS = {
    'two texts, one table': (delphi('''  with Q do begin
    SQL.Text := 'SELECT * FROM LOT_T WHERE A = 1'; Open; Close;
    SQL.Text := 'SELECT * FROM LOT_T WHERE A = 2'; Open;
  end;'''), [LOT+' WHERE A = 1', LOT+' WHERE A = 2'], {'LOT_T'}),
    'one text, two places': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.Open;\n  Q.Close;\n  Q.Open;"), [LOT, LOT], {'LOT_T'}),
    'one text, two places in WITH': (delphi("  with Q do begin\n    SQL.Text := 'SELECT * FROM LOT_T';\n    Open;\n    Close;\n    Open;\n  end;"), [LOT, LOT], {'LOT_T'}),
    'two components': (delphi('''  with Q do begin SQL.Text := 'SELECT * FROM LOT_T WHERE A = 1'; Open; end;
  with Q2 do begin SQL.Text := 'SELECT * FROM LOT_T WHERE A = 2'; Open; end;'''), [LOT+' WHERE A = 1', LOT+' WHERE A = 2'], {'LOT_T'}),
    'lines that are only sometimes added': (delphi('''  Q.SQL.Clear;
  Q.SQL.Add('SELECT * FROM LOT_T L');
  if i = 1 then Q.SQL.Add('JOIN EQP_T E ON E.ID = L.ID');
  with Q do Open;'''), [LOT+' L', LOT+' L JOIN EQP_T E ON E.ID = L.ID'], {'LOT_T', 'EQP_T'}),
    'set in one branch, unknown before': (delphi("  if i = 1 then Q.SQL.Text := 'SELECT * FROM LOT_T';\n  with Q do Open;"), ['? ⟨?⟩', LOT], {'LOT_T'}),
    # What a called method has set is what the next lines go on with.
    'statement that a called method begins': (delphi("  Lots;\n  Q.SQL.Add('WHERE A = 1');\n  Q.Open;", method("  Q.SQL.Text := 'SELECT * FROM LOT_T';", name='Lots'),
        method("  Q.SQL.Text := 'SELECT * FROM EQP_T';", name='Eqps'), method("  Eqps;\n  Q.SQL.Text := Q.SQL.Text + ' WHERE B = 1';\n  Q.Open;", name='B'),
        methods='procedure Lots; procedure Eqps; procedure B; procedure A;'), [EQP, EQP+' WHERE B = 1', LOT, LOT+' WHERE A = 1'], {'LOT_T', 'EQP_T'}),
    'statement that one branch begins in a called method': (delphi("  if i = 1 then Lots else Q.SQL.Text := 'SELECT * FROM EQP_T';\n  Q.SQL.Add('WHERE A = 1');\n  Q.Open;",
        method("  Q.SQL.Text := 'SELECT * FROM LOT_T';", name='Lots'), methods='procedure Lots; procedure A;'), [EQP+' WHERE A = 1', LOT, LOT+' WHERE A = 1'], {'LOT_T', 'EQP_T'}),
    'line of a statement that a called method begins': (delphi("  Lots;\n  Q.SQL[1] := 'FROM EQP_T';\n  Q.Open;", method("  Q.SQL.Text := 'SELECT *';\n  Q.SQL.Add('FROM LOT_T');", name='Lots'),
        method("  Q.SQL.Text := 'SELECT A';\n  Q.SQL.Add('FROM TOOL_T');", name='Tools'), methods='procedure Lots; procedure Tools; procedure A;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'second half of a UNION': (delphi("  Lots;\n  Q.SQL.Add('SELECT A FROM EQP_T');\n  Q.Open;", method("  Q.SQL.Text := 'SELECT A FROM LOT_T UNION';", name='Lots'),
        methods='procedure Lots; procedure A;'), ['SELECT A FROM LOT_T UNION', 'SELECT A FROM LOT_T UNION SELECT A FROM EQP_T'], {'LOT_T', 'EQP_T'}),
    # SELECT begins a statement, unless the caller has begun it already.
    'called method adds the SELECT of an INSERT': (delphi("  Q.SQL.Clear;\n  Q.SQL.Add('INSERT INTO LOT_T (A)');\n  AddRows;\n  Q.ExecSQL;", method("  Q.SQL.Add('SELECT A FROM EQP_T');", name='AddRows'),
        methods='procedure AddRows; procedure A;'), ['INSERT INTO LOT_T (A) SELECT A FROM EQP_T'], {'LOT_T', 'EQP_T'}),
    'helper adds the SELECT of an INSERT': (delphi("  Q.SQL.Text := 'INSERT INTO LOT_T (A)';\n  AddRows(Q);\n  Q.ExecSQL;", method("  D.SQL.Add('/* rows */');\n  D.SQL.Add('SELECT A FROM EQP_T');", name='AddRows', args='(D: TQuery)'),
        methods='procedure AddRows(D: TQuery); procedure A;'), ['INSERT INTO LOT_T (A) /* rows */ SELECT A FROM EQP_T'], {'LOT_T', 'EQP_T'}),
    'helper adds the SELECT of an INSERT to the lines': (delphi("  Q.SQL.Text := 'INSERT INTO LOT_T (A)';\n  AddRows(Q.SQL);\n  Q.ExecSQL;", method("  L.Add('SELECT A FROM EQP_T');", name='AddRows', args='(L: TStrings)'),
        methods='procedure AddRows(L: TStrings); procedure A;'), ['INSERT INTO LOT_T (A) SELECT A FROM EQP_T', 'SELECT A FROM EQP_T'], {'LOT_T', 'EQP_T'}),
    'method that removes its own line again': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  if i = 1 then Q.SQL.Add('JOIN EQP_T ON 1 = 1') else Attempt;\n  with Q do Open;",
        method("  Q.SQL.Add('SELECT * FROM TOOL_T');\n  Q.SQL.Delete(Q.SQL.Count - 1);", name='Attempt'), methods='procedure Attempt; procedure A;'), [LOT, LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'helper that runs what the caller begins': (delphi("  Q.SQL.Text := 'INSERT INTO LOT_T (A)';\n  Run(Q);", method("  D.SQL.Add('SELECT A FROM EQP_T');\n  D.ExecSQL;", name='Run', args='(D: TQuery)'),
        methods='procedure Run(D: TQuery); procedure A;'), ['INSERT INTO LOT_T (A) SELECT A FROM EQP_T', 'SELECT A FROM EQP_T'], {'LOT_T', 'EQP_T'}),
    'filter that a helper adds only sometimes': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T WHERE 1 = 1';\n  AddFilter(Q.SQL);\n  Q.Open;", method("  if Tag = 1 then L.Add('AND A = 1');", name='AddFilter', args='(L: TStrings)'),
        methods='procedure AddFilter(L: TStrings); procedure A;'), [LOT+' WHERE 1 = 1', LOT+' WHERE 1 = 1 AND A = 1'], {'LOT_T'}),
    'text that a helper replaces only sometimes': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  UseEqp(Q.SQL);\n  Q.Open;", method("  if Tag = 1 then L.Text := 'SELECT * FROM EQP_T';", name='UseEqp', args='(L: TStrings)'),
        methods='procedure UseEqp(L: TStrings); procedure A;'), [EQP, EQP, LOT], {'LOT_T', 'EQP_T'}),
    # What one component held before belongs to that component alone.
    'text of another component': (delphi("  Q.SQL.Add('AND A = 1');\n  Q2.SQL.Text := Q.SQL.Text;\n  Q2.Open;", method("  Q2.SQL.Text := 'SELECT * FROM LOT_T WHERE 1 = 1';\n  Q2.Open;", name='B'),
        methods='procedure B; procedure A;'), ['? ⟨?⟩ AND A = 1', LOT+' WHERE 1 = 1'], {'LOT_T'}),
    'text of the same component': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.SQL.Text := Q.SQL.Text + 'WHERE A = 1';\n  Q.Open;"), [LOT+' WHERE A = 1'], {'LOT_T'}),
    # A field is empty until a method sets it. FormCreate runs before all others.
    'field that may not be set yet': (delphi("  with Q do begin SQL.Text := 'SELECT * FROM LOT_T WHERE 1 = 1' + FSQL; Open; end;", method("  FSQL := ' AND A IN (SELECT A FROM EQP_T)';", name='B'),
        methods='procedure B; procedure A;'), [LOT+' WHERE 1 = 1', LOT+' WHERE 1 = 1 AND A IN (SELECT A FROM EQP_T)'], {'LOT_T', 'EQP_T'}),
    'field that is always set': (delphi("  with Q do begin SQL.Text := 'SELECT * FROM LOT_T WHERE 1 = 1' + FSQL; Open; end;", method("  FSQL := ' AND A IN (SELECT A FROM EQP_T)';", name='FormCreate'),
        methods='procedure FormCreate; procedure A;'), [LOT+' WHERE 1 = 1 AND A IN (SELECT A FROM EQP_T)'], {'LOT_T', 'EQP_T'}),
    'field that gets another text before anybody sees it': (delphi("  with Q do begin SQL.Text := FSQL; Open; end;", method("  FSQL := 'SELECT * FROM LOT_T';\n  FSQL := Edit1.Text;", name='B'),
        methods='procedure B; procedure A;'), ['? ⟨?⟩'], set()),
    'field that a called method sees': (delphi("  FSQL := 'SELECT * FROM LOT_T';\n  Run;\n  FSQL := '';", method("  with Q do begin SQL.Text := FSQL; Open; end;", name='Run'),
        methods='procedure Run; procedure A;'), [LOT], {'LOT_T'}),
    'field that a called method sets only sometimes': (delphi("  FTable := 'LOT_T';\n  UseEqp;\n  with Q do begin SQL.Text := 'SELECT * FROM ' + FTable; Open; end;", method("  if Tag = 1 then FTable := 'EQP_T';", name='UseEqp'),
        methods='FTable: string; procedure UseEqp; procedure A;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'result that one branch sets': (delphi("  with Q do begin SQL.Text := 'SELECT * FROM ' + TableOf; Open; end;", method("  if Tag = 1 then Result := 'LOT_T';", name='TableOf', head='function', args=': string'),
        methods='function TableOf: string; procedure A;'), ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'statement of a component that another method clears': (delphi("  Q.SQL.Add('FROM LOT_T');\n  Q.SQL.Insert(0, 'SELECT *');\n  Q.Open;", method('  Q.SQL.Clear;', name='Reset'),
        methods='procedure Reset; procedure A;'), [LOT, 'SELECT * ⟨?⟩ FROM LOT_T'], {'LOT_T'}),
    'unknown inside TRY': (delphi("  try\n    Q.SQL.Text := Edit1.Text;\n    Q.Open;\n  except\n  end;"), ['? ⟨?⟩'], set()),
    'unknown from a file': (delphi("  with Q do begin SQL.LoadFromFile('x.sql'); Open; end;"), ['? ⟨?⟩'], set()),
    'text given to Open': (delphi("  with Q do begin SQL.Text := 'SELECT * FROM LOT_T'; Open; end;\n  Q.Open('SELECT * FROM EQP_T');"), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'statement without a query': (delphi("  with Q do begin SQL.Text := 'DROP TABLE TMP_T'; ExecSQL; end;"), ['? DROP TABLE TMP_T'], set()),
    'single word': (delphi("  if i = 1 then s := 'COMMIT;' else if i = 2 then s := 'GET_LOT(1, 2)' else s := 'SELECT * FROM LOT_T';\n  with Q do begin SQL.Text := s; ExecSQL; end;"),
                    ['? COMMIT;', '? GET_LOT(1, 2)', LOT], {'LOT_T'}),
    'parameter of a method that swallows an exception': (delphi("  Build(s);\n  with Q do begin SQL.Text := s; Open; end;",
        method("  try x := 'SELECT * FROM LOT_T'; Check; x := 'SELECT * FROM EQP_T'; except end;", name='Build', args='(var x: string)'), methods='procedure Build(var x: string); procedure A;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'exception out of a nested routine': (delphi("  s := ''; try Near; except with Q do begin SQL.Text := s; Open; end; end;",
                                                 var="s: string;\nprocedure Near;\nbegin\n  s := 'SELECT * FROM LOT_T'; Check; s := 'SELECT * FROM EQP_T';\nend;"), [LOT], {'LOT_T'}),
    'Open that fails with a text of its own': (delphi("  try Q.Open('SELECT * FROM LOT_T'); except with Q do Open; end;"), ['? ⟨?⟩', LOT, LOT], {'LOT_T'}),
    'variables of a method without a name': (delphi("  Each(procedure var z, u: string; begin z := 'LOT_T'; with Q do begin SQL.Text := 'SELECT * FROM ' + z; Open; end; end, 1);"), [LOT], {'LOT_T'}),
    'method that fails after it has set a field': (delphi("  FSQL := 'SELECT * FROM EQP_T';\n  try B; except with Q do begin SQL.Text := FSQL; Open; end; end;", method("  FSQL := 'SELECT * FROM LOT_T';", name='B'),
                                                          methods='procedure B; procedure A;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'exception that a nested routine handles': (delphi("  try s := 'SELECT * FROM LOT_T'; Check; s := 'SELECT * FROM EQP_T'; except Near; end;",
                                                      var='s: string;\nprocedure Near;\nbegin\n  with Q do begin SQL.Text := s; Open; end;\nend;'), [LOT], {'LOT_T'}),
    'command that is added': (delphi("  Q.SQL.Add('DROP TABLE TMP_T');\n  with Q do ExecSQL;"), ['? DROP TABLE TMP_T'], set()),
    'command that only goes on': (delphi("  Q.SQL.Add('DROP COLUMN B');\n  with Q do ExecSQL;"), ['? ⟨?⟩ DROP COLUMN B'], set()),
    'command behind a method that only clears': (delphi("  Q.SQL.Add('DROP');\n  Q.SQL.Add('TABLE TMP_T');\n  Q.ExecSQL;", method('  Q.SQL.Clear;', name='B'), methods='procedure B; procedure A;'), ['? DROP TABLE TMP_T'], set()),
    'command in front of a field': (delphi("  with Q do begin SQL.Text := 'CREATE TABLE TMP_T' + FSQL; ExecSQL; end;", method("  FSQL := ' AS SELECT * FROM LOT_T';", name='B'), methods='procedure B; procedure A;'),
                                    ['? CREATE TABLE TMP_T', '? CREATE TABLE TMP_T AS SELECT * FROM LOT_T'], set()),
    'command in front of a function of a field': (delphi("  with Q do begin SQL.Text := 'CREATE TABLE TMP_T ' + Trim(FSQL); ExecSQL; end;", method("  FSQL := 'AS SELECT * FROM LOT_T';", name='B'), methods='procedure B; procedure A;'),
                                                  ['? CREATE TABLE TMP_T', '? CREATE TABLE TMP_T AS SELECT * FROM LOT_T'], set()),
    'word behind a comment': (delphi("  if i = 1 then s := '/* x */ COMMIT' else s := 'SELECT * FROM LOT_T';\n  with Q do begin SQL.Text := s; ExecSQL; end;"), ['? /* x */ COMMIT', LOT], {'LOT_T'}),
    'only a comment': (delphi("  if i = 1 then s := '/* SELECT */ -- x' else s := 'SELECT * FROM LOT_T';\n  with Q do begin SQL.Text := s; ExecSQL; end;"), [LOT], {'LOT_T'}),
    'word that a helper gets': (delphi("  Run('done'); Run('SELECT * FROM LOT_T');"), [LOT], {'LOT_T'}),
    # Nobody may have set the field. Then only a statement that is complete without it counts.
    'field that two calls need': (delphi("  with Q do begin SQL.Text := Trim(FSQL) + ' WHERE A = 1'; Open; end;", method("  FSQL := 'SELECT * FROM LOT_T';", name='B'),
                                         methods='procedure B; procedure A;'), [LOT+' WHERE A = 1'], {'LOT_T'}),
    'two fields that can be empty': (delphi("  with Q do begin SQL.Text := Trim(FTable) + ' ' + FSQL; Open; end;", method("  FSQL := 'SELECT * FROM LOT_T';", name='B'),
                                            method("  FTable := 'SELECT * FROM EQP_T UNION';", name='C'), methods='procedure B; procedure C; procedure A;'), [LOT, EQP+' UNION', EQP+' UNION '+LOT], {'LOT_T', 'EQP_T'}),
    'field in front of another one': (delphi("  with Q do begin SQL.Text := Trim(FTable) + ' ' + FSQL; Open; end;", method("  FSQL := 'SELECT * FROM LOT_T';", name='B'),
                                             method("  FTable := '/* X */';", name='C'), methods='procedure B; procedure C; procedure A;'), ['? ⟨?⟩ SELECT * FROM LOT_T'], set()),
    'last line removed': (delphi('''  Q.SQL.Add('SELECT * FROM LOT_T'); Q.SQL.Add('WHERE A = ' + Edit1.Text); Q.SQL.Add('AND');
  Q.SQL.Delete(Q.SQL.Count - 1);
  with Q do Open;'''.replace('Q.SQL.Add', 'Q.SQL.Clear; Q.SQL.Add', 1)), [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    # Text := can bring line breaks along, so nobody knows which line has number 1. Every Add is one line.
    'line of a text with unknown line breaks': (delphi('''  Q.SQL.Text := 'SELECT ' + Edit1.Text;
  Q.SQL.Add('FROM LOT_T');
  Q.SQL[1] := 'FROM EQP_T';
  with Q do Open;'''), ['? ⟨?⟩ FROM EQP_T'], set()),
    'line of a list built line by line': (delphi('''  Q.SQL.Clear;
  Q.SQL.Add('SELECT ' + Edit1.Text);
  Q.SQL.Add('FROM LOT_T');
  Q.SQL[1] := 'FROM EQP_T';
  with Q do Open;'''), ['SELECT ⟨?⟩ FROM EQP_T'], {'EQP_T'}),
    'other statement with a parameter': (delphi('  Drop(Edit1.Text);', method("  with Q do begin SQL.Text := 'DROP TABLE ' + x; ExecSQL; end;", name='Drop', args='(x: string)'),
        methods='procedure Drop(x: string); procedure A;'), ['? DROP TABLE ⟨?⟩'], set()),
    'result of a function that returns early': (delphi('  with Q do begin SQL.Text := Sel(i); Open; end;', method('''  if n = 1 then begin Result := 'SELECT * FROM LOT_T'; Exit; end;
  Result := 'SELECT * FROM EQP_T';''', name='Sel', head='function', args='(n: Integer): string'), methods='function Sel(n: Integer): string; procedure A;'),
        [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'method returns early': (delphi('  Prepare;\n  with Q do Open;', method('''  if Tag = 1 then begin Q.SQL.Text := 'SELECT * FROM LOT_T'; Exit; end;
  Q.SQL.Text := 'SELECT * FROM EQP_T';''', name='Prepare'), methods='procedure Prepare; procedure A;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'VAR parameter adds a table': (delphi("  s := 'SELECT * FROM LOT_T'; AddJoin(s);\n  with Q do begin SQL.Text := s; Open; end;",
        method("  x := x + ' JOIN EQP_T ON 1 = 1';", name='AddJoin', args='(var x: string)'), methods='procedure AddJoin(var x: string); procedure A;'),
        [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'routine outside the project fills the text': (delphi("  if i = 1 then s := 'SELECT * FROM LOT_T' else LoadSql(s);\n  with Q do begin SQL.Text := s; Open; end;"),
        ['? ⟨?⟩', LOT], {'LOT_T'}),
    'field that another method builds': (delphi('  Prepare;\n  with Q do begin SQL.Text := FSQL; Open; end;',
        method("  FSQL := 'SELECT * FROM LOT_T';\n  if Tag = 1 then FSQL := FSQL + ' WHERE A = 1';", name='Prepare'), methods='procedure Prepare; procedure A;'),
        [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'helper with a known and an unknown text': (delphi("  if i = 1 then s := 'SELECT * FROM LOT_T' else s := Edit1.Text;\n  OpenSQL(Q, s);",
        method('  D.SQL.Text := x; D.Open;', name='OpenSQL', args='(D: TQuery; x: string)'), methods='procedure OpenSQL(D: TQuery; x: string); procedure A;'),
        ['? ⟨?⟩', LOT], {'LOT_T'}),
    'name that a helper changes': (several('  Mid(s);', ('Low', "  with Q do begin SQL.Text := 'CREATE TABLE BK' + x + ' (ID INT)'; ExecSQL; end;", '(x: string)'), ('Mid', '  Low(Copy(x, 1, 8));', '(x: string)'), ('B', '  Mid(x);', '(x: string)')),
        ['? CREATE TABLE BK⟨?⟩ (ID INT)'], set()),
    'helper that nobody calls': (delphi('  Beep;', method('  with Q do begin SQL.Text := x; Open; end;', name='Run', args='(x: string)'),
        methods='procedure Run(x: string); procedure A;'), ['? ⟨?⟩'], set()),
    'helper adds a filter and opens': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T WHERE 1 = 1';\n  Go(Q);", method("  D.SQL.Add('AND A = 1'); D.Open;", name='Go', args='(D: TQuery)'),
        methods='procedure Go(D: TQuery); procedure A;'), [LOT+' WHERE 1 = 1 AND A = 1'], {'LOT_T'}),
    'value inside a statement is not an unknown statement': (delphi('  Find(Edit1.Text);', method(
        "  with Q do begin SQL.Text := 'SELECT * FROM LOT_T WHERE ID = ' + x; Open; end;", name='Find', args='(x: string)'), methods='procedure Find(x: string); procedure A;'),
        [LOT+' WHERE ID = ⟨?⟩'], {'LOT_T'}),
    'three methods share a component': (delphi('  Q.Open;', method("  Q.SQL.Text := 'SELECT * FROM LOT_T';", name='B'), method("  Q.SQL.Add('JOIN EQP_T ON 1 = 1');", name='C'),
        methods='procedure A; procedure B; procedure C;'), [LOT, LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'method adds to a field': (delphi("  FSQL := 'SELECT * FROM LOT_T';\n  AddJoin;\n  Q.SQL.Text := FSQL;\n  Q.Open;",
        method("  FSQL := FSQL + ' JOIN EQP_T ON 1 = 1';", name='AddJoin'), methods='procedure AddJoin; procedure A;'), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'two callers of a method that adds to a field': (delphi("  FSQL := 'SELECT * FROM LOT_T';\n  AddFilter;\n  Q.SQL.Text := FSQL;\n  Q.Open;",
        method("  FSQL := FSQL + ' WHERE A = 1';", name='AddFilter'), method("  FSQL := 'SELECT * FROM EQP_T';\n  AddFilter;\n  Q2.SQL.Text := FSQL;\n  Q2.Open;", name='B'),
        methods='procedure AddFilter; procedure B; procedure A;'), [EQP+' WHERE A = 1', LOT+' WHERE A = 1'], {'LOT_T', 'EQP_T'}),
    'field that is only sometimes set': (delphi("  if i = 1 then FSQL := 'SELECT * FROM LOT_T';\n  with Q do begin SQL.Text := FSQL; Open; end;",
        method("  FSQL := 'SELECT * FROM EQP_T';", name='Prepare'), methods='procedure Prepare; procedure A;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'another method gives a field two statements': (delphi("  Q.SQL.Text := FSQL;\n  Q.Open;", method("  if i = 1 then FSQL := 'SELECT * FROM LOT_T' else FSQL := 'SELECT * FROM EQP_T';", name='B'), methods='procedure A; procedure B;'),
        [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'three methods share a field': (delphi("  Q.SQL.Text := FSQL;\n  Q.Open;", method("  FSQL := 'SELECT * FROM LOT_T';", name='B'), method("  FSQL := FSQL + ' JOIN EQP_T ON 1 = 1';", name='C'),
        methods='procedure A; procedure B; procedure C;'), [LOT, LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'array of statements': (delphi("  Q.SQL.Text := V[1] + ' WHERE A = 1';\n  Q.Open;", 'var V: array[0..1] of string;',
        method("  V[0] := 'SELECT * FROM LOT_T';\n  V[1] := 'SELECT * FROM EQP_T';", name='Prepare'), methods='procedure Prepare; procedure A;'), [EQP+' WHERE A = 1'], {'EQP_T'}),
    'method adds to the component': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  AddJoin;\n  Q.Open;",
        method("  Q.SQL.Add('JOIN EQP_T ON 1 = 1');", name='AddJoin'), methods='procedure AddJoin; procedure A;'), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'helper adds to the component': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  AddJoin(Q);\n  Q.Open;",
        method("  D.SQL.Add('JOIN EQP_T ON 1 = 1');", name='AddJoin', args='(D: TQuery)'), methods='procedure AddJoin(D: TQuery); procedure A;'), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'helper adds lines': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  AddJoin(Q.SQL);\n  Q.Open;",
        method("  L.Add('JOIN EQP_T ON 1 = 1');", name='AddJoin', args='(L: TStrings)'), methods='procedure AddJoin(L: TStrings); procedure A;'), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'helper adds lines and another method opens': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  AddJoin(Q.SQL);\n  AddOrder(Q);",
        method("  L.Add('JOIN EQP_T ON 1 = 1');", name='AddJoin', args='(L: TStrings)'), method("  D.SQL.Add('ORDER BY A');", name='AddOrder', args='(D: TQuery)'), method('  Q.Open;', name='B'),
        methods='procedure AddJoin(L: TStrings); procedure AddOrder(D: TQuery); procedure B; procedure A;'), [LOT+' JOIN EQP_T ON 1 = 1 ORDER BY A'], {'LOT_T', 'EQP_T'}),
    'helper that adds one part at a time': (delphi("  Q.SQL.Clear;\n  AddSQL(Q, 'SELECT *');\n  AddSQL(Q, 'FROM LOT_T');\n  if i = 1 then AddSQL(Q, 'JOIN EQP_T ON 1 = 1');\n  with Q do Open;",
        method('  D.SQL.Add(x);', name='AddSQL', args='(D: TQuery; x: string)'), methods='procedure AddSQL(D: TQuery; x: string); procedure A;'),
        [LOT, LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'text property of a component of the company': (delphi("  if i = 1 then Lookup.Statement.Text := 'SELECT * FROM LOT_T' else Lookup.Statement.Text := 'SELECT * FROM EQP_T';\n  Lookup.Filter.Text := s;"),
        [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'list property that gets more lines': (delphi("  Lookup.Statement.Text := 'SELECT * FROM LOT_T';\n  Lookup.Statement.Add('JOIN EQP_T ON 1 = 1');"), [LOT, LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'library adds lines': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  LibFilter(Q.SQL);\n  Q.Open;"), [LOT, LOT+' ⟨?⟩'], {'LOT_T'}),
    'reading a row adds nothing': (delphi("  LibOpen(Q, 'SELECT * FROM LOT_T');\n  i := Q.FieldByName('A').AsInteger;\n  Q.Locate('A', i, []);"), [LOT], {'LOT_T'}),
    'nested routine changes the text': ({'uLot.pas': unit('''procedure TF.A;
var s: string;
  procedure Add(x: string);
  begin
    s := s + ' ' + x;
  end;
begin
  s := 'SELECT * FROM LOT_T';
  Add('JOIN EQP_T ON 1 = 1');
  if Tag = 1 then Add('WHERE A = 1');
  with Q do begin SQL.Text := s; Open; end;
end;''')}, [LOT+' JOIN EQP_T ON 1 = 1', LOT+' JOIN EQP_T ON 1 = 1 WHERE A = 1'], {'LOT_T', 'EQP_T'}),
    'nested routine changes the text, called without WITH': ({'uLot.pas': unit('''procedure TF.A;
var s: string;
  procedure Add(x: string);
  begin
    s := s + ' ' + x;
  end;
begin
  s := 'SELECT * FROM LOT_T';
  Add('JOIN EQP_T ON 1 = 1');
  Q.SQL.Text := s;
  Q.Open;
end;''')}, [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'nested routine runs what it gets': ({'uLot.pas': unit('''procedure TF.A;
  procedure Run(x: string);
  begin
    Q.SQL.Text := x; Q.ExecSQL;
  end;
begin
  Run('UPDATE LOT_T SET A = 1');
  Run('DELETE FROM EQP_T');
  Run(Edit1.Text);
end;''')}, ['? ⟨?⟩', 'DELETE FROM EQP_T', 'UPDATE LOT_T SET A = 1'], {'LOT_T', 'EQP_T'}),
    'constants that only join others': ({
        'uSql.pas': "unit uSql;\ninterface\nconst HEAD_ = 'SELECT * FROM';\n  LOTS = ' LOT_T';\n  LIMIT = 10;\nimplementation\nend.\n",
        'uLot.pas': unit(method('  '+' '.join(map('with Q do begin SQL.Text := {} Open; end;'.format, ('SELECTED;', 'FILTERED;', "'SELECT * FROM EQP_T WHERE N = ' + IntToStr(NEXT_);")))),
                         uses='uSql', head="const SELECTED = HEAD_ + LOTS;\n  FILTERED: string = SELECTED + ' WHERE A = 1';\n  NEXT_ = LIMIT + 1;")},
        [LOT, LOT+' WHERE A = 1', EQP+' WHERE N = ⟨?⟩'], {'LOT_T', 'EQP_T'}),
    'build setting in constants': ({'uLot.pas': unit(BY_CONSTANT, head="const\n{$IFDEF X}\n  T_LOT = 'LOT_T';\n{$ELSE}\n  T_LOT = 'EQP_T';\n{$ENDIF}")}, [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'build setting in one constant': ({'uLot.pas': unit(BY_CONSTANT, head="const T_LOT = {$IFDEF X}'LOT_T'{$ELSE}'EQP_T'{$ENDIF};")}, [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'constant for each site': ({'uLot.pas': unit(BY_CONSTANT, head="const T_LOT = {$IFDEF X}'LOT_T'{$ENDIF}{$IFDEF Y}'EQP_T'{$ENDIF};")}, [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'function of a unit that a build setting chooses': ({
        **{f'u{x}.pas': f"unit u{x};\ninterface\nfunction LotSql: string;\nimplementation\nfunction LotSql: string;\nbegin\n  Result := 'SELECT * FROM {t}';\nend;\nend.\n" for x, t in (('A', 'LOT_T'), ('B', 'EQP_T'))},
        'uLot.pas': unit(method('  with Q do begin SQL.Text := LotSql; Open; end;'), uses='Classes, {$IFDEF X}uA{$ELSE}uB{$ENDIF}')},
        ['? ⟨?⟩', EQP, LOT], {'LOT_T', 'EQP_T'}),       # the functions list their own text. The caller guesses nothing
    'build setting that chooses a unit': ({'uA.pas': CONSTANTS.format('uA', 'LOT_T'), 'uB.pas': CONSTANTS.format('uB', 'EQP_T'),
                                           'uLot.pas': unit(BY_CONSTANT, uses='Classes, {$IFDEF X}uA{$ELSE}uB{$ENDIF}, Forms')}, [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'last unit of USES': ({'uA.pas': CONSTANTS.format('uA', 'LOT_T'), 'uB.pas': CONSTANTS.format('uB', 'EQP_T'),
                           'uLot.pas': unit(BY_CONSTANT, uses='uB, uA')}, [LOT], {'LOT_T'}),
    'last unit of USES, other order': ({'uA.pas': CONSTANTS.format('uA', 'LOT_T'), 'uB.pas': CONSTANTS.format('uB', 'EQP_T'),
                                        'uLot.pas': unit(BY_CONSTANT, uses='uA, uB')}, [EQP], {'EQP_T'}),
    'replacement in a field': (delphi('''  s := StringReplace(FSQL, '/*filter*/', 'WHERE A = 1', []);
  with Q do begin SQL.Text := s; Open; end;''', method("  FSQL := 'SELECT * FROM LOT_T /*filter*/';", name='FormCreate'), methods='procedure FormCreate; procedure A;'), [LOT+' WHERE A = 1'], {'LOT_T'}),
    'line at an unknown place': (delphi('''  Q.SQL.Text := 'SELECT * FROM LOT_T';
  Q.SQL.Add('WHERE A = 1');
  Q.SQL[i] := 'WHERE A = 2';
  with Q do Open;'''), [LOT+' WHERE A = 1 ⟨?⟩ WHERE A = 2'], {'LOT_T'}),
    'known line after a line at an unknown place': (delphi('''  Q.SQL.Text := 'SELECT *';
  Q.SQL.Add('FROM LOT_T');
  Q.SQL.Add('WHERE A = 1');
  Q.SQL[i] := 'ORDER BY A';
  Q.SQL[1] := 'FROM EQP_T';
  with Q do Open;'''), [EQP+' WHERE A = 1 ⟨?⟩ ORDER BY A'], {'EQP_T'}),
    'table at an unknown place': (delphi('''  Q.SQL.Text := 'SELECT *';
  Q.SQL.Add('FROM LOT_T');
  Q.SQL[i] := 'FROM EQP_T';
  with Q do Open;'''), ['? ⟨?⟩ FROM EQP_T'], set()),
    'new line at an unknown place': (delphi('''  Q.SQL.Text := 'SELECT * FROM LOT_T';
  Q.SQL.Insert(i, 'JOIN EQP_T ON 1 = 1');
  with Q do Open;'''), [LOT+' ⟨?⟩ JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'one of two tables may be gone': (delphi('''  Q.SQL.Text := 'SELECT * FROM LOT_T';
  Q.SQL.Add('JOIN EQP_T ON 1 = 1');
  Q.SQL.Delete(i);
  with Q do Open;'''), ['? ⟨?⟩'], set()),
    'other table after a line is gone': (delphi('''  Q.SQL.Text := 'SELECT *';
  Q.SQL.Add('FROM LOT_T');
  Q.SQL.Delete(i);
  Q.SQL.Add('FROM EQP_T');
  with Q do Open;'''), ['? ⟨?⟩ FROM EQP_T'], set()),
    'new line that names a table of its own': (delphi(TWO_TABLES+'''  Q.SQL[i] := 'AND A IN (SELECT A FROM TOOL_T)';
  with Q do Open;'''), ['⟨?⟩ AND A IN (SELECT A FROM TOOL_T)'], {'TOOL_T'}),
    'line number that is calculated': (delphi('''  Q.SQL.Text := 'SELECT *';
  Q.SQL.Add('FROM LOT_T');
  Q.SQL[2-1] := 'FROM EQP_T';
  with Q do Open;'''), [EQP], {'EQP_T'}),
    'line that is looked up': (delphi('''  Q.SQL.Text := 'SELECT *';
  Q.SQL.Add('FROM LOT_T');
  Q.SQL[Q.SQL.IndexOf('from lot_t')] := 'FROM EQP_T';
  with Q do Open;'''), [EQP], {'EQP_T'}),
    # The list holds the old ORDER BY only after an earlier call. The tables stay either way.
    'line of an earlier call that is looked up': (delphi(TWO_TABLES+'''  Q.SQL.Delete(Q.SQL.IndexOf(FSQL));
  Q.SQL.Add('ORDER BY B');
  with Q do Open;''', method("  FSQL := 'ORDER BY A';", name='FormCreate'), methods='procedure FormCreate; procedure A;'),
        [LOT+' JOIN EQP_T ON 1 = 1 ORDER BY B'], {'LOT_T', 'EQP_T'}),
    'line with an unknown end that is looked up': (delphi(TWO_TABLES+'''  Q.SQL.Add('ORDER BY ' + Edit1.Text);
  Q.SQL.Delete(Q.SQL.IndexOf('ORDER BY ' + Edit2.Text));
  Q.SQL.Add('ORDER BY B');
  with Q do Open;'''), [LOT+' JOIN EQP_T ON 1 = 1 ⟨?⟩ ORDER BY B'], {'LOT_T', 'EQP_T'}),
    'join that is looked up by its beginning': (delphi(TWO_TABLES+'''  Q.SQL.Delete(Q.SQL.IndexOf('JOIN ' + Edit1.Text));
  with Q do Open;'''), ['? ⟨?⟩'], set()),
    'line of another method that is looked up': (delphi("  Q.SQL.Delete(Q.SQL.IndexOf(FSQL));\n  Q.SQL.Add('ORDER BY B');\n  with Q do Open;",
        'procedure TF.Prepare;\nbegin\n'+TWO_TABLES+"  FSQL := 'ORDER BY A';\nend;\n", methods='procedure Prepare; procedure A;'),
        [LOT+' JOIN EQP_T ON 1 = 1', LOT+' JOIN EQP_T ON 1 = 1 ⟨?⟩ ORDER BY B'], {'LOT_T', 'EQP_T'}),
    'line that the same method adds': ({'uLot.pas': unit(method(TWO_TABLES+'''  Q.SQL.Add('ORDER BY A');
  Q.SQL.Delete(Q.SQL.IndexOf(Order_));
  Order_ := 'ORDER BY ' + Edit1.Text;
  Q.SQL.Add(Order_);
  with Q do Open;'''), head="var Order_: string = 'ORDER BY A';")},
        [LOT+' JOIN EQP_T ON 1 = 1 ⟨?⟩ ORDER BY ⟨?⟩', LOT+' JOIN EQP_T ON 1 = 1 ORDER BY ⟨?⟩'], {'LOT_T', 'EQP_T'}),
    'first value of a variable': ({'uLot.pas': unit(method("  with Q do begin SQL.Text := Lots; Open; end;")+method("  Lots := 'SELECT * FROM EQP_T';", name='B'), 'procedure A; procedure B; Q: TQuery;',
        head="var F: TF;\n  X, Y: Integer;\n  Lots: string = 'SELECT * FROM ' + 'LOT_T';")}, [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'parameter with the name of a variable': ({'uLot.pas': unit(method("  with Q do begin SQL.Text := Lots; Open; end;")+method("  Lots := 'SELECT * FROM EQP_T';", name='B')+
        method('  Beep;', name='C', args="(var x: string; Lots: string = 'SELECT * FROM LOT_T')"), "procedure A; procedure B; procedure C(var x: string; Lots: string = 'SELECT * FROM LOT_T'); Lots: string;")},
        [EQP], {'EQP_T'}),
    'line that methods without any SQL name': (delphi(TWO_TABLES+"  Q.SQL.Add('ORDER BY A');\n  Q.SQL.Add('ORDER BY B');\n  if i = 1 then FSQL := 'ORDER BY B';\n  Q.SQL.Delete(Q.SQL.IndexOf(FSQL));\n  with Q do Open;",
        method("  FSQL := 'ORDER BY A';", name='Zero')), [LOT+' JOIN EQP_T ON 1 = 1 ORDER BY A', LOT+' JOIN EQP_T ON 1 = 1 ORDER BY B'], {'LOT_T', 'EQP_T'}),
    'line that a method without any SQL names': (delphi(TWO_TABLES+"  Q.SQL.Add('ORDER BY A');\n  Q.SQL.Delete(Q.SQL.IndexOf(FOrder));\n  with Q do Open;", method("  FOrder := 'ORDER BY A';", name='Zero'),
        methods='procedure Zero; FOrder: string; procedure A;'), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'line that is not found behind an unknown change': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.SQL.Add('WHERE A = 1');\n  Q.SQL[i] := 'WHERE A = 2';\n  Q.SQL.Delete(Q.SQL.IndexOf('ORDER BY A'));\n  with Q do Open;"),
        [LOT+' WHERE A = 1 ⟨?⟩ WHERE A = 2'], {'LOT_T'}),
    'line of a field that can be empty': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.SQL.Add('WHERE A IN (SELECT A FROM EQP_T)');\n  Q.SQL.Delete(Q.SQL.IndexOf(FSQL));\n  with Q do Open;",
        method("  FSQL := 'WHERE A IN (SELECT A FROM EQP_T)';", name='B'), methods='procedure B; procedure A;'), [LOT], {'LOT_T'}),
    'line that a later method names': ({'uLot.pas': unit(method(TWO_TABLES+"  Q.SQL.Delete(Q.SQL.IndexOf(FSQL));\n  with Q do Open;")+method("  FSQL := 'ORDER BY A';", name='B'),
        'procedure A; procedure B; Q: TQuery; FSQL: string;')}, [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'line of a list with two tables in one line': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T, EQP_T';\n  Q.SQL.Add('WHERE A = 1');\n  Q.SQL.Delete(i);\n  with Q do Open;"), ['? ⟨?⟩'], set()),
    'unknown line of another method that is looked up': (delphi("  Q.SQL.Add('ORDER BY A');\n  Q.SQL.Delete(Q.SQL.IndexOf(Edit1.Text));\n  with Q do Open;",
        'procedure TF.Prepare;\nbegin\n'+TWO_TABLES+'end;\n', methods='procedure Prepare; procedure A;'), ['? ⟨?⟩', LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'known and unknown table, one line is gone': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.SQL.Add('UNION SELECT * FROM ' + Edit1.Text);\n  Q.SQL.Delete(i);\n  with Q do Open;"), ['? ⟨?⟩'], set()),
    'unknown line that is looked up': (delphi(TWO_TABLES+'''  Q.SQL.Delete(Q.SQL.IndexOf(Edit1.Text));
  with Q do Open;'''), ['? ⟨?⟩'], set()),
    'line of a text that another method sets': (delphi("  Q.SQL[1] := 'FROM EQP_T';\n  with Q do Open;", PREPARE, methods='procedure Prepare; procedure A;'),
        [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'lines of a text that another method sets': (delphi("  Q.SQL[0] := 'SELECT A';\n  Q.SQL.Add('WHERE A = 1');\n  Q.SQL[2] := 'WHERE A = 2';\n  Q.SQL.Add('ORDER BY A');\n  with Q do Open;",
        PREPARE, methods='procedure Prepare; procedure A;'), [LOT, 'SELECT A FROM LOT_T WHERE A = 2 ORDER BY A'], {'LOT_T'}),
    'last line of a text that another method sets': (delphi("  Q.SQL.Delete(Q.SQL.Count - 1);\n  Q.SQL.Add('FROM EQP_T');\n  with Q do Open;",
        PREPARE, methods='procedure Prepare; procedure A;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'text of three methods': (delphi("  Q.SQL.Add('L');\n  AddJoin;\n  with Q do Open;", method("  Q.SQL.Text := 'SELECT * FROM LOT_T';", name='Prepare'),
        method("  Q.SQL.Add('JOIN EQP_T ON 1 = 1');", name='AddJoin'), methods='procedure Prepare; procedure AddJoin; procedure A;'),
        [LOT, LOT+' JOIN EQP_T ON 1 = 1', LOT+' L JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'line that counts after a method has added others': (delphi("  Q.SQL.Clear;\n  Q.SQL.Add('SELECT ' + Edit1.Text);\n  Q.SQL.Add('FROM LOT_T');\n  AddFilter;\n  Q.SQL[1] := 'FROM EQP_T';\n  with Q do Open;",
        method("  Q.SQL.Add('WHERE A = 1');", name='AddFilter'), methods='procedure AddFilter; procedure A;'), ['SELECT ⟨?⟩ FROM EQP_T WHERE A = 1'], {'EQP_T'}),
    'helper changes a line': (delphi("  Q.SQL.Text := 'SELECT *';\n  Q.SQL.Add('FROM LOT_T');\n  UseEqp(Q);\n  with Q do Open;",
        method("  D.SQL[1] := 'FROM EQP_T';", name='UseEqp', args='(D: TQuery)'), methods='procedure UseEqp(D: TQuery); procedure A;'), [EQP], {'EQP_T'}),
    'line that no longer counts in another method': (delphi("  Q.SQL[1] := 'WHERE A = 1';\n  with Q do Open;",
        method("  Q.SQL.Text := 'SELECT ' + Edit1.Text;\n  Q.SQL.Add('FROM LOT_T');\n  Q.SQL.Add('JOIN EQP_T ON 1 = 1');", name='Prepare'), methods='procedure Prepare; procedure A;'),
        ['? ⟨?⟩ WHERE A = 1', 'SELECT ⟨?⟩ FROM LOT_T JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    # A change whose place is not known yet is no line that IndexOf could find.
    'line that is looked up behind an earlier change': (delphi("  Q.SQL[1] := 'FROM LOT_T';\n  Q.SQL[Q.SQL.IndexOf(FSQL)] := 'ORDER BY B';\n  with Q do Open;",
        method("  Q.SQL.Text := 'SELECT *';\n  Q.SQL.Add('FROM EQP_T');\n  Q.SQL.Add('ORDER BY A');\n  FSQL := 'ORDER BY A';", name='Prepare'), methods='procedure Prepare; procedure A;'),
        [EQP+' ORDER BY A', LOT+' ORDER BY A ⟨?⟩ ORDER BY B'], {'LOT_T', 'EQP_T'}),
    # Each change counts the lines as the changes before it have left them, whoever has set the text.
    'line in front of an earlier change': (delphi("  Q.SQL[1] := 'FROM LOT_T';\n  Q.SQL.Insert(0, '/* X */');\n  with Q do Open;", EQP_LINES, methods='procedure Prepare; procedure A;'),
        ['/* X */ '+LOT+' WHERE A = 1', EQP+' WHERE A = 1'], {'LOT_T', 'EQP_T'}),
    'line that goes in front of an earlier change': (delphi("  Q.SQL.Insert(0, '/* X */');\n  Q.SQL[2] := 'FROM LOT_T';\n  Q.SQL.Delete(0);\n  with Q do Open;", EQP_LINES,
        methods='procedure Prepare; procedure A;'), [EQP+' WHERE A = 1', LOT+' WHERE A = 1'], {'LOT_T', 'EQP_T'}),
    'line that an earlier change has counted': (delphi("  Q.SQL.Add('ORDER BY A');\n  Q.SQL[Q.SQL.Count - 3] := 'FROM LOT_T';\n  Q.SQL.Delete(Q.SQL.IndexOf('ORDER BY A'));\n  with Q do Open;", EQP_LINES,
        methods='procedure Prepare; procedure A;'), [EQP+' WHERE A = 1', LOT+' WHERE A = 1 ORDER BY A ⟨?⟩'], {'LOT_T', 'EQP_T'}),
    # The first line of A is gone again, so A goes on with the text of the other method after all.
    'helper replaces the line that began a statement': (delphi("  Q.SQL.Add('SELECT *');\n  UseJoin(Q);\n  with Q do Open;",
        method("  Q.SQL.Text := 'SELECT * FROM LOT_T';", name='Prepare'), method("  D.SQL[D.SQL.Count - 1] := 'JOIN EQP_T ON 1 = 1';", name='UseJoin', args='(D: TQuery)'),
        methods='procedure Prepare; procedure UseJoin(D: TQuery); procedure A;'), [LOT, LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    # One call sets both, so they come from the same branch. Another call can take the other one.
    'schema and table that a method sets together': (delphi("  Pick(s, t);\n  with Q do begin SQL.Text := 'SELECT * FROM ' + s + t; Open; end;", CHOOSES.format('Pick', '(var a, b: string)'),
        methods='procedure Pick(var a, b: string); procedure A;'), ['SELECT * FROM FABA.LOT_T', 'SELECT * FROM FABB.WIP_T'], {'FABA.LOT_T', 'FABB.WIP_T'}),
    'two calls that set schema and table': (delphi("  Pick(s, t);\n  Pick(w, t);\n  with Q do begin SQL.Text := 'SELECT * FROM ' + s + t; Open; end;", CHOOSES.format('Pick', '(var a, b: string)'),
        methods='procedure Pick(var a, b: string); procedure A;'), [f'SELECT * FROM {x}.{y}' for x in ('FABA', 'FABB') for y in ('LOT_T', 'WIP_T')], {f'{x}.{y}' for x in ('FABA', 'FABB') for y in ('LOT_T', 'WIP_T')}),
    'method that hands on schema and table': (delphi("  PickOne(s, t);\n  with Q do begin SQL.Text := 'SELECT * FROM ' + s + t; Open; end;", CHOOSES.format('Pick', '(var a, b: string)'),
        method("  Pick(x, y);\n  if i = 2 then begin x := 'FABC.'; y := 'EQP_T' end;", name='PickOne', args='(var x, y: string)'), methods='procedure Pick(var a, b: string); procedure PickOne(var x, y: string); procedure A;'),
        ['SELECT * FROM FABA.LOT_T', 'SELECT * FROM FABB.WIP_T', 'SELECT * FROM FABC.EQP_T'], {'FABA.LOT_T', 'FABB.WIP_T', 'FABC.EQP_T'}),
    # Nobody has to set the field before a method adds to it.
    'method that adds to an empty field': (delphi("  with Q do begin SQL.Text := FSQL; Open; end;", method("  FSQL := FSQL + 'SELECT * FROM LOT_T';", name='B'),
        method("  FSQL := '/* X */ ';", name='C'), methods='procedure B; procedure C; procedure A;'), ['/* X */ '+LOT, LOT], {'LOT_T'}),
    'function of a field that can be empty': (delphi("  with Q do begin SQL.Text := 'SELECT * FROM LOT_T' + StringReplace(FSQL, '#', '_', []); Open; end;",
        method("  FSQL := ' UNION SELECT * FROM EQP#T';", name='B'), methods='procedure B; procedure A;'), [LOT, LOT+' UNION '+EQP], {'LOT_T', 'EQP_T'}),
    'blanks of a field': (delphi("  with Q do begin SQL.Text := 'SELECT * FROM LOT' + Trim(FSQL); Open; end;", method("  FSQL := ' _T, (SELECT A FROM EQP_T) E ';", name='FormCreate'),
        methods='procedure FormCreate; procedure A;'), ['SELECT * FROM LOT_T, (SELECT A FROM EQP_T) E'], {'LOT_T', 'EQP_T'}),
    # The field holds one text while the method runs, however often a function reads it.
    'field that two functions read': (delphi("  s := Trim(FSQL);\n  with Q do begin SQL.Text := s + ' UNION ' + Trim(FSQL); Open; end;", method("  FSQL := 'SELECT * FROM LOT_T';", name='B'),
        method("  FSQL := 'SELECT * FROM EQP_T';", name='C'), methods='procedure B; procedure C; procedure A;'), [f'{x} UNION {x}' for x in (EQP, LOT)], {'LOT_T', 'EQP_T'}),
    'part that is cut from a field that can be empty': (delphi("  Delete(FSQL, Length(FSQL), 1);\n  with Q do begin SQL.Text := 'SELECT * FROM LOT_T' + FSQL; Open; end;",
        method("  FSQL := ' UNION SELECT * FROM EQP_T;';", name='B'), methods='procedure B; procedure A;'), [LOT, LOT+' UNION '+EQP], {'LOT_T', 'EQP_T'}),
    'empty line that is looked up': (delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.SQL.Delete(Q.SQL.IndexOf(''));\n  with Q do Open;"), [LOT+' ⟨?⟩'], {'LOT_T'}),
    'method that adds to a field that is set first': (delphi("  with Q do begin SQL.Text := FSQL; Open; end;", method("  FSQL := FSQL + 'SELECT * FROM LOT_T';", name='B'),
        method("  FSQL := '/* X */ ';", name='FormCreate'), methods='procedure B; procedure FormCreate; procedure A;'), ['/* X */ '+LOT], {'LOT_T'}),
    'method that adds to a field that another one clears': (delphi("  with Q do begin SQL.Text := FSQL; Open; end;", method("  FSQL := FSQL + 'SELECT * FROM LOT_T';", name='B'),
        method("  FSQL := '/* X */ ';", name='FormCreate'), method("  FSQL := '';", name='C'), methods='procedure B; procedure C; procedure FormCreate; procedure A;'), ['/* X */ '+LOT, LOT], {'LOT_T'}),
    'first line of a text that nobody sets': (delphi("  Q.SQL[0] := 'SELECT * FROM LOT_T';\n  with Q do Open;"), [LOT+' ⟨?⟩'], {'LOT_T'}),
    'line of a text that nobody sets': (delphi("  Q.SQL[2] := 'AND A IN (SELECT A FROM TOOL_T)';\n  with Q do Open;"), ['⟨?⟩ AND A IN (SELECT A FROM TOOL_T)'], {'TOOL_T'}),
    'helper that runs a command of its own': (delphi('''  Q.SQL.Text := 'UPDATE LOT_T SET A = 1';
  Q.ExecSQL;
  AddColumn(Q);''', '''procedure TF.AddColumn(Query: TQuery);
begin
  with Query do begin SQL.Text := 'ALTER TABLE EQP_T ADD B NUMBER'; ExecSQL; end;
end;
''', methods='procedure AddColumn(Query: TQuery); procedure A;'), ['? ALTER TABLE EQP_T ADD B NUMBER', 'UPDATE LOT_T SET A = 1'], {'LOT_T'}),
    # The caller shows what is really run: its own text and what the helper adds.
    'helper that goes on with a statement': (delphi("  Run('SELECT * FROM LOT_T');\n  Run('SELECT * FROM TOOL_T');", method("  with Q do begin SQL.Text := x + ' JOIN EQP_T ON 1 = 1'; Open; end;", name='Run', args='(x: string)'),
        methods='procedure Run(x: string); procedure A;'), [LOT+' JOIN EQP_T ON 1 = 1', 'SELECT * FROM TOOL_T JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T', 'TOOL_T'}),
    'helper that starts with a hint': (delphi("  Run('');\n  Run('/* A */ ');\n  Run(Edit1.Text);", method("  with Q do begin SQL.Text := x + 'SELECT * FROM LOT_T'; Open; end;", name='Run', args='(x: string)'),
        methods='procedure Run(x: string); procedure A;'), ['/* A */ '+LOT, '? ⟨?⟩'+LOT, LOT], {'LOT_T'}),
    'helper that goes on only sometimes': (delphi("  Run('SELECT * FROM LOT_T');", method("  if i = 1 then x := x + ' WHERE A = 1';\n  with Q do begin SQL.Clear; SQL.Add(x); if i = 2 then SQL.Add('ORDER BY A'); Open; end;", name='Run', args='(x: string)'),
        methods='procedure Run(x: string); procedure A;'), [LOT, LOT+' ORDER BY A', LOT+' WHERE A = 1', LOT+' WHERE A = 1 ORDER BY A'], {'LOT_T'}),
    'two helpers that go on with a statement': (delphi("  Run('SELECT * FROM LOT_T');\n  Send('SELECT * FROM EQP_T');", method("  Send(x + ' WHERE A = 1');", name='Run', args='(x: string)'),
        method("  with Q do begin SQL.Text := x + ' ORDER BY A'; Open; end;", name='Send', args='(x: string)'), methods='procedure Run(x: string); procedure Send(x: string); procedure A;'),
        [EQP+' ORDER BY A', LOT+' WHERE A = 1 ORDER BY A'], {'LOT_T', 'EQP_T'}),
    'message that goes on with a text': (delphi("  Tell('SELECT * FROM LOT_T');", method("  ShowMessage(x + ' FROM the list. Select one');", name='Tell', args='(x: string)'), methods='procedure Tell(x: string); procedure A;'), [], set()),
    'helper that only sometimes runs a command': (delphi('''  AddColumn('UPDATE LOT_T SET B = 0', Q);
  AddColumn('ALTER TABLE LOT_T ADD B NUMBER', Q);
  AddColumn('ALTER TABLE EQP_T ADD B NUMBER', Q);''', '''procedure TF.AddColumn(const Text: string; Query: TQuery);
begin
  if Exists then
  begin
  end
  else
    with Query do begin SQL.Clear; SQL.Add(Text); ExecSQL; end;
end;
''', methods='procedure AddColumn(const Text: string; Query: TQuery); procedure A;'),
        ['? ALTER TABLE EQP_T ADD B NUMBER', '? ALTER TABLE LOT_T ADD B NUMBER', 'UPDATE LOT_T SET B = 0'], {'LOT_T'}),      # each call runs its own text once
    'field that replaces a part of itself': (delphi('''  FSQL := StringReplace(FSQL, '/*1*/', 'WHERE A = 1', []);
  with Q do begin SQL.Text := FSQL; Open; end;''', method('''  FSQL := StringReplace(FSQL, '/*1*/', 'WHERE B = 1', [rfReplaceAll]);
  with Q do begin SQL.Text := FSQL; Open; end;''', name='B'), method("  FSQL := 'SELECT * FROM LOT_T /*1*/';", name='FormCreate'), methods='procedure FormCreate; procedure B; procedure A;'),
        [LOT+' WHERE A = 1', LOT+' WHERE B = 1'], {'LOT_T'}),
    'field that is set when it is needed': (delphi('''  if FSQL = '' then FSQL := 'SELECT * FROM LOT_T /*1*/';
  with Q do begin SQL.Text := StringReplace(FSQL, '/*1*/', 'WHERE A = 1', []); Open; end;'''), [LOT+' WHERE A = 1'], {'LOT_T'}),
    # Nothing shows that the library runs what it gets, so only the path that is a statement counts.
    'other text for a call that nobody knows': (delphi("  if i = 1 then s := 'SELECT * FROM LOT_T' else s := 'Nothing to do';\n  FLib.Handle(s);"), [LOT], {'LOT_T'}),
    'unknown text of a method that others call': (delphi('  Prepare;', method("  Q.SQL.Text := Edit1.Text;", name='Prepare'), method('  Q.Open;', name='B'),
        methods='procedure Prepare; procedure B; procedure A;'), ['? ⟨?⟩'], set()),       # listed once, where it is set
    'nested routine that only shows a statement': ({'uLot.pas': unit('''procedure TF.Handle(x: string);
  procedure Tell(t: string);
  begin
    ShowMessage(t);
  end;
begin
  Tell('SELECT * FROM (' + x + ')');
end;
procedure TF.A;
begin
  Handle('SELECT * FROM EQP_T');
end;''', 'procedure Handle(x: string); procedure A;')}, [], set()),
    'statement that a nested routine cannot place': ({'uLot.pas': unit('''function TF.A: TBatch;
var s: string;
  procedure Add(x: string);
  begin
    s := s + x + ';';
  end;
begin
  Add('SELECT * FROM LOT_T');
  if Tag = 1 then Add(Edit1.Text);
  Result := TBatch.Create;
  Result.SQL := Edit2.Text + s;
end;''', 'function A: TBatch; Q: TQuery;')}, [LOT], {'LOT_T'}),
    'function that returns a name': (delphi("  t := TableOf(i);\n  with Q do begin SQL.Text := 'SELECT * FROM ' + t; Open; end;", '''function TF.TableOf(n: Integer): string;
begin
  case n of
    1: Result := 'LOT_T';
    2: Result := 'EQP_T';
  else
    Result := Edit1.Text;
  end;
end;
''', methods='function TableOf(n: Integer): string; procedure A;'), ['? SELECT * FROM ⟨?⟩', EQP, LOT], {'LOT_T', 'EQP_T'}),
    'functions below the method that uses them': ({'uLot.pas': unit(method('  with Q do begin SQL.Text := All; Open; end;')+''.join(
        f"function TF.{name}: string;\nbegin\n  Result := {value};\nend;\n" for name, value in (('All', "'SELECT * ' + Source"), ('Source', "'FROM ' + Table"), ('Table', "'LOT_T'"))),
        'procedure A; function All: string; function Source: string; function Table: string;')}, [LOT], {'LOT_T'}),
    'array that another method fills': ({'uLot.pas': unit(method('  with Q do begin SQL.Text := Texts[0] + s; Open; end;', var='s: string;')+
        method("  Texts[0] := 'SELECT * FROM LOT_T'; Texts[1] := 'SELECT * FROM EQP_T';", name='FormCreate'), 'procedure A; procedure FormCreate; Texts: array[0..1] of string;')},
        [LOT], {'LOT_T'}),
    'name from a function of another unit': ({'uB.pas': "unit uB;\ninterface\nfunction TableOf: string;\nimplementation\nfunction TableOf: string;\nbegin\n  Result := 'LOT_T';\nend;\nend.\n",
        'uLot.pas': unit(method("  with Q do begin SQL.Text := 'SELECT * FROM ' + TableOf; Open; end;"), uses='Classes, uB')}, [LOT], {'LOT_T'}),
    'text of a function that is used twice': (delphi("  s := Pick;\n  with Q do begin SQL.Text := s + ' UNION ' + s; Open; end;", method("  if Tag = 1 then Result := 'SELECT * FROM LOT_T' else Result := 'SELECT * FROM EQP_T';", name='Pick', head='function', args=': string'),
        methods='function Pick: string; procedure A;'), [f'{x} UNION {x}' for x in (EQP, LOT)], {'LOT_T', 'EQP_T'}),
    # The object keeps the statement and runs it later. Where it is made is the place that shows it.
    'statement for the constructor of an object': ({'uB.pas': """unit uB;
interface
uses DB;
type
  TSend = class
    FQuery: TQuery;
    constructor Create(x: string);
    procedure Run;
  end;
implementation
constructor TSend.Create(x: string);
begin
  FQuery := TQuery.Create(nil);
  FQuery.SQL.Text := x;
end;
procedure TSend.Run;
begin
  FQuery.ExecSQL;
end;
end.
""", 'uLot.pas': unit(method("  with TSend.Create('DELETE FROM LOT_T WHERE A = 1') do Run;"), uses='Classes, uB')}, ['DELETE FROM LOT_T WHERE A = 1'], {'LOT_T'}),
    # Two calls send two statements. Together they are none.
    'helper that sends every text at once': (delphi("  Run('DELETE FROM LOT_T');\n  Run('COMMIT');", method("  with Q do begin SQL.Text := x; ExecSQL; end;", name='Run', args='(x: string)'), methods='procedure Run(x: string); procedure A;'),
        ['? COMMIT', 'DELETE FROM LOT_T'], {'LOT_T'}),
    'word that two helpers pass on': (delphi("  Outer('COMMIT'); Name('COMMIT'); Outer('DELETE FROM LOT_T');", method('  Run(x);', name='Outer', args='(x: string)'), method("  with Q do begin SQL.Text := x; ExecSQL; end;", name='Run', args='(x: string)'),
        method('  Caption := x;', name='Name', args='(x: string)'), methods='procedure Outer(x: string); procedure Run(x: string); procedure Name(x: string); procedure A;'), ['? COMMIT', 'DELETE FROM LOT_T'], {'LOT_T'}),
    'method that runs its own SQL in the same component': (delphi("  Q.SQL.Text := 'SELECT * FROM EQP_T';\n  Q.Open;\n  B;", method("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.Open;", name='B'), methods='procedure B; procedure A;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'function of a unit that is not used': ({'uB.pas': "unit uB;\ninterface\nfunction TableOf: string;\nimplementation\nfunction TableOf: string;\nbegin\n  Result := 'EQP_T';\nend;\nend.\n",
        'uLot.pas': unit(method("  t := TableOf;\n  with Q do begin SQL.Text := 'SELECT * FROM ' + t; Open; end;"))}, ['? SELECT * FROM ⟨?⟩'], set()),
    'helper with a build setting': (delphi("  Run('LOT_T');", '''procedure TF.Run(x: string);
begin
  {$IFDEF X}x := 'FABA.' + x;{$ENDIF}
  with Q do begin SQL.Text := 'SELECT * FROM ' + x; Open; end;
end;
''', methods='procedure Run(x: string); procedure A;'), ['? SELECT * FROM FABA.⟨?⟩', '? SELECT * FROM ⟨?⟩', 'SELECT * FROM FABA.LOT_T', LOT], {'FABA.LOT_T', 'LOT_T'}),
    'nested routine called many times': ({'uLot.pas': unit('''procedure TF.A;
  procedure Add(x: string);
  begin
    Q.SQL.Add(x);
  end;
begin
  Q.SQL.Clear;
  Add('SELECT C0');
'''+''.join(f"  Add(', C{i}');\n" for i in range(1, 300))+'''  Add('FROM LOT_T');
  with Q do Open;
end;''')}, ['SELECT C0 '+' '.join(f', C{i}' for i in range(1, 300))+' FROM LOT_T'], {'LOT_T'}),
}

EXEC = '  EXECUTE IMMEDIATE s;'
SETS = '''  PROCEDURE {0} IS
  BEGIN
    {1}
  END;'''
JOIN = '''  PROCEDURE add_join({0}) IS
  BEGIN
    {1} := {1} || ' JOIN EQP_T ON 1 = 1';
  END;'''
PLSQL = {
    'two texts, one table': (package("  EXECUTE IMMEDIATE 'SELECT * FROM LOT_T WHERE A = 1';\n  EXECUTE IMMEDIATE 'SELECT * FROM LOT_T WHERE A = 2';"),
                             [LOT+' WHERE A = 1', LOT+' WHERE A = 2'], {'LOT_T'}),
    'two static statements': (package('  UPDATE LOT_T SET A = 1 WHERE B = 1;\n  UPDATE LOT_T SET A = 2 WHERE B = 2;'),
                              ['UPDATE LOT_T SET A = 1 WHERE B = 1', 'UPDATE LOT_T SET A = 2 WHERE B = 2'], {'LOT_T'}),
    'one branch is unknown': (package("  IF flag = 1 THEN s := 'SELECT * FROM LOT_T'; ELSE s := input_sql; END IF;\n"+EXEC), ['? ⟨?⟩', LOT], {'LOT_T'}),
    'no ELSE and no value before': (package("  IF flag = 1 THEN g_sql := 'SELECT * FROM LOT_T'; END IF;\n  EXECUTE IMMEDIATE g_sql;"), ['? ⟨?⟩', LOT], {'LOT_T'}),
    'unknown table name in one branch': (package("  t := 'LOT_T';\n  IF flag = 1 THEN t := input_sql; END IF;\n  EXECUTE IMMEDIATE 'SELECT * FROM ' || t;"),
                                         ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'optional filter': (package("  s := 'SELECT * FROM LOT_T';\n  IF flag = 1 THEN s := s || ' WHERE A = 1'; END IF;\n"+EXEC), [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'schema and table belong together': (package('''  IF flag = 1 THEN s := 'FABA.'; t := 'LOT_T';
  ELSE s := 'FABB.'; t := 'WIP_T'; END IF;
  EXECUTE IMMEDIATE 'SELECT * FROM ' || s || t;'''), ['SELECT * FROM FABA.LOT_T', 'SELECT * FROM FABB.WIP_T'], {'FABA.LOT_T', 'FABB.WIP_T'}),
    'arms that share some of their values': (package('''  CASE flag
    WHEN 1 THEN s := 'FABA.'; t := 'LOT'; g_sql := '_1';
    WHEN 2 THEN s := 'FABA.'; t := 'WIP'; g_sql := '_2';
    ELSE s := 'FABB.'; t := 'WIP'; g_sql := '_3';
  END CASE;
  EXECUTE IMMEDIATE 'SELECT * FROM ' || s || t || g_sql;'''), [f'SELECT * FROM {x}' for x in SHARED], SHARED),
    'every branch of a long CASE': (package(case_of(MANY, lambda i: f"    WHEN {i} THEN s := 'T{i:02}';", '  CASE flag', '  END CASE;')+"\n  EXECUTE IMMEDIATE 'SELECT * FROM ' || s;"),
                                    [f'SELECT * FROM T{i:02}' for i in range(MANY)], {f'T{i:02}' for i in range(MANY)}),
    'CASE after an optional filter': (package("  s := 'SELECT * FROM LOT_T';\n  IF flag = 1 THEN s := s || ' L'; END IF;\n"+case_of(40, lambda i: f"    WHEN {i} THEN s := s || ' JOIN T{i:02} ON 1 = 1';",
        '  CASE flag', '  END CASE;')+'\n'+EXEC), None, {'LOT_T', *(f'T{i:02}' for i in range(40))}),
    'value read from a table': (package("  s := 'SELECT * FROM LOT_T';\n  SELECT txt INTO s FROM CFG_T;\n"+EXEC), ['? ⟨?⟩', 'SELECT txt INTO s FROM CFG_T'], {'CFG_T'}),
    'default when a table has no value': (package('''  BEGIN
    SELECT name INTO t FROM CFG_T WHERE id = flag;
  EXCEPTION
    WHEN NO_DATA_FOUND THEN t := 'LOT_T';
    WHEN TOO_MANY_ROWS THEN t := 'EQP_T';
  END;
  EXECUTE IMMEDIATE 'SELECT * FROM ' || t;'''), ['? SELECT * FROM ⟨?⟩', EQP, LOT, 'SELECT name INTO t FROM CFG_T WHERE id = flag'], {'CFG_T', 'LOT_T', 'EQP_T'}),
    # An error leaves the block at a statement that can fail. Setting a text cannot.
    'text of a failed attempt': (package("  s := 'SELECT * FROM LOT_T';\n  BEGIN\n    s := 'SELECT * FROM EQP_T';\n    risky;\n  EXCEPTION\n    WHEN OTHERS THEN EXECUTE IMMEDIATE s;\n  END;"),
                                 [EQP], {'EQP_T'}),
    'every text that an attempt can fail with': (attempt("s := 'SELECT * FROM LOT_T'; risky; s := 'SELECT * FROM EQP_T'; risky; s := 'y';", 'EXECUTE IMMEDIATE s;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'text after an attempt': (attempt("s := 'SELECT * FROM LOT_T'; risky; s := 'SELECT * FROM EQP_T';", 'NULL;', EXEC), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'attempt that calls nothing': (attempt("s := 'SELECT * FROM LOT_T';", "s := 'SELECT * FROM EQP_T';", EXEC), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'schema and table of a failed attempt': (attempt("s := 'FABA.'; t := 'LOT_T'; risky; s := 'FABB.'; t := 'WIP_T'; risky;", "EXECUTE IMMEDIATE 'SELECT * FROM ' || s || t;"),
                                             ['SELECT * FROM FABA.LOT_T', 'SELECT * FROM FABB.WIP_T'], {'FABA.LOT_T', 'FABB.WIP_T'}),
    'RAISE in one branch of an attempt': (attempt("s := 'SELECT * FROM LOT_T'; IF flag = 1 THEN s := 'SELECT * FROM EQP_T'; RAISE NO_DATA_FOUND; END IF; s := 'y';", 'EXECUTE IMMEDIATE s;'), [EQP], {'EQP_T'}),
    'RETURN does not reach the handler': (attempt("s := 'SELECT * FROM LOT_T'; risky; IF flag = 1 THEN s := 'SELECT * FROM EQP_T'; RETURN; END IF;", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'condition that fails': (attempt("s := 'SELECT * FROM LOT_T'; IF is_open(1) THEN s := 'SELECT * FROM EQP_T'; END IF;", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'second condition that fails': (attempt("s := 'SELECT * FROM LOT_T'; IF flag = 1 THEN NULL; ELSIF is_open(1) THEN s := 'SELECT * FROM EQP_T'; END IF;", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'function that fails': (attempt("s := 'SELECT * FROM LOT_T'; t := OTHER_PKG.LOAD; s := 'SELECT * FROM EQP_T';", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'function that cannot fail': (attempt("s := 'SELECT * FROM LOT_T'; t := UPPER(input_sql) || flag; s := 'SELECT * FROM EQP_T'; risky;", 'EXECUTE IMMEDIATE s;'), [EQP], {'EQP_T'}),
    'loop that cannot fail': (attempt("s := 'SELECT * FROM LOT_T'; FOR i IN 1..3 LOOP t := i; END LOOP; s := 'SELECT * FROM EQP_T'; risky;", 'EXECUTE IMMEDIATE s;'), [EQP], {'EQP_T'}),
    'cursor that fails': (attempt("s := 'SELECT * FROM LOT_T'; FOR r IN c_tool LOOP t := r.a; END LOOP; s := 'SELECT * FROM EQP_T';", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'failure while a text is put together': (attempt("s := 'SELECT * FROM '; s := s || 'LOT_T WHERE A = ' || OTHER_PKG.LOAD; s := s || ' '; risky;", 'EXECUTE IMMEDIATE s;'), [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    'CASE without ELSE': (package("  s := 'SELECT * FROM LOT_T';\n  CASE flag WHEN 1 THEN s := 'SELECT * FROM EQP_T'; END CASE;\n"+EXEC), [EQP], {'EQP_T'}),
    'failure while a condition is added': (attempt("s := 'SELECT * FROM LOT_T'; s := s || ' WHERE A = ' || OTHER_PKG.LOAD; risky;", 'EXECUTE IMMEDIATE s;'), [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    'function that gets the text and fails': (attempt("s := 'SELECT * FROM LOT_T'; s := OTHER_PKG.MAKE(s); s := 'SELECT * FROM EQP_T';", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'failure behind a function of the text': (attempt("s := 'SELECT * FROM LOT_T'; s := TRIM(s) || ' WHERE A = ' || OTHER_PKG.LOAD; s := 'SELECT * FROM EQP_T';", 'EXECUTE IMMEDIATE s;'), [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    'only failure while a condition is added': (attempt("s := 'SELECT * FROM LOT_T'; s := s || ' WHERE A = ' || OTHER_PKG.LOAD;", 'EXECUTE IMMEDIATE s;'), [LOT+' WHERE A = ⟨?⟩'], {'LOT_T'}),
    'error of an inner loop': (attempt("WHILE flag = 1 LOOP WHILE flag = 2 LOOP risky; END LOOP; s := 'SELECT * FROM EQP_T'; END LOOP;", 'EXECUTE IMMEDIATE s;', before="s := 'SELECT * FROM LOT_T';"),
                               [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'error in a later round, with nothing before': (attempt("FOR i IN 1..3 LOOP risky; s := 'SELECT * FROM LOT_T'; END LOOP;", 'EXECUTE IMMEDIATE s;', before="s := '';"), [LOT], {'LOT_T'}),
    'the same in an inner loop': (attempt("FOR i IN 1..3 LOOP FOR j IN 1..2 LOOP risky; END LOOP; s := 'SELECT * FROM LOT_T'; END LOOP;", 'EXECUTE IMMEDIATE s;', before="s := '';"), [LOT], {'LOT_T'}),
    'block that ends before an error': (attempt("s := 'SELECT * FROM LOT_T'; risky; RETURN; s := 'SELECT * FROM EQP_T'; risky;", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'text that has grown when a later round fails': (attempt("FOR i IN 1..3 LOOP risky; s := s || ' UNION SELECT * FROM EQP_T'; END LOOP;", 'EXECUTE IMMEDIATE s;', before="s := 'SELECT * FROM LOT_T';"),
                                                     [LOT, LOT+' UNION '+EQP], {'LOT_T', 'EQP_T'}),
    'routine that fails after it has set a text': (package("  g_sql := 'SELECT * FROM EQP_T';\n  BEGIN\n    prepare;\n  EXCEPTION\n    WHEN OTHERS THEN EXECUTE IMMEDIATE g_sql;\n  END;",
                                                           SETS.format('prepare', "g_sql := 'SELECT * FROM LOT_T';")), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'CASE that finds nothing': (attempt("s := 'SELECT * FROM LOT_T'; CASE flag WHEN 1 THEN s := 'x'; END CASE; s := 'y';", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'value that a query does not find': (attempt("SELECT name INTO t FROM CFG_T;", "EXECUTE IMMEDIATE 'SELECT * FROM ' || t;", error='NO_DATA_FOUND', before="t := 'LOT_T';"),
                                         [LOT, 'SELECT name INTO t FROM CFG_T'], {'LOT_T', 'CFG_T'}),
    'failure in a later round': (attempt("WHILE flag = 1 LOOP risky; s := 'SELECT * FROM LOT_T'; END LOOP;", 'EXECUTE IMMEDIATE s;', before="s := 'SELECT * FROM EQP_T';"), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'condition that fails after a round': (attempt("WHILE is_open(1) LOOP s := 'SELECT * FROM LOT_T'; END LOOP;", 'EXECUTE IMMEDIATE s;', before="s := 'SELECT * FROM EQP_T';"), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'next row that fails': (attempt("FOR r IN c_tool LOOP s := 'SELECT * FROM LOT_T'; END LOOP;", 'EXECUTE IMMEDIATE s;', before="s := 'SELECT * FROM EQP_T';"), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'end of a loop that fails': (attempt("LOOP s := 'SELECT * FROM LOT_T'; EXIT WHEN is_open(1); s := 'SELECT * FROM EQP_T'; EXIT; END LOOP;", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'variable of the package cannot fail': (attempt("s := 'SELECT * FROM LOT_T'; t := g_sql; s := 'SELECT * FROM EQP_T'; risky;", 'EXECUTE IMMEDIATE s;'), [EQP], {'EQP_T'}),
    'one handler of several': (attempt('risky;', "t := 'LOT_T';\n    WHEN OTHERS THEN t := 'WIP_T';", "  EXECUTE IMMEDIATE 'SELECT * FROM ' || t;", 'NO_DATA_FOUND', "t := 'EQP_T';"),
                               [EQP, LOT, 'SELECT * FROM WIP_T'], {'LOT_T', 'EQP_T', 'WIP_T'}),
    'error that nobody handles there': (attempt("BEGIN s := 'SELECT * FROM LOT_T'; risky; s := 'x'; EXCEPTION WHEN NO_DATA_FOUND THEN s := 'y'; END; s := 'z';", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'error that somebody handles there': (attempt("BEGIN s := 'SELECT * FROM LOT_T'; risky; EXCEPTION WHEN OTHERS THEN s := 'SELECT * FROM EQP_T'; END; risky;", 'EXECUTE IMMEDIATE s;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'error that a handler passes on': (attempt("BEGIN risky; EXCEPTION WHEN OTHERS THEN s := 'SELECT * FROM LOT_T'; RAISE; END; s := 'x';", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'error in a block without a handler': (attempt("BEGIN s := 'SELECT * FROM LOT_T'; risky; s := 'x'; END; s := 'y';", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'error in a declaration': (attempt("s := 'SELECT * FROM LOT_T'; DECLARE s VARCHAR2(9) := 'x'; t VARCHAR2(9) := OTHER_PKG.LOAD; BEGIN NULL; END; s := 'y';", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    # A label names the loop that ends.
    'EXIT from an outer loop': (package(NESTED.format('EXIT outer_')+EXEC), ['? x', EQP, LOT], {'LOT_T', 'EQP_T'}),
    'CONTINUE of an outer loop': (package(NESTED.format('CONTINUE outer_')+EXEC), ['? x', EQP, LOT], {'LOT_T', 'EQP_T'}),
    'EXIT from the inner loop': (package(NESTED.format('EXIT inner_')+EXEC), ['? x', EQP], {'EQP_T'}),
    'GOTO': (package("  s := 'SELECT * FROM LOT_T';\n  IF flag = 1 THEN GOTO done; END IF;\n  s := 'SELECT * FROM EQP_T';\n  <<done>>\n"+EXEC), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'GOTO skips a text': (package("  s := 'SELECT * FROM LOT_T';\n  GOTO done;\n  s := 'SELECT * FROM EQP_T';\n  <<done>>\n"+EXEC), [LOT], {'LOT_T'}),
    # The variable of an inner block hides the one around it, and ends with the block.
    'inner block with a variable of the same name': (package("  s := 'SELECT * FROM LOT_T';\n  DECLARE\n    s VARCHAR2(99) := 'SELECT * FROM EQP_T';\n  BEGIN\n    EXECUTE IMMEDIATE s;\n    s := 'x';\n  END;\n"+EXEC),
                                                     [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'inner block that is left early': (package("  s := 'SELECT * FROM LOT_T';\n  LOOP\n    DECLARE\n      s VARCHAR2(99) := 'SELECT * FROM EQP_T';\n    BEGIN\n      EXIT WHEN flag = 1;\n    END;\n  END LOOP;\n"+EXEC), [LOT], {'LOT_T'}),
    'inner block that is left with GOTO': (package("  s := 'SELECT * FROM LOT_T';\n  DECLARE\n    s VARCHAR2(99) := 'SELECT * FROM EQP_T';\n  BEGIN\n    GOTO done;\n  END;\n  <<done>>\n"+EXEC), [LOT], {'LOT_T'}),
    'inner block that ends the routine': (package("  add_join(s);\n"+EXEC, SETS.format('add_join(p OUT VARCHAR2)',
        "p := 'SELECT * FROM LOT_T'; DECLARE p VARCHAR2(99) := 'SELECT * FROM EQP_T'; BEGIN IF risky = 1 THEN RETURN; END IF; END;")), [LOT], {'LOT_T'}),
    'inner block that fails': (attempt("s := 'SELECT * FROM LOT_T'; DECLARE s VARCHAR2(99) := 'SELECT * FROM EQP_T'; BEGIN risky; END;", 'EXECUTE IMMEDIATE s;'), [LOT], {'LOT_T'}),
    'inner block that sets the text around it': (package("  DECLARE\n    t VARCHAR2(99) := 'LOT_T';\n  BEGIN\n    s := 'SELECT * FROM ' || t;\n  END;\n"+EXEC), [LOT], {'LOT_T'}),
    'handler that ends the routine': (package("  BEGIN\n    s := 'SELECT * FROM LOT_T';\n  EXCEPTION\n    WHEN OTHERS THEN s := 'x'; RAISE;\n  END;\n"+EXEC), [LOT], {'LOT_T'}),
    # Without this, LOT_T and SELECT would be joined to the name of a table that does not exist.
    'RETURN ends a path': (package("  IF flag = 1 THEN\n    s := 'SELECT * FROM ERR_T';\n    RETURN;\n  END IF;\n  s := 'SELECT * FROM LOT_T' || s;\n"+EXEC), [LOT], {'LOT_T'}),
    'RAISE_APPLICATION_ERROR ends a path': (package('''  s := 'SELECT * FROM LOT_T';
  IF flag = 1 THEN s := 'wrong'; RAISE_APPLICATION_ERROR(-20001, 'Wrong flag'); END IF;
'''+EXEC), [LOT], {'LOT_T'}),
    'loop adds conditions': (package("  s := 'SELECT * FROM LOT_T WHERE 1 = 0';\n  FOR i IN 1..3 LOOP s := s || ' OR A = ' || i; END LOOP;\n"+EXEC),
                             [LOT+' WHERE 1 = 0', LOT+' WHERE 1 = 0 OR A = ⟨?⟩'], {'LOT_T'}),
    'next round of a loop': (package("  t := 'LOT_T';\n  FOR i IN 1..2 LOOP\n    EXECUTE IMMEDIATE 'SELECT * FROM ' || t;\n    t := 'EQP_T';\n  END LOOP;"), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'text that is replaced after its use': (package("  LOOP\n    EXECUTE IMMEDIATE 'SELECT * FROM LOT_T' || t;\n    t := ' WHERE A = 1';\n    EXIT WHEN flag = 1;\n  END LOOP;"),
                                            [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'unknown text after its use': (package("  FOR i IN 1..2 LOOP\n    EXECUTE IMMEDIATE 'SELECT * FROM LOT_T ' || t;\n    t := OTHER_PKG.FILTER;\n  END LOOP;"), [LOT, LOT+' ⟨?⟩'], {'LOT_T'}),
    'longer name after its use': (package("  t := 'LOT_T';\n  FOR i IN 1..2 LOOP\n    EXECUTE IMMEDIATE 'SELECT * FROM ' || t;\n    t := 'LOT_T_HIST';\n  END LOOP;"),
                                  [LOT, LOT+'_HIST'], {'LOT_T', 'LOT_T_HIST'}),
    'text that comes through another name': (package("  FOR i IN 1..3 LOOP\n    EXECUTE IMMEDIATE 'SELECT * FROM LOT_T' || t;\n    t := s;\n    s := ' WHERE A = 1';\n  END LOOP;"),
                                             [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'texts of two loops': (package("""  LOOP
    WHILE flag = 1 LOOP
      EXECUTE IMMEDIATE 'SELECT * FROM LOT_T' || s || t;
      s := ' WHERE A = 1';
    END LOOP;
    t := ' ORDER BY A';
    EXIT WHEN flag = 2;
  END LOOP;"""), [LOT, LOT+' ORDER BY A', LOT+' WHERE A = 1', LOT+' WHERE A = 1 ORDER BY A'], {'LOT_T'}),
    'added to, used and then replaced': (package("  FOR i IN 1..2 LOOP\n    s := s || ' WHERE A = 1';\n    EXECUTE IMMEDIATE s;\n    s := 'SELECT * FROM EQP_T';\n  END LOOP;"),
                                         ['? WHERE A = 1', EQP+' WHERE A = 1'], {'EQP_T'}),
    'CLOB that is added to, used and then replaced': (package("  FOR i IN 1..2 LOOP\n    DBMS_LOB.APPEND(s, ' WHERE A = 1');\n    EXECUTE IMMEDIATE s;\n    s := 'SELECT * FROM EQP_T';\n  END LOOP;"),
                                                      ['? WHERE A = 1', EQP+' WHERE A = 1'], {'EQP_T'}),
    'text that a loop adds to a CLOB': (package("  FOR i IN 1..3 LOOP\n    s := 'SELECT * FROM LOT_T';\n    DBMS_LOB.APPEND(s, t);\n    t := ' WHERE A = 1';\n  END LOOP;\n"+EXEC),
                                        [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'text that a routine replaces in a loop': (package("  FOR i IN 1..2 LOOP\n    s := s || ' WHERE A = 1';\n    EXECUTE IMMEDIATE s;\n    next_sql(s);\n  END LOOP;", SETS.format('next_sql(p OUT VARCHAR2)', "p := 'SELECT * FROM EQP_T';")),
                                                ['? WHERE A = 1', EQP+' WHERE A = 1'], {'EQP_T'}),
    'routine that adds to a text in a loop': (package("  FOR i IN 1..2 LOOP\n    add_join(s);\n    EXECUTE IMMEDIATE s;\n    s := 'SELECT * FROM LOT_T';\n  END LOOP;", JOIN.format('p IN OUT VARCHAR2', 'p')),
                                              ['? JOIN EQP_T ON 1 = 1', LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'routine that adds to a package variable in a loop': (package("  g_sql := '';\n  FOR i IN 1..2 LOOP\n    add_join;\n    EXECUTE IMMEDIATE g_sql;\n    g_sql := 'SELECT * FROM LOT_T';\n  END LOOP;",
                                                                  SETS.format('add_join', "g_sql := g_sql || ' JOIN EQP_T ON 1 = 1';")), ['? JOIN EQP_T ON 1 = 1', LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'OUT parameter in a loop': (package("  t := '';\n  FOR i IN 1..3 LOOP\n    EXECUTE IMMEDIATE 'SELECT * FROM LOT_T' || t;\n    next_filter(t);\n  END LOOP;",
                                        SETS.format('next_filter(p OUT VARCHAR2)', "p := ' WHERE A = 1';")), [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'separator that starts empty': (package("  FOR i IN 1..3 LOOP\n    s := s || t || i;\n    t := ',';\n  END LOOP;\n  EXECUTE IMMEDIATE 'SELECT * FROM LOT_T WHERE A IN (' || s || ')';"),
                                    [LOT+' WHERE A IN ()', LOT+' WHERE A IN (⟨?⟩)'], {'LOT_T'}),
    'unknown part of a later round': (package("  FOR i IN 1..3 LOOP\n    s := s || t;\n    t := OTHER_PKG.FILTER;\n  END LOOP;\n  EXECUTE IMMEDIATE 'SELECT * FROM LOT_T' || s;"),
                                      ['? SELECT * FROM LOT_T⟨?⟩', LOT], {'LOT_T'}),
    'EXIT WHEN keeps the text': (package("  LOOP\n    s := 'SELECT * FROM LOT_T';\n    EXIT WHEN flag = 1;\n    s := 'SELECT * FROM EQP_T';\n  END LOOP;\n"+EXEC), [LOT], {'LOT_T'}),
    'IN OUT parameter': (package("  s := 'SELECT * FROM LOT_T';\n  add_join(1, s);\n"+EXEC, JOIN.format('n NUMBER, p IN OUT NOCOPY VARCHAR2', 'p')), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'IN OUT parameter by name': (package("  s := 'SELECT * FROM LOT_T';\n  add_join(p => s, n => 1);\n"+EXEC, JOIN.format('n NUMBER, p IN OUT VARCHAR2', 'p')), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'OUT parameter starts empty': (package("  s := 'SELECT * FROM LOT_T';\n  add_join(s);\n"+EXEC, SETS.format('add_join(p OUT VARCHAR2)', "p := p || 'SELECT * FROM EQP_T';")), [EQP], {'EQP_T'}),
    'routine that replaces a text': (package("  s := 'SELECT * FROM LOT_T';\n  add_join(s, input_sql);\n"+EXEC, SETS.format('add_join(p IN OUT VARCHAR2, x VARCHAR2)', "p := x;")), ['? ⟨?⟩'], set()),
    'schema and table that a routine sets together': (package("  pick(s, t);\n  EXECUTE IMMEDIATE 'SELECT * FROM ' || s || t;", SETS.format('pick(a OUT VARCHAR2, b OUT VARCHAR2)',
        "IF g_sql = 'A' THEN a := 'FABA.'; b := 'LOT_T'; ELSE a := 'FABB.'; b := 'WIP_T'; END IF;")), ['SELECT * FROM FABA.LOT_T', 'SELECT * FROM FABB.WIP_T'], {'FABA.LOT_T', 'FABB.WIP_T'}),
    'text of a routine that is used twice': (package("  pick(s);\n  EXECUTE IMMEDIATE s || ' UNION ' || s;", SETS.format('pick(a OUT VARCHAR2)',
        "IF g_sql = 'A' THEN a := 'SELECT * FROM LOT_T'; ELSE a := 'SELECT * FROM EQP_T'; END IF;")), [f'{x} UNION {x}' for x in (EQP, LOT)], {'LOT_T', 'EQP_T'}),
    'routine that trims a text': (package("  s := ' _T ';\n  add_join(s);\n"+EXEC, SETS.format('add_join(p IN OUT VARCHAR2)', "p := 'SELECT * FROM LOT' || TRIM(p);")), [LOT], {'LOT_T'}),
    'routine that trims an empty text': (package("  s := ' ';\n  add_join(s);\n"+EXEC, SETS.format('add_join(p IN OUT VARCHAR2)', "p := 'SELECT * FROM LOT' || LTRIM(p || ' _T');")), ['? ⟨?⟩'], set()),
    'routine that sometimes changes a text': (package("  s := 'SELECT * FROM LOT_T';\n  add_join(s);\n"+EXEC, SETS.format('add_join(p IN OUT VARCHAR2)',
        "IF g_sql IS NULL THEN RETURN; END IF;\n    IF g_sql = 'A' THEN p := p || ' WHERE A = 1'; ELSE p := 'SELECT * FROM EQP_T'; END IF;")), [EQP, LOT, LOT+' WHERE A = 1'], {'LOT_T', 'EQP_T'}),
    'routine that calls another one': (package("  s := 'SELECT * FROM LOT_T';\n  add_all(s);\n"+EXEC, SETS.format('add_all(p IN OUT VARCHAR2)', "add_join(p); p := p || ' WHERE A = 1';")+'\n'+JOIN.format('q IN OUT VARCHAR2', 'q')),
        [LOT+' JOIN EQP_T ON 1 = 1 WHERE A = 1'], {'LOT_T', 'EQP_T'}),
    'library fills a variable': (package("  IF flag = 1 THEN s := 'SELECT * FROM LOT_T'; ELSE lib.get_sql(s); END IF;\n"+EXEC), ['? ⟨?⟩', LOT], {'LOT_T'}),
    'condition that fills a variable': (package("  IF NOT lib.get_sql(s) THEN s := 'SELECT * FROM LOT_T'; END IF;\n"+EXEC), ['? ⟨?⟩', LOT], {'LOT_T'}),
    'second condition that fills a variable': (package("  IF flag = 1 THEN s := 'SELECT * FROM LOT_T';\n  ELSIF lib.get_sql(s) THEN s := 'SELECT * FROM EQP_T';\n  ELSE NULL; END IF;\n"+EXEC),
                                               ['? ⟨?⟩', EQP, LOT], {'LOT_T', 'EQP_T'}),
    'condition that only reads a variable': (package("  IF NVL(s, 'x') = 'x' AND flag IN (1, 2) THEN s := ' WHERE A = 1'; END IF;\n  EXECUTE IMMEDIATE 'SELECT * FROM LOT_T' || s;"),
                                             [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'bind variable that comes back': (package("  s := 'SELECT * FROM EQP_T';\n  IF flag = 1 THEN\n    EXECUTE IMMEDIATE 'BEGIN lib.get_sql(:1); END;' USING OUT s;\n  END IF;\n"+EXEC),
                                      ['? BEGIN lib.get_sql(:1); END;', '? ⟨?⟩', EQP], {'EQP_T'}),
    'IN parameter changes nothing': (package("  s := 'SELECT * FROM LOT_T';\n  log_it(1, s);\n"+EXEC, '  PROCEDURE log_it(n NUMBER, p IN VARCHAR2) IS\n  BEGIN\n    NULL;\n  END;'), [LOT], {'LOT_T'}),
    'nested routine changes the text': (package("  s := 'SELECT * FROM LOT_T';\n  add_join;\n"+EXEC, inner=JOIN.format('', 's').replace('()', '')), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'variable of the package': (package("  g_sql := 'SELECT * FROM LOT_T';\n  add_join;\n  EXECUTE IMMEDIATE g_sql;", JOIN.format('', 'g_sql').replace('()', '')), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'CLOB built in parts': (package('''  DBMS_LOB.CREATETEMPORARY(s, TRUE);
  DBMS_LOB.APPEND(s, 'SELECT * FROM LOT_T');
  DBMS_LOB.WRITEAPPEND(s, 20, ' JOIN EQP_T ON 1 = 1');
'''+EXEC), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'nothing assigned': (package(EXEC), ['? ⟨?⟩'], set()),
    'CHR of a printed character': (package("  s := 'SELECT * FROM LOT' || CHR(95) || 'T';\n"+EXEC), [LOT], {'LOT_T'}),
    'CHR of a line break': (package("  s := 'SELECT * FROM LOT_T' || CHR(13) || CHR(10) || 'WHERE A = 1';\n"+EXEC), [LOT+' WHERE A = 1'], {'LOT_T'}),
    'CHR of a quote': (package("  s := 'SELECT * FROM LOT_T WHERE A = ' || CHR(39) || input_sql || CHR(39);\n"+EXEC), [LOT+" WHERE A = '⟨?⟩'"], {'LOT_T'}),
    'CHR of a variable': (package("  s := 'SELECT * FROM LOT' || CHR(flag) || 'T';\n"+EXEC), ['? SELECT * FROM LOT⟨?⟩T'], set()),
    'CHR above 127 depends on the character set': (package("  s := 'SELECT * FROM LOT' || CHR(200) || 'T';\n"+EXEC), ['? SELECT * FROM LOT⟨?⟩T'], set()),
    'TRIM joins the parts of a name': (package("  s := 'SELECT * FROM LOT' || TRIM(' _T ');\n"+EXEC), [LOT], {'LOT_T'}),
    'LTRIM in front of an unknown part': (package("  s := 'SELECT * FROM LOT' || LTRIM(' _T ' || input_sql);\n"+EXEC), [LOT+' ⟨?⟩'], {'LOT_T'}),
    'RTRIM with a list of characters': (package("  s := 'SELECT ' || RTRIM('A, B, ', ', ') || ' FROM LOT_T';\n"+EXEC), ['SELECT A, B FROM LOT_T'], {'LOT_T'}),
    'conditional compilation': (package("$IF $$fab = 1 $THEN\n  t := 'LOT_T';\n$ELSE\n  t := 'EQP_T';\n$END\n  EXECUTE IMMEDIATE 'SELECT * FROM ' || t;"), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'conditional compilation in an expression': (package("  t := $IF $$fab = 1 $THEN 'LOT_T' $ELSE 'EQP_T' $END;\n  EXECUTE IMMEDIATE 'SELECT * FROM ' || t;"),
                                                 [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'conditional compilation in a query': (package('  SELECT MAX(A) INTO t FROM $IF $$fab = 1 $THEN LOT_T $ELSE EQP_T $END WHERE B = 1;'),
                                           [f'SELECT MAX ( A ) INTO t FROM {t} WHERE B = 1' for t in ('EQP_T', 'LOT_T')], {'LOT_T', 'EQP_T'}),
    'conditional compilation beside a statement': (package('$IF $$fab = 1 $THEN\n  UPDATE EQP_T SET A = 1;\n$END\n  UPDATE LOT_T SET A = 1;\n  UPDATE LOT_T SET A = 1;'),
                                                   ['UPDATE EQP_T SET A = 1', 'UPDATE LOT_T SET A = 1', 'UPDATE LOT_T SET A = 1'], {'LOT_T', 'EQP_T'}),
    'conditional compilation for each site': (package("  t := "+''.join(f"$IF $$site{i} $THEN 'T{i}' $END " for i in range(3))+";\n  EXECUTE IMMEDIATE 'SELECT * FROM ' || t;"),
                                              [f'SELECT * FROM T{i}' for i in range(3)], {'T0', 'T1', 'T2'}),
    'conditional compilation in declarations': (package("  EXECUTE IMMEDIATE 'SELECT * FROM ' || v;", inner="$IF $$fab = 1 $THEN\n    v VARCHAR2(30) := 'LOT_T';\n$ELSE\n    v VARCHAR2(30) := 'EQP_T';\n$END"),
                                                [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'conditional compilation without a match': (package('''$IF $$fab = 1 $THEN
  t := 'LOT_T';
$ELSIF $$fab = 2 $THEN
  t := 'EQP_T';
$ELSE
  $ERROR 'unknown site' $END
$END
  EXECUTE IMMEDIATE 'SELECT * FROM ' || t;'''), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'function without a certain result': (package("  s := 'SELECT * FROM ' || REPLACE('LOT#T', '#', '_');\n"+EXEC), ['? SELECT * FROM ⟨?⟩'], set()),
}

CS = '''using Oracle.ManagedDataAccess.Client;
namespace N { public class C { private OracleConnection conn;
  public void A(int flag, string given) {
    string s, t;
    BODY
    var c = new OracleCommand(s, conn); c.ExecuteReader();
  } } }
'''
# The same three situations in every language: (C#, Delphi, PL/SQL) -> statements
LANGUAGES = {
    'one branch is unknown': ('if (flag == 1) s = "SELECT * FROM LOT_T"; else s = given;', "if i = 1 then s := 'SELECT * FROM LOT_T' else s := Edit1.Text;",
                              "IF flag = 1 THEN s := 'SELECT * FROM LOT_T'; ELSE s := input_sql; END IF;", ['? ⟨?⟩', LOT]),
    'optional filter': ('s = "SELECT * FROM LOT_T"; if (flag == 1) s += " WHERE A = 1";', "s := 'SELECT * FROM LOT_T'; if i = 1 then s := s + ' WHERE A = 1';",
                        "s := 'SELECT * FROM LOT_T'; IF flag = 1 THEN s := s || ' WHERE A = 1'; END IF;", [LOT, LOT+' WHERE A = 1']),
    'schema and table belong together': ('if (flag == 1) { s = "FABA."; t = "LOT_T"; } else { s = "FABB."; t = "WIP_T"; } s = "SELECT * FROM " + s + t;',
        "if i = 1 then begin s := 'FABA.'; t := 'LOT_T' end else begin s := 'FABB.'; t := 'WIP_T' end; s := 'SELECT * FROM ' + s + t;",
        "IF flag = 1 THEN s := 'FABA.'; t := 'LOT_T'; ELSE s := 'FABB.'; t := 'WIP_T'; END IF; s := 'SELECT * FROM ' || s || t;",
        ['SELECT * FROM FABA.LOT_T', 'SELECT * FROM FABB.WIP_T']),
}


def picker(body, *others, methods=''):
    """A form with a variable that a second unit can set as well."""
    main = unit(method(body)+'\n'.join(others), 'procedure A; '+methods+' Q2: TQuery;', 'Classes, uPick', name='uLot')
    return {'uLot.pas': main.replace('implementation', "var\n  F: TF;\n  GTable, GName: string;\nimplementation", 1), 'uPick.pas': '''unit uPick;
interface
uses Forms;
type
  TPick = class(TForm)
    FTable: string;
    procedure OkClick(Sender: TObject);
  end;
  TOther = class(TForm)
    FTable: string;
    Q: TQuery;
    procedure OkClick(Sender: TObject);
  end;
procedure SetTable;
procedure SetOther;
function Picked: Boolean;
var
  Pick: TPick;
implementation
uses uLot;
procedure TPick.OkClick(Sender: TObject);
begin
  GTable := 'EQP_T';
end;
procedure TOther.OkClick(Sender: TObject);
begin
  FTable := 'EQP_T';
  Q.SQL.Text := 'SELECT * FROM EQP_T';
end;
procedure SetTable;
begin
  GTable := 'EQP_T';
  F.Q.SQL.Text := 'SELECT * FROM EQP_T';
end;
procedure SetOther;
var GTable: string;
begin
  GTable := 'EQP_T';
  GName := 'x';
end;
function Picked: Boolean;
begin
  Result := Pick.ShowModal = 1;
end;
end.
'''}


OF_TABLE = "\n  with Q2 do begin SQL.Text := 'SELECT * FROM ' + GTable; Open; end;"
RESET = "\nprocedure TF.Reset;\nbegin\n  Q.SQL.Clear;\n  FTable := 'EQP_T';\nend;\nprocedure TF.Reset(N: Integer);\nbegin\n  Q.SQL.Clear;\n  FTable := 'EQP_T';\nend;\n"
OVERLOADED = 'FTable: string; procedure Reset; overload; procedure Reset(N: Integer); overload; '
WITH_S, JOINED = "    with Q do begin SQL.Text := 'SELECT * FROM LOT_T' + s; Open; end;\n", LOT+' JOIN EQP_T ON 1 = 1'
OTHER_SQL = 'B', "  FSQL := 'SELECT * FROM WIP_T';"
CALLS = {
    'form that is shown': (picker("  GTable := 'LOT_T';\n  Pick.ShowModal;"+OF_TABLE), ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'form that is shown in a condition': (picker("  GTable := 'LOT_T';\n  if Pick.ShowModal <> 1 then Exit;"+OF_TABLE), ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'form that is shown in WITH': (picker("  GTable := 'LOT_T';\n  with TPick.Create(Self) do begin ShowModal; Free; end;"+OF_TABLE), ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'routine that shows a form': (picker("  GTable := 'LOT_T';\n  if Picked then Beep;"+OF_TABLE), ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'routine of another unit': (picker("  GTable := 'LOT_T';\n  SetTable;"+OF_TABLE), ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'method that calls a routine of another unit': (picker("  GTable := 'LOT_T';\n  Prepare;"+OF_TABLE, method('  SetTable;', name='Prepare'), methods='procedure Prepare;'),
        ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'method that calls overloaded methods': (picker("  FTable := 'LOT_T';\n  Prepare;\n  with Q2 do begin SQL.Text := 'SELECT * FROM ' + FTable; Open; end;", RESET, method('  Reset(1, 2);', name='Prepare'), methods=OVERLOADED+'procedure Prepare; '),
        ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'component that another unit changes': (picker("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  SetTable;\n  with Q do Open;"), ['? ⟨?⟩', LOT], {'LOT_T'}),
    'inherited method': (picker("  GTable := 'LOT_T';\n  inherited SetTable;"+OF_TABLE), ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    'method of the parent class': ({'uLot.pas': unit(method("  FTable := 'LOT_T';\n  inherited;\n  with Q do begin SQL.Text := 'SELECT * FROM ' + FTable; Open; end;", name='Load'), 'procedure Load; override;', 'Classes, uBase'),
        'uBase.pas': """unit uBase;
interface
uses Forms;
type
  TBase = class(TForm)
    FTable: string;
    procedure Load; virtual;
  end;
implementation
procedure TBase.Load;
begin
  FTable := 'EQP_T';
end;
end.
"""}, ['? SELECT * FROM ⟨?⟩', LOT], {'LOT_T'}),
    # These set names of their own.
    'component of the same name on another form': (picker("  Other.Q.SQL.Text := 'SELECT * FROM LOT_T';\n  SetTable;\n  Other.Q.Open;", methods='Other: TOther;'), [LOT], {'LOT_T'}),
    'routine with a variable of its own': (picker("  GTable := 'LOT_T';\n  SetOther;"+OF_TABLE), [LOT], {'LOT_T'}),
    'routine that sets something else': (picker("  GTable := 'LOT_T';\n  SetOther;\n  GName := GTable;\n  with Q2 do begin SQL.Text := 'SELECT * FROM ' + GTable; Open; end;"), [LOT], {'LOT_T'}),
    'form with a field of the same name': (picker("  FTable := 'LOT_T';\n  Q.SQL.Text := 'SELECT * FROM ' + FTable;\n  Other.ShowModal;\n  with Q do Open;\n  with Q2 do begin SQL.Text := 'SELECT * FROM ' + FTable; Open; end;", methods='FTable: string; Other: TOther;'),
        [LOT, LOT], {'LOT_T'}),
    # Nobody can tell which one of them is called, but each one replaces the value.
    'overloaded methods set a field': (picker("  FTable := 'LOT_T';\n  Reset(1, 2);\n  with Q2 do begin SQL.Text := 'SELECT * FROM ' + FTable; Open; end;", RESET, methods=OVERLOADED), ['? SELECT * FROM ⟨?⟩'], set()),
    # A helper changes what it gets. A method that calls this helper changes it as well.
    'helper runs another statement, one level down': (several(sets('LOT_T')+'  P;\n  Q.Open;', ('Fetch', '  D.SQL.Text := x;\n  D.Open;', '(D: TQuery; x: string)'), ('P', "  Fetch(Q, 'SELECT * FROM EQP_T');")), [EQP, EQP], {'EQP_T'}),
    'helper sets another statement, one level down': (several(sets('LOT_T')+'  P;\n  Q.Open;', ('Put', sets('EQP_T', 'D'), '(D: TQuery)'), ('P', '  Put(Q);')), [EQP, EQP], {'EQP_T'}),
    'helper of a helper, two levels down': (several(sets('LOT_T')+'  P;\n  Q.Open;', ('Put', sets('EQP_T', 'D'), '(D: TQuery)'), ('Put2', '  Put(D);', '(D: TQuery)'), ('P2', '  Put2(Q);'), ('P', '  P2;')), [EQP, EQP], {'EQP_T'}),
    'helpers that call each other': (several(sets('LOT_T')+'  Put(Q, 1);\n  with Q do Open;', ('Put', '  if n > 0 then Put2(D, n) else\n'+sets('EQP_T', 'D'), '(D: TQuery; n: Integer)'), ('Put2', '  Put(D, n - 1);', '(D: TQuery; n: Integer)')),
        [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'overloaded helpers': (several(sets('LOT_T')+'  P;\n  with Q do Open;', ('Put', sets('EQP_T', 'D'), '(D: TQuery; n: Integer)'), ('P', '  Put(Q, 1);'), more="procedure TF.Put(D: TQuery; x: string);\nbegin\n"+sets('EQP_T', 'D')+"end;\n"),
        ['? ⟨?⟩', LOT], {'LOT_T'}),
    'method that sets one component beside another': (several(sets('LOT_T')+'  P;\n  Q.Open;', ('P', "  with Q do Close;\n  with Q2 do SQL.Text := 'SELECT * FROM EQP_T';")), [LOT], {'LOT_T'}),
    'VAR parameter, one level down': (several("  FSQL := 'SELECT * FROM LOT_T';\n  P;\n  Q.SQL.Text := FSQL;\n  Q.Open;", ('AddTo', "  x := x + ' JOIN EQP_T ON 1 = 1';", '(var x: string)'), ('P', '  AddTo(FSQL);')), [LOT+' JOIN EQP_T ON 1 = 1'], {'LOT_T', 'EQP_T'}),
    'list, one level down': (delphi("  FList.Text := 'SELECT * FROM LOT_T';\n  P;\n  Q.SQL.Text := FList.Text;\n  Q.Open;", method("  L.Add('JOIN EQP_T ON 1 = 1');", name='AddTo', args='(L: TStrings)'), method('  AddTo(FList);', name='P'),
        methods='FList: TStringList; procedure AddTo(L: TStrings); procedure P; procedure A;'), ['? ⟨?⟩', LOT], {'LOT_T'}),
    'helper that gets another component of the same name': (several(sets('LOT_T')+'  P;\n  Q.Open;', ('Put', sets('EQP_T', 'D')+'  D.Open;', '(D: TQuery)'), more='procedure TF.P;\nvar Q: TQuery;\nbegin\n  Put(Q);\nend;\n'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    # A loop, and a method that changes what it uses.
    'VAR parameter in a loop': (several("  repeat\n"+WITH_S+"    Next(s);\n  until i = 1;", ('Next', "  x := ' JOIN EQP_T ON 1 = 1';", '(var x: string)')), [LOT, JOINED], {'LOT_T', 'EQP_T'}),
    'VAR parameter that grows in a loop': (several("  repeat\n    AddJoin(s);\n    with Q do begin SQL.Text := s; Open; end;\n    s := 'SELECT * FROM LOT_T';\n  until i = 1;", ('AddJoin', "  x := x + ' JOIN EQP_T ON 1 = 1';", '(var x: string)')),
        ['? JOIN EQP_T ON 1 = 1', JOINED], {'LOT_T', 'EQP_T'}),
    'VAR parameter that is replaced in a loop': (several("  repeat\n    s := s + ' WHERE A = 1';\n    with Q do begin SQL.Text := s; Open; end;\n    Next(s);\n  until i = 1;", ('Next', "  x := 'SELECT * FROM EQP_T';", '(var x: string)')),
        ['? WHERE A = 1', EQP+' WHERE A = 1'], {'EQP_T'}),
    'field that a method replaces in a loop': (several("  FSQL := '';\n  repeat\n    FSQL := FSQL + ' WHERE A = 1';\n    with Q do begin SQL.Text := FSQL; Open; end;\n    Next;\n  until i = 1;", ('Next', "  FSQL := 'SELECT * FROM EQP_T';")),
        ['? WHERE A = 1', EQP+' WHERE A = 1'], {'EQP_T'}),
    'form that is shown in a loop': (picker("  GTable := '';\n  repeat\n    GTable := GTable + 'A';\n    with Q do begin SQL.Text := 'SELECT * FROM LOT_' + GTable; Open; end;\n    Pick.ShowModal;\n  until Tag = 1;"),
        ['? SELECT * FROM LOT_⟨?⟩A', 'SELECT * FROM LOT_A', 'SELECT * FROM LOT_AA'], {'LOT_A', 'LOT_AA'}),
    'nested routine in a loop': (delphi("  repeat\n    Send;\n    s := ' JOIN EQP_T ON 1 = 1';\n  until i = 1;", var='s: string; i: Integer;\n  procedure Send;\n  begin\n'+WITH_S+'  end;\n'), [LOT, JOINED], {'LOT_T', 'EQP_T'}),
    'nested function in a condition in a loop': (delphi("  repeat\n    if Sent then Beep;\n    s := ' JOIN EQP_T ON 1 = 1';\n  until i = 1;", var='s: string; i: Integer;\n  function Sent: Boolean;\n  begin\n'+WITH_S+'    Result := True;\n  end;\n'),
        [LOT, JOINED], {'LOT_T', 'EQP_T'}),
    'method that sets a field in a loop': (several("  FSQL := '';\n  repeat\n    s := FSQL;\n"+WITH_S+"    Fill;\n  until i = 1;", ('Fill', "  FSQL := ' JOIN EQP_T ON 1 = 1';"), OTHER_SQL), [LOT, JOINED], {'LOT_T', 'EQP_T'}),
    'function of a field in a loop': (delphi("  FSQL := '';\n  repeat\n    s := Build;\n"+WITH_S+"    FSQL := ' JOIN EQP_T ON 1 = 1';\n  until i = 1;", method('  Result := FSQL;', name='Build', head='function', args=': string'),
        method(OTHER_SQL[1], name='B'), methods='function Build: string; procedure B; procedure A;'), [LOT, JOINED], {'LOT_T', 'EQP_T'}),
    # A field gets another text. The earlier one, which another method has set, is still in use.
    'field that is kept aside': (delphi("  t := FSQL;\n  FSQL := 'SELECT * FROM LOT_T';\n  with Q do begin SQL.Text := Same(t); Open; end;", method('  Result := x;', name='Same', head='function', args='(x: string): string'),
        method("  FSQL := 'SELECT * FROM EQP_T';", name='B'), methods='function Same(x: string): string; procedure B; procedure A;'), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'field that is kept aside, VAR parameter': (several("  t := FSQL;\n  FSQL := 'SELECT * FROM LOT_T';\n  Move(t, s);\n  with Q do begin SQL.Text := s; Open; end;", ('Move', '  y := x;', '(var x, y: string)'),
        ('B', "  FSQL := 'SELECT * FROM EQP_T';")), [EQP, LOT], {'LOT_T', 'EQP_T'}),
    'field that holds an earlier value of another field': (delphi("  FSQL := 'INSERT INTO WIP_T ' + FSel;\n  FSel := 'SELECT * FROM EQP_T';\n  with Q do begin SQL.Text := Both; Open; end;",
        method("  Result := FSQL + ' UNION ' + FSel;", name='Both', head='function', args=': string'), method("  FSel := 'SELECT * FROM LOT_T';", name='B'), methods='function Both: string; procedure B; procedure A; FSel: string;'),
        ['INSERT INTO WIP_T '+EQP+' UNION '+EQP, 'INSERT INTO WIP_T '+LOT+' UNION '+EQP, 'INSERT INTO WIP_T UNION '+EQP], {'WIP_T', 'LOT_T', 'EQP_T'}),
    'two VAR parameters, one is a field': (several("  FSQL := 'SELECT * FROM LOT_T';\n  Take(FSQL, s);\n  with Q do begin SQL.Text := s; Open; end;", ('Take', "  y := x + ' WHERE A = 1';\n  x := '';", '(var x, y: string)')),
        [LOT+' WHERE A = 1'], {'LOT_T'}),
    'field that a helper uses and clears': (several("  FSQL := 'SELECT * FROM LOT_T';\n  Take(FSQL, s);\n  with Q do begin SQL.Text := s; Open; end;", ('Take', "  y := FSQL + ' WHERE A = 1';\n  x := '';", '(var x, y: string)')),
        [LOT, LOT+' WHERE A = 1'], {'LOT_T'}),
    'field that starts empty and grows': (several("  with Q do begin SQL.Text := 'SELECT * FROM LOT_T ' + FSQL; Open; end;", ('Grow', "  FSQL := FSQL + ' WHERE A = 1';"), ('B', "  FSQL := 'UNION SELECT * FROM EQP_T';")),
        [LOT, LOT+' UNION '+EQP, LOT+' UNION '+EQP+' WHERE A = 1', LOT+' WHERE A = 1'], {'LOT_T', 'EQP_T'}),
    'overloaded methods clear a component': (picker("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.Open;\n  Reset(1, 2);\n  Q.SQL.Add('UPDATE EQP_T');\n  Q.SQL.Add('SET A = 1');\n  Q.ExecSQL;", RESET, methods=OVERLOADED),
        [LOT, 'UPDATE EQP_T SET A = 1'], {'LOT_T', 'EQP_T'}),
}


def helper(change, given, *more):
    """A helper that runs what CHANGE makes of the text that it gets."""
    calls = '\n'.join(f"  Run({x});" for x in (given, *more))
    return delphi(calls, method(f"  with Q do begin SQL.Text := {change}; Open; end;", name='Run', args='(x: string)'), methods='procedure Run(x: string); procedure A;')


def rebuilt(change, given):
    """The same with a function that returns the text, and with a VAR parameter."""
    run = "\n  with Q do begin SQL.Text := s; Open; end;"
    return [delphi(f"  s := Fix({given});"+run, method(f"  Result := {change};", name='Fix', head='function', args='(x: string): string'), methods='function Fix(x: string): string; procedure A;'),
            delphi(f"  s := {given};\n  Fix(s);"+run, method(f"  x := {change};", name='Fix', args='(var x: string)'), methods='procedure Fix(var x: string); procedure A;')]


# A helper changes a text that only its callers know. The change is made when the text is there.
CHANGES = {
    'every match': ("StringReplace(x, '#T', 'LOT_T', [rfReplaceAll])", "'SELECT * FROM #T, #T'", [LOT+', LOT_T'], {'LOT_T'}),
    'first match': ("StringReplace(x, 'TABLE_', 'LOT_T', [])", "'SELECT * FROM TABLE_ WHERE TABLE_.A = 1'", [LOT+' WHERE TABLE_.A = 1'], {'LOT_T'}),
    'two changes': ("StringReplace(StringReplace(x, '#S', 'FABA', []), '#T', 'LOT_T', [])", "'SELECT * FROM #S.#T'", ['SELECT * FROM FABA.LOT_T'], {'FABA.LOT_T'}),
    'any case': ("StringReplace(x, 'from table_', 'FROM LOT_T', [rfReplaceAll, rfIgnoreCase])", "'SELECT * FROM TABLE_'", [LOT], {'LOT_T'}),
    'values of a template': ("Format(x, ['LOT_T', 7])", "'SELECT * FROM %s WHERE A = %d'", [LOT+' WHERE A = 7'], {'LOT_T'}),
    'upper case': ('UpperCase(Trim(x))', "' select * from lot_t '", [LOT], {'LOT_T'}),
    'nothing to change': ("StringReplace(x, '#T', 'LOT_T', [])", "'SELECT * FROM EQP_T'", [EQP], {'EQP_T'}),
    # Nobody knows the result, so the names in the text mean nothing.
    'unknown match': ("StringReplace(x, Edit1.Text, 'LOT_T', [])", "'SELECT * FROM TABLE_'", ['? ⟨?⟩'], set()),
    'unknown text instead': ("StringReplace(x, 'TABLE_', Edit1.Text, [])", "'SELECT * FROM TABLE_'", ['? SELECT * FROM ⟨?⟩'], set()),
    'unknown text around': ("StringReplace(Edit1.Text + x, 'A', 'B', [])", "'SELECT * FROM TABLE_'", ['? ⟨?⟩'], set()),
    'part of the text': ('Copy(x, 1, Length(x) - 1)', "'SELECT * FROM LOT_TX'", ['? ⟨?⟩'], set()),
    'part of the text at the end': ('RightStr(x, 21)', "'X SELECT * FROM LOT_TX'", ['? ⟨?⟩'], set()),
    'member of a string': ("x.Replace('TABLE_', 'LOT_T')", "'SELECT * FROM TABLE_'", ['? ⟨?⟩'], set()),
    'member of a string without arguments': ('x.Trim', "'SELECT * FROM TABLE_'", ['? ⟨?⟩'], set()),
}
# The change stands in front of the call, or in one branch only. A helper can also pass the text on, or put it into another statement.
AFTER = {
    'Delete': ("  Delete(x, Length(x), 1);", 'x', "'SELECT * FROM LOT_TX'", ['? ⟨?⟩'], set()),
    'SetLength': ("  SetLength(x, Length(x) - 1);", 'x', "'SELECT * FROM LOT_TX'", ['? ⟨?⟩'], set()),
    'Insert': ("  Insert('X', x, 5);", 'x', "'SELECT * FROM LOT_T'", ['? ⟨?⟩'], set()),
    'change in one branch': ("  if Mode = 1 then x := StringReplace(x, 'TABLE_', 'LOT_T', []);", 'x', "'SELECT * FROM TABLE_'", [LOT, 'SELECT * FROM TABLE_'], {'LOT_T', 'TABLE_'}),
    'unknown change in one branch': ("  if Mode = 1 then Delete(x, 1, Mode);", 'x', "'SELECT * FROM LOT_T'", ['? ⟨?⟩', LOT], {'LOT_T'}),
    'statement inside another one': ('', "'SELECT * FROM (' + StringReplace(x, 'TABLE_', 'LOT_T', []) + ') T'", "'SELECT * FROM TABLE_'", ['? SELECT * FROM (⟨?⟩) T', 'SELECT * FROM (SELECT * FROM LOT_T) T'], {'LOT_T'}),
    'changed statement beside another one': ('', "'SELECT * FROM EQP_T UNION ' + StringReplace(x, 'TABLE_', 'LOT_T', [])", "'SELECT * FROM TABLE_'", ['SELECT * FROM EQP_T UNION SELECT * FROM LOT_T', 'SELECT * FROM EQP_T UNION ⟨?⟩'], {'LOT_T', 'EQP_T'}),
    'unknown statement inside another one': ('', "'SELECT * FROM EQP_T UNION ' + Copy(x, 2, 100)", "'SELECT * FROM TABLE_'", ['SELECT * FROM EQP_T UNION ⟨?⟩'], {'EQP_T'}),
    'the same statement inside another one': ('', "'SELECT * FROM (' + Trim(x) + ') T'", "'SELECT * FROM LOT_T '", ['? SELECT * FROM (⟨?⟩) T', LOT], {'LOT_T'}),
    'rest of a statement without a table': ('', "x + ' WHERE A = 1'", "'SELECT * FROM ' + Edit1.Text", ['? SELECT * FROM ⟨?⟩ WHERE A = 1'], set()),
}


class Paths(unittest.TestCase):
    maxDiff = None

    def compare(self, files, statements, names, **setting):
        r = build(files, **setting)
        if statements is not None:
            self.assertEqual(listed(r), sorted(statements))
        self.assertEqual(tables(r), names)

    def test_every_case_has_a_name_of_its_own(self):
        """A name that stands twice would hide a case."""
        with open(__file__, encoding='utf-8') as source:
            tables = [[k.value for k in x.keys if isinstance(k, ast.Constant)] for x in ast.walk(ast.parse(source.read())) if isinstance(x, ast.Dict)]
        self.assertEqual([name for names in tables for name in names if names.count(name) > 1], [])

    def test_delphi(self):
        for style in (DIRECT, WITH):
            for name, (body, statements, names) in DELPHI.items():
                with self.subTest(name, form=style):
                    body_ = re.sub(r'<(?!>)([^<>]+)>', lambda m: style.format(m[1]), body)
                    self.compare(delphi('  '+body_), statements, names)

    def test_components_and_helpers(self):
        for name, (files, statements, names) in FORMS.items():
            with self.subTest(name):
                self.compare(files, statements, names)

    def test_changes_of_a_text_that_callers_supply(self):
        for name, (change, given, statements, names) in CHANGES.items():
            with self.subTest(name):
                self.compare(helper(change, given), statements, names)
                for files in rebuilt(change, given):
                    self.compare(files, statements, names)
        body = "  with Q do begin SQL.Text := 'SELECT * FROM LOT' + {}; Open; end;"
        for change, given, statements, names in [
                ('Trim(x)', "' _T '", [LOT], {'LOT_T'}), ("TrimLeft(x) + 'A'", "' _T '", ['SELECT * FROM LOT_T A'], {'LOT_T'}),
                ("StringReplace(x, '#', '_', [])", "'#T'", [LOT], {'LOT_T'}), ("StringReplace(x, '#', Edit1.Text, [])", "'#T'", [], set())]:
            with self.subTest(change):
                files = delphi(f'  Run({given});', method(body.format(change), name='Run', args='(x: string)'), methods='procedure Run(x: string); procedure A;')
                r = build(files)
                self.assertEqual(listed(r, '.A'), statements)
                self.assertEqual(tables(r), names)
        for name, (first, text, given, statements, names) in AFTER.items():
            run = method(f"{first}\n  Q.SQL.Text := {text};\n  Q.Open;", name='Run', args='(x: string; Mode: Integer)')
            passes = method("  Run(y, 2);", name='Pass', args='(y: string)')
            for call, helpers in ((f'  Run({given}, 1);', run), (f'  Pass({given});', run+passes)):
                with self.subTest(name, call=call):
                    r = build(delphi(call, helpers, methods='procedure Run(x: string; Mode: Integer); procedure Pass(y: string); procedure A;'))
                    self.assertEqual((sorted(set(listed(r))), tables(r)), (statements, names))
                    if name.startswith('changed statement'):        # the row says what the helper does
                        self.assertIn('改寫文字後執行', str([n['reasons'] for n in nodes(r) if n['name'].endswith('.A')]))
        # Two parameters. What is certain about one of them can depend on the other one. The helper shows the unknown name itself.
        for text, x, y, statements in [
                ("'SELECT * FROM LOT' + Trim(x + y)", "''", "' _T'", []), ("'SELECT * FROM ' + TrimRight(x + y) + '_T'", "'LOT '", "''", []), ("TrimRight('SELECT * FROM LOT ' + x) + '_T'", "''", "''", []),
                ("TrimRight('SELECT * FROM LOT ' + x + y) + '_T'", "''", "''", []), ("StringReplace(TrimRight('SELECT * FROM LOT ' + x), 'B', 'C', []) + '_T'", "''", "''", []), ("'SELECT * FROM LOT' + Trim(x + y)", "' _'", "'T '", [LOT]),
                # The values of the template move when the parameter has some of its own.
                ("Format(x + ' JOIN %s ON 1 = 1', [y, 'EQP_T'])", "'SELECT * FROM %s'", "'LOT_T'", ['? ⟨?⟩']),
                ("Format(x + ' JOIN %s ON 1 = 1', [y])", "'SELECT * FROM LOT_T'", "'EQP_T'", [LOT+' JOIN EQP_T ON 1 = 1'])]:
            with self.subTest(text, x=x, y=y):
                r = build(delphi(f'  Run({x}, {y});', method(f"  with Q do begin SQL.Text := {text}; Open; end;", name='Run', args='(x, y: string)'), methods='procedure Run(x, y: string); procedure A;'))
                self.assertEqual(listed(r, '.A'), statements)
        # Y of the method that calls is not Y of the helper.
        r = build(delphi("  B('LOT_T');", method("  with Q do begin SQL.Text := StringReplace(x, '#T', y, []); Open; end;", name='Run', args='(x, y: string)'), method("  Run('SELECT * FROM #T', 'EQP_T');", name='B', args='(y: string)'),
            methods='procedure Run(x, y: string); procedure B(y: string); procedure A;'))
        self.assertEqual((listed(r), tables(r)), (['? SELECT * FROM ⟨?⟩'], set()))
        # The text is sent after a change, and comes back without one.
        r = build(delphi("  s := Run('SELECT * FROM TABLE_');", method("  with Q do begin SQL.Text := StringReplace(x, 'TABLE_', 'LOT_T', []); Open; end;\n  Result := x;", name='Run', head='function', args='(x: string): string'),
            methods='function Run(x: string): string; procedure A;'))
        self.assertEqual((listed(r), tables(r)), ([LOT], {'LOT_T'}))
        for body, receiver in (("s := Same('SELECT * FROM LOT_T'); FLib.Handle(s);", 'FLib.Handle · TF.A'), ("with Q do s := Same('SELECT * FROM LOT_T');", 'Same · TF.A')):      # nobody knows what happens to S
            r = build(delphi('  '+body, method("  Result := x;", name='Same', head='function', args='(x: string): string'), methods='function Same(x: string): string; procedure A;'))
            self.assertEqual([(n['name'], n['sql'], n['status']) for n in nodes(r)], [(receiver, LOT, 'candidate')])
        # Nothing shows that the library gets a statement, so an unknown text is none.
        r = build(delphi("  Tell(Edit1.Text);", method("  FLib.Note(UpperCase(x));", name='Tell', args='(x: string)'), methods='procedure Tell(x: string); procedure A;'))
        self.assertEqual(listed(r), [])
        # The match can begin in one part and end in the next one.
        for flags in ('', 'rfReplaceAll', 'rfReplaceAll, rfIgnoreCase'):
            r = build(helper(f"StringReplace('SELECT * FROM LOT' + x + '_X', 'LOT_T', 'EQP_T', [{flags}])", "'_T'"))
            self.assertEqual((set(listed(r)), tables(r)), ({'? SELECT * FROM ⟨?⟩_X'}, set()))
        # An unknown component text is not what another method has set there, once it has been changed.
        r = build(delphi("  Q.SQL.Add('WHERE A = 1');\n  Q.SQL.Text := StringReplace(Q.SQL.Text, 'TABLE_', 'LOT_T', []);\n  Q.Open;", method("  Q.SQL.Text := 'SELECT * FROM TABLE_';", name='B'), methods='procedure B; procedure A;'))
        self.assertEqual(listed(r, '.A'), ['? ⟨?⟩ WHERE A = 1'])
        r = build(delphi("  Tell('SELECT * FROM TABLE_');", method("  ShowMessage(StringReplace(x, 'TABLE_', 'LOT_T', []));", name='Tell', args='(x: string)'), methods='procedure Tell(x: string); procedure A;'))
        self.assertEqual(listed(r), [])

    def test_values_that_other_code_can_change(self):
        for name, (files, statements, names) in CALLS.items():
            with self.subTest(name):
                self.compare(files, statements, names)
        for text in ("L.Text := 'SELECT * FROM LOT_T'; s := L.Text", "Q.SQL.Text := 'SELECT * FROM LOT_T'; s := Q.SQL.Text"):
            with self.subTest(text):
                self.assertEqual(listed(build(delphi('  '+text+"; FDb.Query(s + 'WHERE A = 1');"), RULES)), [LOT+' WHERE A = 1'])
        # The tracer proves nothing about such a value either.
        for call, statements in (('SetTable;', ['? SELECT * FROM ⟨?⟩', LOT]), ('Pick.ShowModal;', ['? SELECT * FROM ⟨?⟩', LOT]), ('SetOther;', [LOT])):
            with self.subTest(call):
                r = build(picker(f"  GTable := 'LOT_T';\n  {call}\n  FDb.Query('SELECT * FROM ' + GTable);"), RULES)
                self.assertEqual(listed(r), statements)
                self.assertEqual([any('依字串內容還原' in x for x in n['reasons']) for n in nodes(r) if n['sql'] == LOT], [call != 'SetOther;'])

    def test_other_parsers(self):
        """They report nested routines on their own. The method around them still shows what they change."""
        for parser in ('ast', 'tree'):
            for name in (x for x in FORMS if x.startswith('nested') or x in ('unknown inside TRY', 'optional filter')):
                files, statements, names = FORMS[name]
                with self.subTest(name, parser=parser):
                    self.compare(files, statements, names, parser=parser, parser_version=parser_port.BUILD[parser])
            # The card of the nested routine still shows what stands in it.
            r = build(FORMS['nested routine runs what it gets'][0], parser=parser, parser_version=parser_port.BUILD[parser])
            self.assertEqual({n['name'].rpartition('.')[2] for n in nodes(r)}, {'Run'})

    def test_plsql(self):
        for name, (files, statements, names) in PLSQL.items():
            with self.subTest(name):
                self.compare(files, statements, names)

    @unittest.skipUnless(os.environ.get('CODECARDS_ROSLYN') or polyglot.ready(), 'needs the C# parser')
    def test_three_languages_agree(self):
        for name, (cs, pascal, pls, statements) in LANGUAGES.items():
            with self.subTest(name):
                self.assertEqual(listed(build({'C.cs': CS.replace('BODY', cs)}, languages=['cs'])), statements, 'C#')
                self.assertEqual(listed(build(delphi('  '+pascal+' '+WITH.format('s')))), statements, 'Delphi')
                self.assertEqual(listed(build(package('  '+pls+'\n'+EXEC))), statements, 'PL/SQL')


ADDED = "  Q.SQL.Add('WHERE A = 1');\n"
OPEN, OPENS_IT, REFILL = '  Q.Close;\n  Q.Open;', '  D.Open;', "  if x <> '' then D.SQL.Text := x;\n  D.Open;"
LIBRARY = """unit uBase;
interface
{0}
implementation
{0}
begin
{1}
end;
end.
"""


def library(files, head, body):
    files = {name: text.replace('uses Classes', 'uses Classes, uBase', 1) for name, text in files.items()}
    return dict(files, **{'uBase.pas': LIBRARY.format(head, body)})


# One component gets several statements. Each one belongs to the methods that set it and run it: text -> methods, and how many are never run.
OPENED = {
    'two statements, opened by a called method': (several(sets('EQP_T')+'  Reload;\n'+sets('LOT_T')+'  Reload;', ('Reload', OPEN)), {EQP: 'A Reload', LOT: 'A Reload'}, 0),
    'two statements, opened by a helper with a parameter': (several(sets('EQP_T')+'  Reload(Q);\n'+sets('LOT_T')+'  Reload(Q);', ('Reload', OPENS_IT, '(D: TQuery)')), {EQP: 'A', LOT: 'A'}, 0),
    'two statements, opened by a library': (several(sets('EQP_T')+'  FLib.Reload(Q);\n'+sets('LOT_T')+'  FLib.Reload(Q);'), {EQP: 'A', LOT: 'A'}, 0),
    'the second one is opened in another method': (several(sets('EQP_T')+'  Q.Open;\n'+sets('LOT_T'), ('Reload', OPEN)), {EQP: 'A', LOT: 'A Reload'}, 0),
    'opened by a method that the called one calls': (several(sets('EQP_T')+'  Reload;\n'+sets('LOT_T')+'  Reload;', ('Reload', '  Inner;'), ('Inner', OPEN)), {EQP: 'A Inner', LOT: 'A Inner'}, 0),
    'opened in one branch': (several(sets('EQP_T')+'  if i = 1 then Reload;\n'+sets('LOT_T')+'  Reload;', ('Reload', OPEN)), {EQP: 'A Reload', LOT: 'A Reload'}, 0),
    'set by a called method, opened elsewhere': (several('  P;', ('P', sets('LOT_T')), ('B', OPEN)), {LOT: 'B P'}, 0),
    'set by a called method, then replaced': (several('  P;\n'+sets('EQP_T')+'  Q.Open;', ('P', sets('LOT_T')), ('B', OPEN)), {LOT: 'B P', EQP: 'A B'}, 0),
    'set by a called method in one branch, here in the other': (several('  if i = 1 then P else\n'+sets('EQP_T')+'  Q.Close;', ('P', sets('LOT_T')), ('B', OPEN)), {LOT: 'B P', EQP: 'A B'}, 0),
    'the same, never opened': (several('  if i = 1 then P else\n'+sets('EQP_T')+sets('WIP_T')+'  Q.Open;', ('P', sets('LOT_T'))), {'SELECT * FROM WIP_T': 'A'}, 2),
    'the same, then replaced': (several('  if i = 1 then P else\n'+sets('EQP_T')+sets('WIP_T')+'  Q.Open;', ('P', sets('LOT_T')), ('B', OPEN)), {LOT: 'B P', 'SELECT * FROM WIP_T': 'A B'}, 1),
    'set by a called method twice, the second time in one branch': (several('  P;\n'+sets('EQP_T')+'  if i = 1 then P;\n  Reload;', ('P', sets('LOT_T')), ('Reload', OPEN)), {EQP: 'A Reload', LOT: 'A P Reload'}, 0),
    'set by a called method in one branch': (several(sets('EQP_T')+'  if i = 1 then P;\n  Reload;', ('P', sets('LOT_T')), ('Reload', OPEN)), {EQP: 'A Reload', LOT: 'A P Reload'}, 0),
    'cleared and built line by line': (several("  Q.SQL.Clear;\n  Q.SQL.Add('SELECT * FROM EQP_T');\n  Reload;\n  Q.SQL.Clear;\n  Q.SQL.Add('SELECT * FROM LOT_T');\n  Reload;", ('Reload', OPEN)),
                                       {EQP: 'A Reload', LOT: 'A Reload'}, 0),
    'opened by several methods, then replaced': (several(sets('EQP_T')+'  Reload;\n  Again;\n'+sets('LOT_T')+'  Q.Open;', ('Reload', OPEN), ('Again', OPEN)), {EQP: 'A Again Reload', LOT: 'A Again Reload'}, 0),
    'the called method has a statement of its own': (several(sets('EQP_T')+'  Q.Open;\n  Load;', ('Load', sets('LOT_T')+'  Q.Open;')), {EQP: 'A', LOT: 'Load'}, 0),
    'the called method has a statement of its own, in WITH': (several(sets('EQP_T')+'  Q.Open;\n  Load;', ('Load', "  with Q do begin SQL.Text := 'SELECT * FROM LOT_T'; Open; end;"), ('C', '  Q.Open;')),
                                                              {EQP: 'A', LOT: 'C Load'}, 0),
    'the called method opens first and then has its own': (several(sets('EQP_T')+'  Load;', ('Load', '  Q.Open;\n'+sets('LOT_T')+'  Q.Open;')), {EQP: 'A Load', LOT: 'Load Load'}, 0),
    # What the opener runs is what the component holds at that moment.
    'replaced by a method that the opener calls': (several(sets('LOT_T')+'  Go;', ('Prepare', sets('EQP_T')), ('Go', '  Prepare;\n  Q.Open;')), {EQP: 'Go Prepare'}, 1),
    'replaced with an unknown text before it is opened': (several(sets('LOT_T')+'  Go;', ('Prepare', "  Q.SQL.Text := LoadIt('X');"), ('Go', '  Prepare;\n  Q.Open;')), {'⟨?⟩': 'Go Prepare'}, 1),
    # A command and a text that nobody can read have a place as well.
    'unknown text, opened in another event': (several("  Q.SQL.Text := Edit1.Text;", ('B', OPEN)), {'⟨?⟩': 'A B'}, 0),
    'unknown text on one path, opened by a called method': (several('  if i = 1 then Q.SQL.Text := Edit1.Text else\n'+sets('LOT_T')+'  Go;', ('Go', OPEN)), {'⟨?⟩': 'A Go', LOT: 'A Go'}, 0),
    'command, run in another event': (several("  Q.SQL.Text := 'DROP TABLE TMP_T';", ('B', '  Q.ExecSQL;')), {'DROP TABLE TMP_T': 'A B'}, 0),
    'command on one path, run by a called method': (several("  if i = 1 then Q.SQL.Text := 'COMMIT' else\n"+sets('LOT_T')+'  Go;', ('Go', '  Q.ExecSQL;')), {'COMMIT': 'A Go', LOT: 'A Go'}, 0),
    'command, run again by another event': (several("  Q.SQL.Text := 'DROP TABLE TMP_T';\n  Q.ExecSQL;", ('B', '  Q.ExecSQL;')), {'DROP TABLE TMP_T': 'A B'}, 0),
    'command that is added to an empty list': (several("  Q.SQL.Clear;\n  Q.SQL.Add('DROP TABLE TMP_T');\n  Go;", ('Go', '  Q.ExecSQL;')), {'DROP TABLE TMP_T': 'A Go'}, 0),
    'command that the next method adds to': (several("  Q.SQL.Text := 'ALTER TABLE LOT_T';\n  Go;", ('Go', "  Q.SQL.Add('ADD B NUMBER');\n  Q.ExecSQL;")), {'ALTER TABLE LOT_T ADD B NUMBER': 'A Go', 'ALTER TABLE LOT_T ADD B NUMBER ADD B NUMBER': 'Go'}, 0),
    'command that nobody runs': (several("  Q.SQL.Text := 'DROP TABLE TMP_T';"), {}, 1),
    'command for a query of this method': (several("  R := TQuery.Create(nil);\n  R.SQL.Text := 'DROP TABLE TMP_T';\n  FLib.Reload(R);"), {'DROP TABLE TMP_T': 'A'}, 0),
    'command for a query that a provider opens': (delphi("  R := TQuery.Create(nil);\n  R.SQL.Text := 'GET_LOT';\n  Provider1.DataSet := R;", var='R: TQuery;'), {'GET_LOT': 'A'}, 0),
    'replaced in one branch before it is opened': (several(sets('LOT_T')+'  Go;', ('Prepare', '  if Tag = 1 then\n'+sets('EQP_T')), ('Go', '  Prepare;\n  Q.Open;')), {LOT: 'A Go', EQP: 'Go Prepare'}, 0),
    'replaced in the opener': (several(sets('LOT_T')+'  Go;', ('Go', sets('EQP_T')+'  Q.Open;')), {EQP: 'Go'}, 1),
    'replaced in one branch of the opener': (several(sets('LOT_T')+'  Go;', ('Go', '  if Tag = 1 then\n'+sets('EQP_T')+'  Q.Open;')), {LOT: 'A Go', EQP: 'Go'}, 0),
    'the second one is replaced before it runs': (several(sets('EQP_T')+'  Go;\n'+sets('LOT_T')+'  Load;', ('Go', '  Q.Open;'), ('Load', sets('WIP_T')+'  Q.Open;')),
                                                  {EQP: 'A Go', 'SELECT * FROM WIP_T': 'Go Load'}, 1),
    'replaced in the same method': (several(sets('EQP_T')+sets('LOT_T')+'  Q.Open;'), {LOT: 'A'}, 1),
    'replaced under the opposite condition': (several('  if i = 1 then\n'+sets('EQP_T')+'  if i <> 1 then\n'+sets('LOT_T')+'  with Q do Open;'), {EQP: 'A', LOT: 'A', '⟨?⟩': 'A'}, 0),
    'made from the text before': (several(sets('LOT_T')+"  Q.SQL.Text := Q.SQL.Text + ' WHERE A = 1';\n  Q.Open;"), {LOT+' WHERE A = 1': 'A'}, 0),
    # Something is added on the way. The statement that runs then is another one, and so is the place.
    'extended and opened, then opened elsewhere': (several(ADDED+'  Q.Open;', ('P', sets('LOT_T')), ('B', OPEN)), {LOT: 'B P', LOT+' WHERE A = 1': 'A B'}, 0),
    'extended and opened by the called method, then replaced': (several(sets('LOT_T')+'  X;\n'+sets('EQP_T')+'  X;', ('X', ADDED+'  Q.Open;')),
                                                                {LOT+' WHERE A = 1': 'A X', EQP+' WHERE A = 1': 'A X', EQP+' WHERE A = 1 WHERE A = 1': 'X'}, 0),
    'extended here, opened by the called method, then replaced': (several('  P;\n'+ADDED+'  Reload;\n'+sets('EQP_T')+'  Q.Open;', ('P', sets('LOT_T')), ('Reload', OPEN)),
                                                                  {LOT: 'P Reload', LOT+' WHERE A = 1': 'A Reload', EQP: 'A Reload'}, 0),
    'extended twice on the way': (several(sets('LOT_T')+'  Z;\n'+sets('EQP_T')+'  Q.Open;', ('X', "  Q.SQL.Add('AND B = 1');\n  Q.Open;"), ('Z', ADDED+'  X;')),
                                  {EQP: 'A', EQP+' AND B = 1': 'X', LOT+' WHERE A = 1 AND B = 1': 'A X', EQP+' WHERE A = 1 AND B = 1': 'X Z'}, 0),
    'extended before another method opens it': (several(sets('LOT_T'), ('X', ADDED+'  Q.Open;')), {LOT: 'A', LOT+' WHERE A = 1': 'X'}, 0),
    'extended by a helper': (several(sets('LOT_T')+"  Extend(Q, 'WHERE A = 1');\n  Q.Open;", ('Extend', '  D.SQL.Add(x);', '(D: TQuery; x: string)')), {LOT+' WHERE A = 1': 'A'}, 0),
    'extended by a helper and once more, never opened': (several(sets('LOT_T')+"  Extend(Q, 'WHERE A = 1');\n  Q.SQL.Add('AND B = 1');", ('Extend', '  D.SQL.Add(x);', '(D: TQuery; x: string)')), {LOT+' WHERE A = 1 AND B = 1': 'A'}, 0),
    'the helper never gets the second one': (several(sets('LOT_T')+"  Extend(Q, 'WHERE A = 1');\n  Q.Open;\n"+sets('EQP_T'), ('Extend', '  D.SQL.Add(x);', '(D: TQuery; x: string)')), {LOT+' WHERE A = 1': 'A'}, 1),
    # Every place that runs the statement once more is kept, whoever has listed it.
    'set by a helper, opened again elsewhere': (library(several("  Fetch(Q, 'SELECT * FROM LOT_T');", ('B', '  Q.Open;')), 'procedure Fetch(D: TQuery; const x: string);', '  D.SQL.Text := x;\n  D.Open;'), {LOT: 'B Fetch'}, 0),
    'set by a helper with branches, opened again elsewhere': (several("  Fetch(Q, 'SELECT * FROM LOT_T');", ('Fetch', '  with D do begin SQL.Text := x; Open; end;', '(D: TQuery; x: string)'), ('B', '  Q.Open;')),
                                                              {LOT: 'A B'}, 0),
    'set by a helper with a statement of its own': (several('  Fetch(Q);', ('Fetch', sets('LOT_T', 'D')+'  D.Open;', '(D: TQuery)'), ('B', '  Q.Open;')), {LOT: 'B Fetch'}, 0),
    'set and opened, then opened again elsewhere': (several(sets('LOT_T')+'  Q.Open;', ('B', '  Q.Open;')), {LOT: 'A B'}, 0),
    'opened before it is set': (several('  Q.Open;\n'+sets('LOT_T')), {LOT: 'A A'}, 0),       # the next call runs what this one leaves
    'opened again by the method itself': (several('  Q.Open;\n'+sets('LOT_T')+'  Q.Open;'), {LOT: 'A A'}, 0),
    'opened here and by the called method, then replaced': (several(sets('EQP_T')+'  Q.Open;\n  Reload;\n'+sets('LOT_T')+'  Q.Open;', ('Reload', OPEN)), {EQP: 'A Reload', LOT: 'A Reload'}, 0),
    'opened by two methods, one after the other': (several(sets('LOT_T')+'  Reload;\n  Again;', ('Reload', OPEN), ('Again', OPEN)), {LOT: 'A Again Reload'}, 0),
    'the same helper twice': (several("  Put(Q, 'SELECT * FROM EQP_T');\n  Q.Open;\n  Put(Q, 'SELECT * FROM LOT_T');\n  Q.Open;", ('Put', '  D.SQL.Text := x;', '(D: TQuery; x: string)')), {EQP: 'A', LOT: 'A'}, 0),
    'opened by a nested routine and by another method': (delphi(ADDED+'  Near;\n'+sets('EQP_T')+'  Q.Open;', method(sets('LOT_T'), name='P'), method(OPEN, name='Reload'), methods='procedure P; procedure Reload; procedure A;',
        var='i: Integer;\n  procedure Near;\n  begin\n    with Q do Open;\n    Reload;\n  end;\n'), {LOT: 'P Reload', EQP: 'A Reload', LOT+' WHERE A = 1': 'A Reload', EQP+' WHERE A = 1': 'A Reload'}, 0),
    'set by a nested routine that is only handed over': (delphi('  Each(Load);', method(OPEN, name='B'), methods='procedure B; procedure A;', var='i: Integer;\n  procedure Load;\n  begin\n'+sets('LOT_T')+'  end;\n'), {LOT: 'A B'}, 0),
    'in WITH of another component': (several(sets('LOT_T', 'Q2')+'  with Q do Reload;\n'+sets('EQP_T', 'Q2')+'  Reload;', ('Reload', '  Q2.Open;')), {LOT: 'A Reload', EQP: 'A Reload'}, 0),
    'only refreshed elsewhere': (several(sets('LOT_T')+'  FLib.Prepare(Q);', ('B', '  FLib.OpenQuery(Q);')), {LOT: 'A B'}, 0),
    # A helper that opens its parameter runs what another method has set.
    'opened elsewhere by a helper': (several('  Run(Q);', ('Run', OPENS_IT, '(D: TQuery)'), ('P', sets('LOT_T'))), {LOT: 'A P'}, 0),
    'opened elsewhere by a helper of another unit': (library(several('  Run(Q);', ('P', sets('LOT_T'))), 'procedure Run(D: TQuery);', '  D.Close;\n  D.Open;'), {LOT: 'A P'}, 0),
    'opened elsewhere by a routine that is not here': (several('  OpenQuery(Q);', ('P', sets('LOT_T'))), {LOT: 'A P'}, 0),
    'opened by a helper behind the method that sets it': (several('  P;\n  Run(Q);', ('Run', OPENS_IT, '(D: TQuery)'), ('P', sets('LOT_T'))), {LOT: 'A P'}, 0),
    'opened elsewhere by a helper of a helper': (several('  Run2(Q);', ('Run', OPENS_IT, '(D: TQuery)'), ('Run2', '  Run(D);', '(D: TQuery)'), ('P', sets('LOT_T'))), {LOT: 'A P'}, 0),
    'helper that keeps the SQL when it gets none': (several("  Refill(Q, '');", ('Refill', REFILL, '(D: TQuery; x: string)'), ('P', sets('LOT_T'))), {LOT: 'A P'}, 0),
    'helper that only sets it': (several("  Put(Q, 'SELECT * FROM EQP_T');\n  Put(Q, 'SELECT * FROM LOT_T');\n  Q.Open;", ('Put', '  D.SQL.Text := x;', '(D: TQuery; x: string)')), {LOT: 'A'}, 0),
    'helper that only sets it, opened by the next call': (several("  Q.Open;\n  Put(Q, 'SELECT * FROM EQP_T');\n  Put(Q, 'SELECT * FROM LOT_T');", ('Put', '  D.SQL.Text := x;', '(D: TQuery; x: string)')), {LOT: 'A A'}, 0),
    'text behind the one that a helper runs': (several("  Fetch(Q, 'SELECT * FROM LOT_T');\n  Q.SQL.Add('WHERE A = 1');", ('Fetch', '  D.SQL.Text := x;\n  D.Open;', '(D: TQuery; x: string)')), {LOT: 'Fetch'}, 1),
    # EXIT, BREAK and the next round of a loop are ways as well.
    'FINALLY after EXIT': (several('  try\n'+sets('LOT_T')+'    if i = 1 then Exit;\n'+sets('EQP_T')+'  finally\n    Q.Open;\n  end;'), {EQP: 'A', LOT: 'A'}, 0),
    'FINALLY that sets the SQL after EXIT': (several('  try\n    Exit;\n  finally\n'+sets('LOT_T')+'  end;', ('B', OPEN)), {LOT: 'A B'}, 0),
    'FINALLY does not mix the ways': (several('  try\n    if i = 1 then begin\n'+sets('LOT_T')+'    Exit;\n    end;\n'+sets('EQP_T')+'  finally\n    Beep;\n  end;\n  Q.Open;'), {EQP: 'A'}, 1),
    'FINALLY after BREAK': (several('  for i := 0 to 3 do\n    try\n'+sets('LOT_T')+'      if i = 1 then Break;\n'+sets('EQP_T')+'    finally\n      Q.Open;\n    end;'), {EQP: 'A', LOT: 'A'}, 0),
    'the next round opens what this one sets': (several('  while Tag = 1 do begin\n    Q.Open;\n'+sets('LOT_T')+sets('EQP_T')+'  end;\n'+sets('WIP_T')+'  Q.Open;'), {EQP: 'A', 'SELECT * FROM WIP_T': 'A A', '⟨?⟩': 'A'}, 1),
    'the next round opens it in a called method': (several('  while Tag = 1 do begin\n    Reload;\n'+sets('EQP_T')+'  end;\n'+sets('WIP_T')+'  Q.Open;', ('Reload', OPEN)), {EQP: 'A Reload', 'SELECT * FROM WIP_T': 'A Reload'}, 0),
    'the next round opens it after CLEAR': (several('  Q.SQL.Clear;\n  while Tag = 1 do begin\n    with Q do if Tag = 2 then Open;\n'+sets('EQP_T')+'  end;\n'+sets('WIP_T')+'  Q.Open;'), {EQP: 'A', 'SELECT * FROM WIP_T': 'A'}, 0),
    'EXIT leaves the text of its own way': (several('  if i = 1 then begin\n'+sets('LOT_T')+'    Exit;\n  end;\n'+sets('EQP_T')+'  Q.Close;', ('B', OPEN)), {EQP: 'A B', LOT: 'A B'}, 0),
    'EXIT through FINALLY leaves the text of its own way': (several('  try\n    if i = 1 then begin\n'+sets('LOT_T')+'      Exit;\n    end;\n'+sets('EQP_T')+'  finally\n    Beep;\n  end;\n'+sets('WIP_T')+'  Q.Open;', ('B', OPEN)),
                                                            {LOT: 'A B', 'SELECT * FROM WIP_T': 'A B'}, 1),
    'a loop inside a loop': (several('  while Tag = 1 do begin\n    while Tag = 2 do Q.Open;\n'+sets('LOT_T')+'  end;'), {LOT: 'A', '⟨?⟩': 'A'}, 0),
    'a loop that adds a line and opens it': (several(sets('LOT_T')+'  while Tag = 1 do begin\n'+ADDED+'    Q.Open;\n'+sets('EQP_T')+'  end;'), {LOT+' WHERE A = 1': 'A', EQP+' WHERE A = 1': 'A'}, 1),
    'a loop behind a method that sets it': (several('  P;\n  repeat\n'+ADDED+'    Q.Open;\n'+sets('EQP_T')+'  until Tag = 1;', ('P', sets('LOT_T'))),
                                            {LOT: 'P', LOT+' WHERE A = 1': 'A', EQP+' WHERE A = 1': 'A'}, 1),
    'a loop behind a method that sets it, and a branch': (several('  P;\n  repeat\n    if Tag = 2 then\n'+sets('EQP_T')+ADDED+'    Q.Open;\n'+sets('WIP_T')+'  until Tag = 1;', ('P', sets('LOT_T'))),
                                                          {LOT: 'P', LOT+' WHERE A = 1': 'A', EQP+' WHERE A = 1': 'A', 'SELECT * FROM WIP_T WHERE A = 1': 'A'}, 1),
    'a loop with a helper that adds a line': (several(sets('LOT_T')+"  while Tag = 1 do begin\n    Extend(Q, 'WHERE A = 1');\n    Q.Open;\n"+sets('EQP_T')+'  end;', ('Extend', '  D.SQL.Add(x);', '(D: TQuery; x: string)')),
                                              {LOT+' WHERE A = 1': 'A', EQP+' WHERE A = 1': 'A'}, 1),
    'a loop with a helper that only sometimes sets it': (several("  while Tag = 1 do begin\n    Q.Open;\n    while Tag = 2 do Maybe(Q, 'SELECT * FROM LOT_T');\n  end;", ('Maybe', '  if Tag = 1 then D.SQL.Text := x;\n  D.Open;', '(D: TQuery; x: string)')),
                                                         {LOT: 'A A', '⟨?⟩': 'A A'}, 0),
    'the next round returns with it': (several('  while Tag = 1 do begin\n    if i = 1 then Exit;\n'+sets('LOT_T')+'  end;\n'+sets('WIP_T')+'  Q.Open;', ('B', OPEN)), {LOT: 'A B', 'SELECT * FROM WIP_T': 'A B'}, 0),
}


class Opened(unittest.TestCase):
    maxDiff = None

    def test_statements_of_one_component(self):
        for name, (files, places, idle) in OPENED.items():
            with self.subTest(name):
                r = build(files)
                self.assertEqual(runs(r), places)
                self.assertEqual(sum('沒看到執行' in g['reason'] for g in r['gap']), idle, gaps(r))
                added = [n for n in nodes(r) if '接上其他文字後執行' in str(n['reasons'])]
                self.assertEqual([' '.join(n['sql'].split()) for n in added], [LOT]*(name in ('extended before another method opens it', 'a loop behind a method that sets it', 'a loop behind a method that sets it, and a branch')))

    def test_the_last_change_gives_the_row(self):
        """The text stands in another method, and a third one adds to it. The card points at the call that did so last."""
        files = several('  Q.SQL.Text := FSQL;\n  i := 1;\n  Extend;\n  i := 2;', ('Prepare', "  FSQL := 'SELECT * FROM LOT_T';"), ('Extend', ADDED), ('B', OPEN))
        row = lambda files: [(' '.join(n['sql'].split()), files['uLot.pas'].split('\n')[n['line']-1].strip()) for n in nodes(build(files)) if n['name'].endswith('.A')]
        self.assertEqual(row(files), [(LOT+' WHERE A = 1', 'Extend;')])
        files = several("  Q.SQL.Clear;\n  P;\n  i := 1;\n  if i = 1 then Q.SQL.Text := '';\n  Reload;", ('P', sets('LOT_T')), ('Reload', OPEN))       # one branch throws it away again
        self.assertEqual(row(files), [(LOT, 'P;')])

    def test_the_same_text_in_two_components(self):
        """Each one is opened somewhere else. The places do not mix."""
        r = build(several(sets('LOT_T')+'  Q.Open;\n'+sets('LOT_T', 'Q2')+'  Q2.Open;', ('B', OPEN)))
        name = {n['id']: n['name'] for n in r['knowledge']['nodes']}
        found = {n['name']: sorted(name[e['src']] for e in r['knowledge']['edges'] if e['kind'] == 'USES_SQL' and e['dst'] == n['id']) for n in nodes(r)}
        self.assertEqual(found, {'Q.Open · TF.A': ['TF.A', 'TF.B'], 'Q2.Open · TF.A': ['TF.A']})

    def test_a_statement_of_the_form_belongs_to_the_method_that_opens_it(self):
        show = 'procedure TfrmLot.A;\nbegin\n  Reload;{}\nend;\nprocedure TfrmLot.Reload;\nbegin\n  Q.Close;\n  Q.Open;\nend;'
        for more, places in (('', {LOT: 'Reload'}), (sets('EQP_T')+'  Reload;', {LOT: 'Reload', EQP: 'A Reload'})):
            r = build({'uLot.pas': pas(show.format('\n'+more), methods='procedure A; procedure Reload;'), 'uLot.dfm': form(query('Q', LOT))})
            self.assertEqual(runs(r), places)


class Identity(unittest.TestCase):
    def test_every_place_is_a_statement_of_its_own(self):
        r = build(delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.Open;\n  Q.Close;\n  Q.Open;"))
        lines = [n['line'] for n in nodes(r)]
        self.assertEqual(len(set(lines)), 2)
        self.assertEqual(max(lines)-min(lines), 2)
        self.assertEqual(data(r), {('TF.A', 'READS', 'LOT_T')})
        r = build(package("  EXECUTE IMMEDIATE 'SELECT * FROM LOT_T';\n  EXECUTE IMMEDIATE 'SELECT * FROM LOT_T';"))
        self.assertEqual(len({n['line'] for n in nodes(r)}), 2)

    def test_the_order_of_files_and_methods_changes_nothing(self):
        """A text can come from a method that is read later, in this unit or another one."""
        lib = "unit {0};\ninterface\nuses Classes;\ntype\n  TLib = class(TObject)\n    FSQL, FOrder: string;\n    {1}\n  end;\nvar Lib: TLib;\nimplementation\n{2}\nend.\n"
        parts = [("function LotSql: string;", "function TLib.LotSql: string;\nbegin\n  Result := StringReplace(FSQL, '/*1*/', 'WHERE A = 1', []);\nend;"),
                 ("procedure Prepare;", "procedure TLib.Prepare;\nbegin\n  FSQL := FirstSql + ' /*1*/';\nend;"),
                 ("function FirstSql: string;", "function TLib.FirstSql: string;\nbegin\n  Result := 'SELECT * FROM LOT_T';\nend;")]
        seen = set()
        for name in ('uAaa', 'uZzz'):
            for order in itertools.permutations(parts):
                files = delphi('  with Q do begin SQL.Text := Lib.LotSql; Open; end;')
                files['uLot.pas'] = files['uLot.pas'].replace('interface', 'interface\nuses '+name+';', 1)
                files[name+'.pas'] = lib.format(name, '\n    '.join(x for x, _ in order), '\n'.join(x for _, x in order))
                seen.add(tuple(listed(build(files), '.A')))
        self.assertEqual(seen, {(LOT+' WHERE A = 1',)})

    def test_a_statement_keeps_its_id(self):
        """The id follows from place and text. Other statements in the project do not change it."""
        first = delphi("  with Q do begin SQL.Text := 'SELECT * FROM LOT_T'; Open; end;")
        more = dict(first, **{'aaa.sql': package("  EXECUTE IMMEDIATE 'SELECT * FROM EQP_T';")['pkg.sql']})
        ids = [{n['id']: n['sql'] for n in nodes(build(files))} for files in (first, more)]
        self.assertEqual((len(ids[0]), len(ids[1])), (1, 2))
        self.assertLess(ids[0].items(), ids[1].items())

    def test_places_that_run_a_statement_of_another_method(self):
        r = build(delphi('  Q.Open;', method("  Q.SQL.Text := 'SELECT * FROM LOT_T';", name='Prepare'), method('  Q.Close;\n  Q.Open;', name='B'),
                         methods='procedure Prepare; procedure A; procedure B;'))
        statement, = nodes(r)
        name = {n['id']: n['name'] for n in r['knowledge']['nodes']}
        runs = Counter(name[e['src']] for e in r['knowledge']['edges'] if e['kind'] == 'USES_SQL' and e['dst'] == statement['id'])
        self.assertEqual(runs, {'TF.Prepare': 1, 'TF.A': 1, 'TF.B': 1})

    def test_a_text_that_another_method_sets_is_shown_at_the_call(self):
        """An unknown text says nothing new there. The method that sets it lists it once."""
        for value, rows in (("'SELECT * FROM LOT_T'", [('TF.A', '  Prepare;'), ('TF.Prepare', "  Q.SQL.Text := 'SELECT * FROM LOT_T';")]), ('Edit1.Text', [('TF.Prepare', '  Q.SQL.Text := Edit1.Text;')])):
            files = delphi('  Q.SQL.Clear;\n  Prepare;', method(f'  Q.SQL.Text := {value};', name='Prepare'), method('  Q.Open;', name='B'), methods='procedure Prepare; procedure B; procedure A;')
            text = files['uLot.pas'].split('\n')
            with self.subTest(value):
                r = build(files)
                self.assertEqual(sorted((n['name'].rpartition(' ')[2], text[n['line']-1]) for n in nodes(r) if n['name'].rpartition('.')[2] != 'B'), rows)

    def test_a_text_from_another_unit_is_shown_where_it_is_set(self):
        files = delphi('  Q.SQL.Text := SELECT_LOT;', method('  Q.Open;', name='B'), methods='procedure B; procedure A;')
        files['uLot.pas'] = files['uLot.pas'].replace('interface', 'interface\nuses uSql;', 1)
        files['uSql.pas'] = 'unit uSql;\ninterface\nconst'+'\n'*200+"  SELECT_LOT = 'SELECT * FROM LOT_T';\nimplementation\nend.\n"
        statement, = nodes(build(files))
        self.assertEqual((statement['name'].rpartition('.')[2], files['uLot.pas'].split('\n')[statement['line']-1]), ('A', '  Q.SQL.Text := SELECT_LOT;'))

    def test_places_that_run_the_same_statement_again(self):
        r = build(delphi("  with Q do begin SQL.Text := 'SELECT * FROM LOT_T'; Open; end;", method('  Q.Close;\n  Q.Open;', name='B'), methods='procedure A; procedure B;'))
        statement, = nodes(r)
        name = {n['id']: n['name'] for n in r['knowledge']['nodes']}
        self.assertEqual({name[e['src']] for e in r['knowledge']['edges'] if e['kind'] == 'USES_SQL' and e['dst'] == statement['id']}, {'TF.A', 'TF.B'})

    def test_a_text_that_passes_through_several_units(self):
        """Nothing in these units looks like SQL. A statement is listed where it is given, and so is one that nobody can read."""
        passes = "unit {0};\ninterface\nuses {1};\nprocedure {2}(const x: string);\nimplementation\nprocedure {2}(const x: string);\nbegin\n  while Busy do {3}(x);\nend;\nend.\n"
        files = library(several("  Top('SELECT * FROM LOT_T');", ('B', "  Top(ReadSetting('Main'));"), ('C', "  RunIt(ReadSetting('Main'));")), 'procedure RunIt(const x: string);', '  with Dm.Q do begin SQL.Text := x; Open; end;')
        files.update({'uMid.pas': passes.format('uMid', 'uBase', 'Pass', 'RunIt'), 'uTop.pas': passes.format('uTop', 'uMid', 'Top', 'Pass')})
        files['uLot.pas'] = files['uLot.pas'].replace('uBase', 'uBase, uTop', 1)
        for rules in ((), RULES):
            r = build(files, rules)
            with self.subTest(rules=bool(rules)):
                self.assertEqual({(n['name'], ' '.join(n['sql'].split())) for n in nodes(r)}, {('Top · TF.A', LOT), ('Top · TF.B', '⟨?⟩'), ('RunIt · TF.C', '⟨?⟩')})

    def test_a_loop_reports_an_error_once(self):
        r = build(delphi("  t := 'LOT_T';\n  for i := 0 to 3 do begin\n    if i = 2 then raise Exception.Create('Lot is on hold');\n    with Q do begin SQL.Text := 'SELECT * FROM ' + t; Open; end;\n    t := 'EQP_T';\n  end;"))
        self.assertEqual([c['name'] for c in r['cards'] if c['type'] == 'ERROR'], ['Lot is on hold'])
        self.assertEqual(listed(r), [EQP, LOT])

    def test_spacing_makes_no_second_statement(self):
        r = build(delphi("  if i = 1 then s := 'SELECT *  FROM LOT_T' else s := 'SELECT * FROM LOT_T '; with Q do begin SQL.Text := s; Open; end;"))
        self.assertEqual(listed(r), [LOT])
        r = build(delphi("  if i = 1 then s := 'A  B' else s := 'A B'; with Q do begin SQL.Text := 'SELECT * FROM LOT_T WHERE C = ''' + s + ''''; Open; end;"))
        self.assertEqual(len(nodes(r)), 2)

    def test_receivers_on_one_line(self):
        """Two receivers of the same text on one line run two statements."""
        for rules, body, names in [
                ((), 'try Q.SQL.Text := s; Q2.SQL.Text := s; Q.Open; Q2.Open; except end;', ['Q.Open', 'Q2.Open']),
                ((), 'try FDb.Query(s); FDb.ExecSQL(s); except end;', ['FDb.ExecSQL', 'FDb.Query']),
                (RULES, 'FDb.Query(s); Q.Open(s);', ['FDb.Query', 'Q.Open']),
                (RULES, 'FDb.Query(s); Q.SQL.Add(s); Q.Active := True;', ['FDb.Query', 'Q.Active'])]:
            with self.subTest(body):
                r = build(delphi("  s := 'SELECT * FROM LOT_T';\n  "+body), rules)
                self.assertEqual(sorted(n['name'].partition(' ')[0] for n in nodes(r)), names)
                self.assertEqual(listed(r), [LOT, LOT])
        r = build(delphi('  try FDb.Query(Edit1.Text); FDb.ExecSQL(Edit2.Text); except end;'), RULES)
        self.assertEqual(listed(r), ['? ⟨?⟩']*2)

    def test_a_call_that_both_readers_know(self):
        """The tracer proves a registered call with a literal. The reading of the text does not list it again."""
        for call in ("FDb.Query('SELECT * FROM LOT_T');", "Self.FDb.Query('SELECT * ' +\n    'FROM LOT_T');", "FDb.Query(\n    'SELECT * FROM LOT_T');"):
            with self.subTest(call):
                r = build(delphi('  '+call+"\n  with Q2 do begin SQL.Text := 'SELECT * FROM EQP_T'; Open; end;"), RULES)
                self.assertEqual(listed(r), [EQP, LOT])

        for first, unknown in (("'DROP TABLE EQP_T'", 'DROP TABLE EQP_T'), ("'COMMIT'", 'COMMIT'), ('Edit1.Text', '⟨?⟩')):
            with self.subTest(first):       # the tracer lists this path itself
                r = build(delphi(f"  if Tag = 1 then s := {first} else s := 'SELECT * FROM LOT_T';\n  FDb.Query(s);"), RULES)
                self.assertEqual(listed(r), ['? '+unknown, LOT])

    def test_registered_components(self):
        body = '''  FDb.Query('SELECT * FROM LOT_T WHERE A = 1');
  if Tag = 1 then s := 'SELECT * FROM LOT_T' else s := Edit1.Text;
  FDb.Query(s);'''
        r = build(delphi(body), RULES)
        self.assertEqual(listed(r), ['? ⟨?⟩', LOT, LOT+' WHERE A = 1'])
        self.assertNotIn('元件尚未登錄', ' '.join(x for n in nodes(r) for x in n['reasons']))


class Unknown(unittest.TestCase):
    def test_a_loop_that_ends_with_an_unknown_statement(self):
        """The first round is known, the next one is not. Both are said at the same call, also when the tracer has read the first one."""
        for body in ('repeat FDb.Query(s); s := LoadSQL; until i = 1;', 'while FDb.Query(s) do s := LoadSQL;', 'for i := 0 to 1 do begin FDb.Query(s); s := LoadSQL; end;'):
            with self.subTest(body):
                r = build(delphi("  s := 'SELECT * FROM LOT_T';\n  "+body), RULES)
                self.assertEqual([(n['sql'], n['status'], n['reasons'][-1]) for n in nodes(r)], [(LOT, 'candidate', query6.BRANCH), ('⟨?⟩', 'unresolved', query6.OTHER_PATH)])
                self.assertIn(query6.OTHER_PATH, gaps(r))

    def test_an_unknown_path_says_so(self):
        for files in (delphi("  if i = 1 then s := 'SELECT * FROM LOT_T' else s := Edit1.Text;\n  with Q do begin SQL.Text := s; Open; end;"),
                      package("  IF flag = 1 THEN s := 'SELECT * FROM LOT_T'; ELSE s := input_sql; END IF;\n"+EXEC)):
            r = build(files)
            open_, known = sorted(nodes(r), key=lambda n: n['status'] == 'candidate')
            self.assertEqual((open_['status'], known['status']), ('unresolved', 'candidate'))
            self.assertIn(query6.OTHER_PATH, open_['reasons'])
            self.assertIn(query6.BRANCH, known['reasons'])
            self.assertEqual(open_['references'], [])
            self.assertIn(query6.OTHER_PATH, gaps(r))

    def test_unknown_paths_keep_a_reason_each(self):
        """Paths that show the same text, which is none, share a card. Every reason stays on it and in the list of gaps."""
        old, given, other = '沿用元件原有的 SQL', '由參數 GIVEN 傳入的 SQL', 'SQL 由執行期決定'
        for body, reasons, texts, setting in [
                ("  if i = 1 then Q.SQL.Text := Edit1.Text;\n  with Q do Open;", (old, other), ['? ⟨?⟩'], {}),
                ("  if i = 1 then Q.SQL.Text := Edit1.Text else if i = 2 then Q.SQL.Text := 'SELECT * FROM LOT_T';\n  with Q do Open;", (old, other), ['? ⟨?⟩', LOT], {}),
                ("  if i = 1 then s := Edit1.Text else s := given;\n  with Q do begin SQL.Text := s; Open; end;", (given, other), ['? ⟨?⟩'],
                 dict(args='(given: string)', methods='procedure A(given: string);'))]:
            with self.subTest(body):
                r = build(delphi(body, **setting))
                self.assertEqual(listed(r), texts)
                card = ' '.join(next(n for n in nodes(r) if n['status'] == 'unresolved')['reasons'])
                for reason in reasons:
                    self.assertIn(reason.casefold(), card.casefold())
                    self.assertIn(reason.casefold(), gaps(r).casefold())

    def test_a_path_that_was_read_does_not_hide_an_unknown_one(self):
        r = build(delphi("  if i = 1 then s := 'SELECT * FROM LOT' + Chr(95) + 'T' else s := Edit1.Text;\n  Q.SQL.Text := s;\n  Q.Open;"))
        self.assertEqual(listed(r), ['? ⟨?⟩', LOT])
        self.assertIn(query6.OTHER_PATH, gaps(r))

    def test_the_known_path_still_covers_its_text(self):
        r = build(delphi("  t := 'LOT_T'; if i = 1 then t := Edit1.Text;\n  with Q do begin SQL.Text := 'SELECT * FROM ' + t; Open; end;"))
        self.assertEqual(r['knowledge']['summary']['matched'], r['knowledge']['summary']['signals'])

    def test_too_many_paths_are_announced(self):
        """Every optional table appears, with and without the others. What does not fit is reported."""
        n = 9
        pas = "  s := 'SELECT * FROM LOT_T';\n"+''.join(f"  if i = {i} then s := s + ' JOIN T{i} ON 1 = 1';\n" for i in range(n))+'  '+WITH.format('s')
        pls = "  s := 'SELECT * FROM LOT_T';\n"+''.join(f"  IF flag = {i} THEN s := s || ' JOIN T{i} ON 1 = 1'; END IF;\n" for i in range(n))+EXEC
        for files in (delphi(pas), package(pls)):
            r = build(files)
            self.assertEqual(tables(r), {'LOT_T', *(f'T{i}' for i in range(n))})
            self.assertLessEqual(len(nodes(r)), query6.MAX_PAIRS+1)
            self.assertIn(query6.TOO_MANY, gaps(r))

    def test_a_list_still_announces_too_many_paths(self):
        many = '\n'.join(f"  if i = {n} then L.Add('AND C{n} = {n}');" for n in range(9))
        for text, names in (('L.Text', {'LOT_T'}), ("StringReplace(L.Text, Edit1.Text, '', [])", set())):
            r = build(delphi("  L := TStringList.Create;\n  L.Add('SELECT * FROM LOT_T WHERE 1 = 1');\n"+many+f"\n  s := {text};\n  with Q do begin SQL.Text := s; Open; end;"))
            self.assertIn(query6.TOO_MANY, {x for n in nodes(r) for x in n['reasons']})
            self.assertEqual(tables(r), names)

    def test_unfinished_build_settings(self):
        """A directive that does not end hides nothing and stops nothing."""
        body = "  EXECUTE IMMEDIATE 'SELECT * FROM LOT_T';"
        for text in ('$IF $$x\n'+body, '$IF $$x $THEN\n'+body, body+'\n$ELSE', '$END\n'+body, '$ERROR\n'+body):
            with self.subTest(text):
                self.assertEqual(tables(build(package(text))), {'LOT_T'})
        self.assertIn('未辨識', gaps(build({'a.sql': '$IF $$x $THEN'})))
        self.assertEqual(tables(build({'a.sql': '$IF $$x\nCREATE OR REPLACE PROCEDURE P IS\nBEGIN\n'+body+'\nEND;\n/\n'})), {'LOT_T'})
        for start, end in (('{$IFDEF X}', ''), ('', '{$ENDIF}'), ('{$ELSE}', ''), ('{$ENDIF}', '{$IF}'), ('{$IF}', '{$ELSEIF}')):
            with self.subTest(start+end):
                self.assertEqual(tables(build(delphi('  '+start+"with Q do begin SQL.Text := 'SELECT * FROM LOT_T'; Open; end;"+end))), {'LOT_T'})
        # Without the setting nothing stands in front of := and behind the name of the constant.
        self.assertEqual(listed(build(delphi("  {$IFDEF X}t{$ENDIF} := 'LOT_T';\n  "+WITH.format("'SELECT * FROM ' + t")))), [LOT])
        self.assertEqual(listed(build({'uLot.pas': unit(BY_CONSTANT, head="const T_LOT {$IFDEF X}= 'LOT_T'{$ENDIF};")})), ['? SELECT * FROM ⟨?⟩', LOT])

    def test_a_build_is_a_path(self):
        for files in (delphi("  {$IFDEF X}t := 'LOT_T';{$ELSE}t := 'EQP_T';{$ENDIF}\n  "+WITH.format("'SELECT * FROM ' + t")),
                      package("$IF $$x $THEN\n  t := 'LOT_T';\n$ELSE\n  t := 'EQP_T';\n$END\n  EXECUTE IMMEDIATE 'SELECT * FROM ' || t;")):
            r = build(files)
            self.assertEqual([query6.BRANCH in n['reasons'] for n in nodes(r)], [True, True])

    def test_too_many_build_settings_are_announced(self):
        """Each site alone is listed. Two settings at once may be a build as well."""
        for n in (3, 4):
            pas = ''.join(f"{{$IFDEF SITE{i}}}t := t + 'T{i}';{{$ENDIF}}" for i in range(n))+' '+WITH.format("'SELECT * FROM A' + t")
            pls = ''.join(f"$IF $$site{i} $THEN t := t || 'T{i}'; $END\n" for i in range(n))+"  EXECUTE IMMEDIATE 'SELECT * FROM A' || t;"
            for files in (delphi(pas), package(pls)):
                r = build(files)
                self.assertEqual(len(nodes(r)), 8 if n == 3 else 6)
                self.assertEqual(query6.TOO_MANY in gaps(r), n == 4)
        r = build(delphi('{$IFDEF A}Beep;{$ENDIF}{$IFDEF B}Beep;{$ENDIF}{$IFDEF C}Beep;{$ENDIF}{$IFDEF D}Beep;{$ENDIF}'))
        self.assertNotIn(query6.TOO_MANY, gaps(r))
        r = build({'uLot.pas': unit(BY_CONSTANT, head="const T_LOT = 'A'"+''.join(f"{{$IFDEF SITE{i}}} + 'T{i}'{{$ENDIF}}" for i in range(4))+';')})
        self.assertEqual(len(nodes(r)), 6)
        self.assertIn('常數 T_LOT · '+query6.TOO_MANY, gaps(r))

    @unittest.skipUnless(os.environ.get('CODECARDS_ROSLYN') or polyglot.ready(), 'needs the C# parser')
    def test_a_directive_in_csharp_is_announced(self):
        code = '''
#if SITE_A
    t = "LOT_T";
#else
    t = "EQP_T";
#endif
    s = "SELECT * FROM " + t;'''
        r = build({'C.cs': CS.replace('BODY', code)}, languages=['cs'])
        self.assertEqual(listed(r), [EQP])
        self.assertIn('條件編譯只讀取沒有定義符號時的內容', gaps(r))

    def test_a_limit_for_nested_routines_is_announced(self):
        text = '''procedure TF.A;
var n: Integer;
  procedure Add(x: string);
  begin
    Q.SQL.Add(x);
  end;
begin
  Q.SQL.Clear;
  Add('SELECT * FROM LOT_T WHERE 1 = 0');
'''+"  Add('OR A = 1');\n"*1100+"  Add('UNION SELECT * FROM EQP_T');\n  with Q do Open;\nend;"
        r = build({'uLot.pas': unit(text)})
        self.assertEqual(tables(r), {'LOT_T'})
        self.assertTrue(listed(r)[0].endswith('⟨?⟩'))

    def test_a_limit_for_nesting_is_announced(self):
        n = 130
        r = build(delphi('begin\n'*n+"with Q do begin SQL.Text := 'SELECT * FROM LOT_T'; Open; end;\n"+'end;\n'*n))
        self.assertIn('未完整讀取', gaps(r))
        # Every loop replaces a text of its own. Reading all of them again would double the work at each level.
        n, loops = 11, range(11)
        pas = ''.join(f"t{i} := 'A{i}_T';\nfor i := 0 to 1 do begin\n" for i in loops)+''.join(WITH.format(f"'SELECT * FROM ' + t{i}")+'\n' for i in loops)+''.join(
            f"t{i} := 'B{i}_T';\nend;\n" for i in reversed(loops))
        pls = ''.join(f"  t{i} := 'A{i}_T';\n  FOR i IN 0..1 LOOP\n" for i in loops)+''.join(f"  EXECUTE IMMEDIATE 'SELECT * FROM ' || t{i};\n" for i in loops)+''.join(
            f"  t{i} := 'B{i}_T';\n  END LOOP;\n" for i in reversed(loops))
        for files in (delphi(pas, var='i: Integer; '+''.join(f't{i}: string; ' for i in loops)), package(pls, inner=''.join(f'    t{i} VARCHAR2(30);\n' for i in loops))):
            r = build(files)
            self.assertIn('未完整讀取', gaps(r))
            self.assertLessEqual({f'A{i}_T' for i in loops}, tables(r))

    def test_a_jump_that_nobody_follows_is_announced(self):
        # Back is a loop, which only the Delphi reader goes through again. A label can also be missing in what was read.
        for files, found in ((delphi("  s := 'SELECT * FROM LOT_T';\n  if i = 1 then goto away;\n  Q.SQL.Text := s; Q.Open;"), [LOT]),
                             (package("  s := 'SELECT * FROM LOT_T';\n  <<again>>\n  EXECUTE IMMEDIATE s;\n  s := 'SELECT * FROM EQP_T';\n  IF flag = 1 THEN GOTO again; END IF;"), [LOT]),
                             (package("  s := 'SELECT * FROM LOT_T';\n  IF flag = 1 THEN GOTO away; END IF;\n  EXECUTE IMMEDIATE s;"), [LOT])):
            with self.subTest(files):
                r = build(files)
                self.assertEqual(listed(r), found)
                self.assertIn('未完整讀取', gaps(r))
        # A round that leaves everything as it was needs no other one.
        r = build(package("  <<again>>\n  EXECUTE IMMEDIATE 'SELECT * FROM LOT_T';\n  IF flag = 1 THEN GOTO again; END IF;"))
        self.assertEqual((listed(r), '未完整讀取' in gaps(r)), ([LOT], False))
        # In the next round of a loop the same label lies ahead once more.
        r = build(delphi("  repeat\n    Q.SQL.Text := 'SELECT * FROM LOT_T' + s; Q.Open;\n    if i = 1 then goto next;\n    s := ' WHERE A = 1';\n  next:\n  until Tag = 1;"))
        self.assertEqual((listed(r), '未完整讀取' in gaps(r)), ([LOT, LOT+' WHERE A = 1'], False))
        r = build(package("  LOOP\n    EXECUTE IMMEDIATE 'SELECT * FROM LOT_T' || t;\n    IF flag = 1 THEN GOTO next; END IF;\n    t := ' WHERE A = 1';\n    <<next>>\n    NULL;\n  END LOOP;"))
        self.assertEqual((listed(r), '未完整讀取' in gaps(r)), ([LOT, LOT+' WHERE A = 1'], False))

    def test_the_first_choice_of_a_process(self):
        with unittest.mock.patch.object(query6, '_CHOICES', itertools.count()):
            r = build(delphi("  try\n    try s := 'SELECT * FROM LOT_T'; Check; s := 'x'; finally s := s + ' WHERE A = 1'; end;\n  except Q.SQL.Text := s; Q.Open; end;"))
        self.assertEqual(listed(r), [LOT+' WHERE A = 1'])

    def test_a_statement_of_a_failed_attempt_in_another_method(self):
        body = "  try\n  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Check;\n  Q.SQL.Text := 'SELECT * FROM EQP_T';\n  except\n  end;"
        self.assertEqual(runs(build(several(body, ('B', '  Q.Open;')))), {LOT: 'A B', EQP: 'A B'})

    def test_a_limit_for_the_rounds_of_a_loop(self):
        """Every round passes a table on from one variable to the next. What only comes after the last round that is read is announced."""
        for n in (query6.MAX_TURNS, query6.MAX_TURNS+1):
            names = [f'v{i}' for i in range(n)]
            start, move = [f"{name} := 'T{i}'" for i, name in enumerate(names)], [f'{a} := {b}' for a, b in zip(names, names[1:])]
            pas = f"  {'; '.join(start)};\n  while i < 9 do begin\n    with Q do begin SQL.Text := 'SELECT * FROM ' + v0; Open; end;\n    {'; '.join(move)};\n  end;"
            pls = f"  {'; '.join(start)};\n  LOOP\n    EXECUTE IMMEDIATE 'SELECT * FROM ' || v0;\n    {'; '.join(move)};\n  END LOOP;"
            for files in (delphi(pas, var='i: Integer; '+', '.join(names)+': string;'), package(pls, inner=''.join(f'    {name} VARCHAR2(30);\n' for name in names))):
                r = build(files)
                self.assertEqual(tables(r), {f'T{i}' for i in range(query6.MAX_TURNS)})
                self.assertEqual('未完整讀取' in gaps(r), n > query6.MAX_TURNS)

    def test_functions_that_call_each_other(self):
        """Numbers are not joined like texts. A text that grows without end is announced."""
        for kind, start, tail, short in (('Integer', '1', 'Up(n - 1)', False), ('string', "'SELECT 1 FROM LOT_T'", "' UNION ' + Up(n - 1)", True)):
            down, up = (method(body, name=name, head='function', args=f'(n: Integer): {kind}') for name, body in (
                ('Down', f"  if n < 0 then raise Exception.Create('negative');\n  Result := {start};\n  if n > 0 then Result := Result + {tail};"), ('Up', '  Result := Down(n);')))
            r = build(delphi('  with Q do begin SQL.Text := Down(3); Open; end;' if short else '  i := Down(3);', down, up,
                             methods=f'function Down(n: Integer): {kind}; function Up(n: Integer): {kind}; procedure A;'))
            self.assertEqual('未完整讀取' in gaps(r), short)
            self.assertEqual(tables(r), {'LOT_T'} if short else set())

    def test_methods_that_only_call_each_other(self):
        """Their texts go round in a circle. The reading ends all the same, and shows what they start with and what they make of it."""
        change = "StringReplace(x, '{}', '{}', [])".format
        for names, bodies in (('P', ["  if i = 1 then P("+change('LOT_T', 'EQP_T')+");"]),
                              ('P R', ["  R("+change('LOT_T', 'EQP_T')+");", "  P("+change('EQP_T', 'WIP_T')+");"]),
                              ('P R S', ["  R("+change('LOT_T', 'EQP_T')+");", "  S("+change('EQP_T', 'WIP_T')+");", "  P("+change('WIP_T', 'LOT_T')+");"])):
            names = names.split()
            r = build(delphi("  P('SELECT * FROM LOT_T');", *(method(body, name=name, args='(x: string)') for name, body in zip(names, bodies)),
                             methods=' '.join(f'procedure {name}(x: string);' for name in names)+' procedure A;'))
            with self.subTest(len(names)):
                self.assertIn('EQP_T', tables(r))
                self.assertLessEqual(tables(r), {'LOT_T', 'EQP_T', 'WIP_T'})

    def test_methods_that_add_to_each_other(self):
        """Every round makes the statement longer. After some of them nobody reads on, and the card says so."""
        add = "  Q.SQL.Add(x);\n  {0}(x + ' {1}');\n  {0}(x);"
        r = build(delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  P('AND A = 1');\n  Q.Open;", method(add.format('R', 'AND B = 2'), name='P', args='(x: string)'),
                         method(add.format('P', 'AND C = 3'), name='R', args='(x: string)'), methods='procedure P(x: string); procedure R(x: string); procedure A;'))
        self.assertEqual(tables(r), {'LOT_T'})
        self.assertTrue(all(x.removeprefix('? ').startswith(('⟨?⟩', LOT+' AND A = 1')) for x in listed(r)), listed(r))
        self.assertIn('未完整讀取', gaps(r))

    def test_functions_that_learn_from_each_other(self):
        """Each one can return what its neighbours know. The last one hears of the first after several rounds, and nothing is missing."""
        n = 7
        bodies = [f"  case i of\n    0: Result := '{chr(65+k)}_T';\n"+''.join(f'    {x+2}: Result := F{x};\n' for x in (k-1, k+1) if 0 <= x < n)+'  end;' for k in range(n)]
        r = build(delphi(f"  with Q do begin SQL.Text := 'SELECT * FROM ' + F{n-1}; Open; end;", *(method(body, name=f'F{k}', head='function', args=': string') for k, body in enumerate(bodies)),
                         methods=' '.join(f'function F{k}: string;' for k in range(n))+' procedure A;'))
        self.assertEqual(tables(r), {chr(65+k)+'_T' for k in range(n)})
        self.assertNotIn('未完整讀取', gaps(r))

    def test_methods_that_share_a_name_and_call_back(self):
        """A is read before those that it calls. It has to be read again when they are known."""
        reset = RESET.replace('  Q.SQL.Clear;', '  if Tag = 1 then A;\n  Q.SQL.Clear;')
        r = build(delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n  Q.Open;\n  Reset(1, 2);\n  Q.SQL.Add('UPDATE EQP_T');\n  Q.SQL.Add('SET A = 1');\n  Q.ExecSQL;", reset, methods=OVERLOADED+'procedure A;'))
        self.assertEqual(set(listed(r)), {LOT, 'UPDATE EQP_T SET A = 1'})

    def test_a_limit_for_long_texts(self):
        """Many alternatives of a long statement. Some are left out, and the card says so."""
        text = "s := 'SELECT * FROM T{0} WHERE A = ''"+'X'*100+"''';"
        pas = '  case i of\n'+'\n'.join(f'    {n}: '+text.format(n) for n in range(20))+'\n  end;\n  '+WITH.format('s')
        pls = '\n'.join(('  ELSIF' if n else '  IF')+f' flag = {n} THEN '+text.format(n) for n in range(20))+'\n  END IF;\n'+EXEC
        for files in (delphi(pas), package(pls)):
            r = limited(files, MAX_SIZE=1500)
            self.assertIn(len(tables(r)), range(8, 13))
            self.assertIn(query6.TOO_MANY, gaps(r))
            self.assertEqual(len(tables(build(files))), 20)

    def test_a_limit_for_one_place(self):
        """Any number of statements can stand on one line of a generated file."""
        run = method('  '+WITH.format('x'), name='Run', args='(x: string)')
        for calls, names in ((["'SELECT * FROM T{}'"]*8, 5), (["'SELECT * FROM T{}'"]*3+["Edit1.Text + 'A{}'"]*5, 3)):
            files = delphi('  '+' '.join(f'Run({x.format(n)});' for n, x in enumerate(calls)), run, methods='procedure Run(x: string); procedure A;')
            r = limited(files, delphi_text, MAX_LISTED=5)
            self.assertEqual((len(nodes(r)), len(tables(r))), (6, names))
            self.assertIn(query6.TOO_MANY, gaps(r))
            self.assertEqual(len(nodes(build(files))), 8)

    def test_a_limit_for_the_work_of_one_method(self):
        """What was read until then stays, also for the method that opens the component. The next method is read as a whole."""
        some = lambda name: ''.join(f"  if i = {n} then {name} := {name} + ' AND {name}{n} = {n}';\n" for n in range(5))
        both = "  Q.SQL.Text := 'SELECT * FROM LOT_T';\n"+some('s')+some('t')
        for step in ('s := s + t;', 'if Found(s + t) then Beep;', 'while Found(s + t) do Beep;', 'with Found(s + t) do Beep;'):
            files = delphi(both+f"  {step}\n  with Q2 do begin SQL.Text := 'SELECT * FROM EQP_T'; Open; end;", method('  Q.Open;', name='B'),
                           method("  with Q2 do begin SQL.Text := 'SELECT * FROM WIP_T'; Open; end;", name='C'), methods='procedure A; procedure B; procedure C;')
            for most, names in ((60, {'LOT_T', 'WIP_T'}), (400, {'LOT_T', 'WIP_T'}), (4000, {'LOT_T', 'WIP_T', 'EQP_T'})):
                with self.subTest(step, most=most):
                    r = limited(files, MAX_WORK=most)
                    self.assertEqual(tables(r), names)
                    self.assertEqual('未完整讀取' in gaps(r), most < 4000)
        pls = "  EXECUTE IMMEDIATE 'SELECT * FROM LOT_T';\n"+''.join(f"  IF flag = {n} THEN s := s || ' AND A{n} = {n}'; END IF;\n" for n in range(5))+"  EXECUTE IMMEDIATE 'SELECT * FROM EQP_T' || s;"
        for most, names in ((60, {'LOT_T'}), (4000, {'LOT_T', 'EQP_T'})):
            r = limited(package(pls), MAX_WORK=most)
            self.assertEqual((tables(r), '未完整讀取' in gaps(r)), (names, most < 4000))

    def test_every_limit_for_the_work_is_announced(self):
        """The limit can be reached in any step, also where branches meet. The other method still finds what was set before."""
        some = ''.join(f"  if i = {n} then s := s + ' AND A{n} = {n}';\n" for n in range(5))
        files = delphi("  Q.SQL.Text := 'SELECT * FROM LOT_T';\n"+some+"  with Q2 do begin SQL.Text := 'SELECT * FROM EQP_T' + s; Open; end;", method('  Q.Open;', name='B'), methods='procedure A; procedure B;')
        before = query6.WORK.done
        self.assertEqual(len(tables(build(files))), 2)
        needed = query6.WORK.done-before
        for most in (*range(5, needed, 7), needed-1, needed):
            with self.subTest(most=most, needed=needed):
                r = limited(files, MAX_WORK=most)
                self.assertEqual(('LOT_T' in tables(r), '未完整讀取' in gaps(r)), (True, most < needed))

    def test_sql_that_nobody_runs(self):
        for value in ("'SELECT * FROM LOT_T'", 'Edit1.Text'):
            r = build(delphi(f'  Q.SQL.Text := {value};'))
            self.assertEqual((listed(r), tables(r)), ([], set()))
            self.assertIn('沒看到執行', gaps(r))

    def test_a_statement_in_the_result(self):
        """Nobody is seen to run what an object holds that is returned. It stays a candidate, and the gap stays as well."""
        text = '''function TF.A: TBatch;
begin
  Result := TBatch.Create;
  Result.SQL.Text := 'SELECT * FROM LOT_T';
end;'''
        for rules, texts in (((), [LOT]), (RULES, [])):
            r = build({'uLot.pas': unit(text, 'function A: TBatch;')}, rules)
            self.assertEqual(listed(r), texts)
            self.assertIn('沒看到執行', gaps(r))

    def test_a_part_that_a_reviewed_pattern_finds(self):
        """The initialization part of a unit has no head like a method."""
        text = "initialization\n  Start('LOT_T');\n"
        rule = dict(id='START', spec=pp_engine.derive('Delphi', text))
        files = {'uLot.pas': unit(method("  with Q do begin SQL.Text := 'SELECT * FROM LOT_T'; Open; end;")).replace('end.\n', text+'end.\n')}
        r = build(files, extensions=[rule], preprocess=True)
        self.assertTrue(r['extension_hits'])
        self.assertEqual((listed(r), tables(r)), ([LOT], {'LOT_T'}))

    def test_a_reason_is_given_once(self):
        """Every unknown path has a card. The list of gaps names the place and the reason once."""
        r = build(delphi("  if i = 1 then Q.SQL.Add('AND A = 1');\n  if i = 2 then Q.SQL.Add('AND B = 1');\n  Q.Open;"))
        self.assertEqual(len(listed(r)), 4)
        found = Counter(tuple(g.values()) for g in r['gap'])
        self.assertEqual(max(found.values()), 1)

    def test_an_error_keeps_the_text_that_can_be_read(self):
        """_('..') may also give a translation that nobody knows."""
        for text, name in (("_('Lot is on hold')", 'Lot is on hold'), ("Edit1.Text + ': lot is on hold'", '⟨?⟩: lot is on hold')):
            r = build(delphi(f'  if i = 1 then raise Exception.Create({text});'+"\n  with Q do begin SQL.Text := 'SELECT * FROM LOT_T'; Open; end;",
                             "function _(const x: string): string;\nbegin\n  if Lang <> '' then Result := Dictionary.Find(x) else Result := x;\nend;\n"))
            self.assertEqual([c['name'] for c in r['cards'] if c['type'] == 'ERROR'], [name])

    def test_no_marker_reaches_the_reader(self):
        r = build({**delphi("  if i = 1 then Q.SQL.Add('AND A = ' + Edit1.Text);\n  with Q do Open;"), **package("  s := 'SELECT * FROM ' || input_sql;\n"+EXEC)})
        self.assertNotIn('__CC_', str(r['knowledge']))
        self.assertNotIn('\x02', str(r['knowledge']))
        for text in ("SELECT B FROM LOT_T, EQP_T WHERE COL' || input_sql || ' = 1", "INSERT INTO LOT_T (A, B) VALUES (' || input_sql || ', X' || input_sql || ')"):
            r = build(package("  s := '"+text+"';\n"+EXEC))
            self.assertEqual(len(nodes(r)), 1)
            self.assertNotIn('__CC_', str(r['knowledge']))


class Damaged(unittest.TestCase):
    """A file that nobody can compile stops nothing. Every word is the last one once, is missing once and stands there twice."""
    UNIT = '''unit uFile;
interface
uses Classes, uBase;
type
  TF = class(TForm)
    Q: TQuery;
    procedure A(x: string = 'LOT_T'); overload;
    function B: string;
    procedure Put(D: TQuery; var x: string);
  end;
const T_LOT = 'LOT_T';
  NAMES: array[0..1] of string = ('LOT_T', 'EQP_T');
var
  F: TF;
  GName, GTable: string;
implementation
{$R *.dfm}
var Total: Integer = 1;
procedure TF.A(x: string);
var s: string; i: Integer; L: TStringList;
  procedure Send(const y: string);
  begin
    with Q do begin SQL.Text := y; Open; end;
  end;
begin
  L := TStringList.Create;
  try
    {$IFDEF X}s := 'EQP_T';{$ELSE}s := T_LOT;{$ENDIF}
    for i := 0 to 3 do begin
      case i of 0, 1: Beep; 2: Break; else Continue; end;
      Send(Format('SELECT * FROM %s WHERE A = %d', [s, i]));
    end;
    repeat L.Add('SELECT * FROM ' + B); until i > 3;
    while i < 3 do Q.SQL[i] := StringReplace(L[0], NAMES[i], s, [rfReplaceAll, rfIgnoreCase]);
    if x = '' then Exit else raise Exception.Create('no lot');
  finally
    L.Free;
  end;
  again:
  try
    s := 'LOT_T'; Check;
    Each(procedure(y: string) var z: string; begin z := y; Send(z); end, 1);
    goto done;
  except
    on E: EDatabaseError do Send('SELECT * FROM ' + s);
    on Exception do begin s := ''; goto again; end;
    else raise;
  end;
  done: Q.Open;
  Put(Q, s);
end;
function TF.B: string;
begin
  Result := 'LOT_T';
end;
procedure TF.Put(D: TQuery; var x: string);
begin
  D.SQL.Text := x; x := '';
end;
end.
'''
    PACKAGE = '''CREATE OR REPLACE PACKAGE BODY PKG IS
  g_sql VARCHAR2(4000);
  CURSOR c_lot IS SELECT LOT_ID FROM LOT_T;
  PROCEDURE Build(p_sql IN OUT VARCHAR2) IS
  BEGIN
    p_sql := p_sql || ' WHERE A = 1';
  END;
  FUNCTION F(x NUMBER) RETURN VARCHAR2 IS
    s VARCHAR2(200) := 'LOT_T';
    PROCEDURE Inner IS BEGIN NULL; END;
  BEGIN
    $IF $$fab_a $THEN s := 'EQP_T'; $ELSE s := 'WIP_T'; $END
    FOR r IN (SELECT * FROM WIP_T) LOOP
      CASE x WHEN 1 THEN s := s || q'[x]'; ELSE EXIT; END CASE;
    END LOOP;
    IF x = 1 THEN Build(s); ELSIF x = 2 THEN RETURN s; END IF;
    <<outer_>>
    WHILE F(x) = 'A' LOOP
      DECLARE s VARCHAR2(9) := 'X'; BEGIN EXIT outer_ WHEN x = 3; CONTINUE outer_ WHEN x = 4; GOTO done; EXCEPTION WHEN NO_DATA_FOUND THEN s := 'Y'; END;
    END LOOP outer_;
    <<done>>
    EXECUTE IMMEDIATE 'SELECT COUNT(*) FROM ' || s INTO g_sql USING x;
    OPEN c_lot; CLOSE c_lot;
    RETURN s;
  EXCEPTION WHEN OTHERS THEN RAISE;
  END F;
END PKG;
/
'''
    FORM = '''object F: TF
  Left = 10
  OnCreate = FormCreate
  object Q: TQuery
    Active = True
    SQL.Strings = (
      'SELECT * FROM LOT_T' +
      ' WHERE A = 1'
      #39'X'#39)
    Params = <
      item
        Name = 'A'
      end>
    Data = {
      0102}
  end
  object C: TADODataSet
    CommandText = 'GET_LOT'
    CommandType = cmdUnknown
    TableName = 'LOT_T'
  end
  inherited G: TGroupBox
    Caption = #39'x'#39
  end
end
'''

    MORE = ('begin', 'end;', 'try', 'except', 'finally', 'goto done;', 'done:', 'procedure begin', 'procedure begin end', 'case x of', 'LOOP', 'EXCEPTION WHEN OTHERS THEN',
            'END LOOP;', '<<done>>', 'DECLARE', 'EXIT done WHEN x;', '{$IFDEF Y}', '{$ENDIF}', '$IF y $THEN', '$END', '(', ')', '[', ']', "'", ',', '/*', '(*', '{')

    def test_every_word(self):
        for name, text in (('uFile.pas', self.UNIT), ('PKG.pkb', self.PACKAGE), ('uFile.dfm', self.FORM)):
            whole = {name: text, 'uFile.pas': self.UNIT}
            self.assertIn('LOT_T', tables(build(whole)))
            files = {}
            for n, m in enumerate(re.finditer(r"'(?:''|[^'\n])*'|\w+|:=|\S", text)):
                (a, b), word = m.span(), m[0][0].isalnum() or m[0][0] == "'"
                more = ' '.join((text[:a], self.MORE[n % len(self.MORE)], text[a:]))
                for kind, damaged in (('Cut', text[:a]), ('Gone', text[:a]+text[b:]), ('Twice', text[:b]+' '+text[a:]), ('More', more))[slice(n % 2, None, 2) if word else slice(None)]:
                    files[f'{kind}{n}'+name[-4:]] = damaged.replace('uFile', f'{kind}{n}', 1)
            with self.subTest(name):
                build(files)

    def test_a_file_of_a_few_words(self):
        for name, text in (('uFile.pas', self.UNIT), ('PKG.pkb', self.PACKAGE), ('uFile.dfm', self.FORM)):
            for _, m in zip(range(12), re.finditer(r'\w+|\S', text)):
                with self.subTest(name, text=text[:m.end()]):
                    build({name: text[:m.end()]})

    def test_arguments_and_brackets_that_are_missing(self):
        put = method("  D.SQL.Text := x; x := '';", name='Put', args='(D: TQuery; var x: string)')
        for call in ('Put(, s);', 'Put(Q, , s);', 'Put(,);', 'Self.Put(, s);', "(s] := 'x';", "Q.SQL(1] := 'x';", "L(1] := 'x';", "s[1)] := 'x';", "s] := 'x';", "[s] := 'x';"):
            with self.subTest(call):
                r = build(delphi("  "+call+"\n  Q.SQL.Text := 'SELECT * FROM LOT_T'; Q.Open;", put, methods='procedure Put(D: TQuery; var x: string); procedure A;'))
                self.assertIn(LOT, listed(r))

    def test_code_in_a_constant(self):
        """No compiler accepts it. The rest of the unit is read all the same."""
        for value in ("('LOT_T', procedure begin end)", "['LOT_T', , x]", "('LOT_T' + [, procedure begin x; end])", 'procedure begin end', '[,]', '()'):
            for name, use in (('NAMES: array[0..1] of string', 'NAMES[i]'), ('NAMES', 'NAMES')):
                with self.subTest(value, name=name):
                    body = method(f"  Q.SQL.Text := 'SELECT * FROM LOT_T'; Q.Open;\n  Q2.SQL.Text := 'SELECT * FROM ' + {use}; Q2.Open;")
                    self.assertIn(LOT, listed(build({'uLot.pas': unit(body, 'procedure A; Q2: TQuery;', head=f'const {name} = {value};')})))

    def test_an_empty_place_in_a_set(self):
        for given in ('[, rfIgnoreCase]', '[rfReplaceAll, , rfIgnoreCase]', '[,]', '[]'):
            with self.subTest(given):
                self.assertEqual(listed(build(delphi(f"  s := StringReplace('SELECT * FROM LOT#T', '#', '_', {given});\n  Q.SQL.Text := s; Q.Open;"))), [LOT])


if __name__ == '__main__':
    unittest.main()

"""Random programs, run by a small interpreter for every choice, against the statements that the cards list.

Every text that a run sends has to be listed where it is sent, with an unknown mark for what only the run
knows. A text that is listed without such a mark has to come from a run. The seeds are fixed, so that a
failure can be repeated: python3 -m unittest test_sql_random
"""
import collections
import contextlib
import itertools
import math
import os
import random
import re
import unittest
import unittest.mock

import query6
from test_legacy_sql import build, unit

ROUNDS = int(os.environ.get('CODECARDS_RANDOM', '120'))        # programs of each kind
UNKNOWN = '⟨?⟩'


class Dice:
    """Only random() gives the same numbers in every version of Python."""
    def __init__(self, seed):
        self.next = random.Random(seed).random

    def chance(self, part):
        return self.next() < part

    def one(self, items):
        return items[int(self.next()*len(items))]

    def many(self, a, b):
        return range(a+int(self.next()*(b-a+1)))


class Leave(Exception):
    """EXIT, RETURN, BREAK, CONTINUE, GOTO and an error: anything that skips the statements behind it."""


class Text(str):
    """A text, and the statements that have added something to it. One that did so twice is what a loop repeats."""
    grown = ()

    def __add__(self, other):
        return made(str(self)+str(other), self, other)


def made(text, *parts):
    text = Text(text)
    text.grown = tuple(x for part in parts for x in getattr(part, 'grown', ()))
    return text


def repeats(text, mixed=False):
    """Did a loop add the same thing twice, or an event that comes before this run? MIXED: or two calls, when a function is applied to the field."""
    if mixed and len({step for *_, step in text.grown}) < len(text.grown):
        return True
    before = {step for *calls, step in text.grown if calls == ['event']}
    return len(set(text.grown)) < len(text.grown) or any(calls != ['event'] and step in before for *calls, step in text.grown)


def earlier(text):
    """What an earlier run has left in a field."""
    old, text = getattr(text, 'grown', ()), Text(text)
    text.grown = tuple(('event', step) for *_, step in old)
    return text


def reads(x, *what):
    """Does this expression read the variable (GET, NAME), or something that is TYPED?"""
    return x[:len(what)] == what or any(isinstance(part, tuple) and reads(part, *what) for part in x)


def flat(text):
    return ' '.join(text.split())


def matches(row, text):
    """Could the listed text be this one? An unknown mark stands for anything."""
    return re.fullmatch('.*'.join(re.escape(x.strip()) for x in row.split(UNKNOWN)), flat(text), re.I | re.S)


# ---------------------------------------------------------------- texts that go through branches and helpers
PIECES = ['SELECT * FROM LOT_T', 'SELECT * FROM EQP_T', 'SELECT A FROM ', ' JOIN TOOL_T ON 1 = 1', ' WHERE A = 1', ' WHERE B = 2', ' ORDER BY A',
          'STEP_T', 'LOT_T', ' UNION SELECT * FROM TOOL_T', '', 'COMMIT', 'DROP TABLE TOOL_T']
SWAPS = [('LOT_T', 'WIP_T'), ('_T', '_X'), (' WHERE ', ' WHERE 1 = 1 AND '), ('A', 'C'), ('SELECT * FROM EQP_T', 'SELECT * FROM LOT_T')]
COMPLETE = re.compile(r'\s*(?:SELECT\b(?!.*\bFROM\s*(?:\Z|WHERE|UNION|ORDER|JOIN)).*\bFROM\s+\w|(?:COMMIT|DROP TABLE \w+)\s*\Z)', re.S | re.I)      # a table after every FROM, or a command
HELPERS = {'pas': {'AddTo': ('procedure TF.AddTo(var x: string; y: string);', '', ['x', 'y']),
                   'Make': ('function TF.Make(y: string): string;', "Result := '';", ['y', 'Result']),
                   'Pick': ('procedure TF.Pick(var x, y: string);', '', ['x', 'y']),
                   'Fill': ('procedure TF.Fill;', '', ['FSQL']),
                   'Near': ('procedure Near(y: string);', '', ['s', 't', 'w', 'FSQL', 'y'])},         # stands inside A and shares its variables
           'pls': {'AddTo': ('PROCEDURE AddTo(x IN OUT VARCHAR2, y VARCHAR2) IS', '', ['x', 'y']),
                   'Pick': ('PROCEDURE Pick(x IN OUT VARCHAR2, y IN OUT VARCHAR2) IS', '', ['x', 'y']),
                   'Fill': ('PROCEDURE Fill IS', '', ['FSQL']),
                   'Near': ('PROCEDURE Near(y VARCHAR2) IS', '', ['s', 't', 'w', 'FSQL'])}}


class Program:
    """A random program in Delphi or PL/SQL, kept as a tree that the interpreter can walk."""
    def __init__(self, dice, language):
        self.dice, self.pas, self.lines = dice, language == 'pas', []
        self.tests = self.loops = self.cases = self.tries = self.typed = self.sends = self.calls = 0
        self.mixed, self.left, self.final, self.inside, self.hidden, self.handlers = set(), {''}, False, 0, set(), []
        self.bodies, self.helpers = {}, [x for x in HELPERS[language] if dice.chance(.4)]
        texts = {}
        for name in self.helpers:
            texts[name], self.bodies[name] = self.block(HELPERS[language][name][2], 1, (), name)
        text, body = self.block(['s', 't', 'w', 'FSQL'], 0, (), 'A')
        for _ in dice.many(0, 2):
            more = self.block(['s', 't', 'w', 'FSQL'], 0, (), 'A')
            text, body = text+' '+more[0], body+more[1]
        if 'Near' in texts and 'Near(' not in text:
            del texts['Near'], self.bodies['Near']      # nobody would run it
        last = self.send(('s', ('get', 's')))
        texts['A'], self.bodies['A'] = text+(' done: ' if self.pas else ' <<done>> ')+last[0], [('goto', body), last[1]]
        self.kept = dice.chance(.3)         # A goes on with what an earlier call has left in the field
        reset = '' if self.kept else "FSQL := '';"
        heads = dict(HELPERS[language], A=('procedure TF.A;', 'L := TStringList.Create; '+reset, []) if self.pas else (
            'PROCEDURE A(n NUMBER, k1 NUMBER, p1 VARCHAR2, p2 VARCHAR2) IS s VARCHAR2(4000); t VARCHAR2(4000); w VARCHAR2(4000);', reset, []))
        order = [x for x in (sorted(texts, key=lambda x: dice.next()) if self.pas else texts) if x != 'Near']       # PL/SQL declares a routine before its use
        own = 'var s, t, w: string; i1, i2: Integer; L: TStringList;' if self.pas else ''
        whole = lambda x, inner='': f'{heads[x][0]}{own*(x != "Near")}\n{inner}{"begin" if self.pas else "BEGIN"}\n{heads[x][1]}\n{texts[x]}\n{"end" if self.pas else "END"};'
        code = '\n'.join(whole(x, whole('Near')+'\n' if x == 'A' and 'Near' in texts else '') for x in order)
        self.code = unit(code, ' '.join(heads[x][0].replace('TF.', '') for x in order)+' FSQL: string; '+', '.join(f'Q{n+1}' for n in range(self.sends))+': TQuery;') if self.pas else \
            f'CREATE OR REPLACE PACKAGE BODY PKG IS\n  FSQL VARCHAR2(4000);\n{code}\nEND;\n/\n'
        rows = self.code.split('\n')
        self.place = {int(m[1]): i for i, row in enumerate(rows, 1) for m in re.finditer(r'(?:{|/\*)(\d+)', row)}
        first = next(i for i, row in enumerate(rows, 1) if row.startswith(heads['A'][0]))
        stop = next((i for i, row in enumerate(rows, 1) if i > first and row.startswith(('procedure TF', 'function TF') if self.pas else 'END;\n/')), len(rows))
        self.own = range(first, stop+(not self.pas))          # the rows of A

    # source text and tree of one part. LOOP: the loops around it
    def block(self, names, depth, loop, where):
        parts = [self.statement(names, depth, loop, where) for _ in self.dice.many(1, 3)]
        return ' '.join(x for x, _ in parts), [x for _, x in parts]

    def expression(self, names, depth=0):
        part = self.dice.next()
        if part < .5:
            text = self.dice.one(PIECES)
            return "'"+text+"'", ('text', text)
        if part < .72:
            name = self.dice.one(names)
            return name, ('get', name)
        if part < .92 and depth < 2:
            (a, x), (b, y) = self.expression(names, depth+1), self.expression(names, depth+1)
            return a+(' + ' if self.pas else ' || ')+b, ('join', x, y)
        if part < .97 or self.typed > 1:
            a, x = self.expression(names, depth+1)
            name = self.dice.one(['UPPER', 'TRIM', 'REPLACE'])
            if name != 'UPPER' and re.search(r'\b(?:[stwxy]|FSQL)\b', a):
                self.mixed.add(self.where)
            if name == 'REPLACE':
                old, new = self.dice.one(SWAPS)
                once = self.pas and self.dice.chance(.5)
                return (f"StringReplace({a}, '{old}', '{new}', [{'' if once else 'rfReplaceAll'}])" if self.pas else f"REPLACE({a}, '{old}', '{new}')"), (name, x, old, new, once)
            return ('UpperCase' if self.pas and name == 'UPPER' else name)+'('+a+')', (name, x)
        self.typed += 1
        return (f'Edit{self.typed}.Text' if self.pas else f'p{self.typed}'), ('typed', self.typed)

    def mention(self, names, name):
        """A statement with this variable in it."""
        a, x = self.expression(names, 1)
        return f"'SELECT * FROM LOT_T' {'+' if self.pas else '||'} {name} {'+' if self.pas else '||'} "+a, ('join', ('join', ('text', 'SELECT * FROM LOT_T'), ('get', name)), x)

    def test(self):
        self.tests += 1
        return (f'C{self.tests}' if self.pas else f'c{self.tests} = 1'), self.tests

    def send(self, value):
        self.sends += 1
        n = self.sends
        text = f'/*{n}*/ EXECUTE IMMEDIATE {value[0]};' if not self.pas else f'{{{n}}} Q{n}.SQL.Text := {value[0]}; Q{n}.Open;' if self.dice.chance(.4) else (      # the other reader knows some of these
            f'{{{n}}} with Q{n} do begin SQL.Text := {value[0]}; Open; end;')
        return f'\n{text}\n', ('send', n, value[1])

    def statement(self, names, depth, loop, where):
        part, dice, self.where = self.dice.next(), self.dice, where
        inner = lambda loop=loop: self.block(names, depth+1, loop, where)
        if self.inside and dice.chance(.12):
            if dice.chance(.6) or self.tests > 3:
                return ('Check;' if self.pas else 'check_it;'), ('call', '', '', ('text', ''))
            test, n = self.test()
            return (f"if {test} then raise Exception.Create('x');" if self.pas else f"IF {test} THEN RAISE NO_DATA_FOUND; END IF;"), ('if', n, [('error',)], [])
        if part < .18 and depth < 3 or .90 < part < .95 and self.calls > 3:
            return self.send(self.expression(names))
        if part < .40 and depth < 3 and self.tests < 6:
            (test, n), (a, x) = self.test(), inner()
            b, y = inner() if dice.chance(.5) else ('', [])
            text = f'if {test} then begin {a} end'+f' else begin {b} end'*bool(y)+';' if self.pas else f'IF {test} THEN {a} '+f'ELSE {b} '*bool(y)+'END IF;'
            return text, ('if', n, x, y)
        if part < .44 and depth < 3 and not self.cases:
            self.cases = 1
            (a, x), (b, y), (c, z) = inner(), inner(), inner() if dice.chance(.7) else ('', None)
            c = '' if z is None else ('else ' if self.pas else 'ELSE ')+c
            return (f'case k1 of 0: begin {a} end; 1: begin {b} end; {c} end;' if self.pas else f'CASE k1 WHEN 0 THEN {a} WHEN 1 THEN {b} {c} END CASE;'), ('case', [x, y, z])
        if part < .54 and depth < 3 and self.tries < 2:
            self.tries += 1
            self.inside += 1
            a, x = inner()
            self.inside -= 1
            n = dice.one(range(len(x)+1))       # something in it can fail
            a, x = (f'Check; {a}' if n else f'{a} Check;') if self.pas else (f'check_it; {a}' if n else f'{a} check_it;'), [('call', '', '', ('text', ''))]*bool(n)+x+[('call', '', '', ('text', ''))]*(not n)
            if self.pas and dice.chance(.4):        # nothing leaves a FINALLY part early
                outer, self.final = self.final, True
                b, y = inner()
                self.final = outer
                return f'try {a} finally {b} end;', ('finally', x, y)
            (b, y), n = inner(), len(self.handlers)
            if dice.chance(.5):
                return (f'try {a} except {b} end;' if self.pas else f'BEGIN {a} EXCEPTION WHEN OTHERS THEN {b} END;'), ('try', n, x, y, y)
            self.handlers.append(n)         # one for some errors, and perhaps one for the others
            c, z = inner() if dice.chance(.7) else ('', None)
            others = ('' if z is None else f'on E: Exception do begin {c} end;' if dice.chance(.5) else f'else {c}') if self.pas else '' if z is None else f'WHEN OTHERS THEN {c}'
            return (f'try {a} except on E: EDatabaseError do begin {b} end; {others} end;' if self.pas else f'BEGIN {a} EXCEPTION WHEN NO_DATA_FOUND THEN {b} {others} END;'), ('try', n, x, y, z)
        if part < .60 and depth < 3 and self.loops < 2:
            self.loops += 1
            n, (a, x) = self.loops, inner((*loop, self.loops))
            if dice.chance(.5):         # what is sent in front is another text in the next round
                name = dice.one(names)
                (b, y), (c, z) = self.send(self.mention(names, name)), self.expression(names)
                a, x = f'{b} {a} {name} := {c};', [y, *x, ('set', name, z)]
            return (f'for i{n} := 0 to n do begin {a} end;' if self.pas else f'<<l{n}>> FOR i{n} IN 0..n LOOP {a} END LOOP;'), ('loop', n, x)
        if part < .66 and self.tests < 6 and (loop or where != 'Make') and not self.final:
            test, n = self.test()
            if where == 'A' and dice.chance(.2) and not (self.pas and self.inside):
                return (f'if {test} then goto done;' if self.pas else f'IF {test} THEN GOTO done; END IF;'), ('if', n, [('goto',)], [])
            if loop:
                word, to = dice.one(['Break', 'Break', 'Continue']), loop[-1] if self.pas else dice.one(loop)
                label = f' l{to}'*(to != loop[-1] or dice.chance(.3))
                return (f'if {test} then {word};' if self.pas else f'{"EXIT" if word == "Break" else word}{label} WHEN {test};'), ('if', n, [(word.lower(), to)], [])
            return (f'if {test} then Exit;' if self.pas else f'IF {test} THEN RETURN; END IF;'), ('if', n, [('exit',)], [])
        if part < .70 and depth < 3 and self.tests < 5 and where == 'A' and not self.final:
            if self.pas:            # a method without a name, which runs or not
                self.tests += 1
                n, outer, self.inside = self.tests, self.inside, 0
                a, x = inner(())
                self.inside = outer
                return f'Each(procedure begin {a} end);', ('each', n, x)
            name = dice.one([x for x in names if x != 'FSQL' and x not in self.hidden] or ['s'])
            (a, x), outer = self.expression([x for x in names if x != name]), self.hidden
            self.hidden = outer | {name}
            b, y = inner()
            self.hidden = outer
            return f'DECLARE {name} VARCHAR2(4000) := {a}; BEGIN {b} END;', ('own', name, x, y)
        if part < .74 and self.pas and where == 'A':
            (a, x), name = self.expression(names), dice.one(names)
            return dice.one([(f'L.Add({a});', ('add', x)), (f'L.Text := {a};', ('fill', x)), ('L.Clear;', ('fill', ('text', ''))), (f'{name} := L.Text;', ('set', name, ('get', 'L')))])
        if part > .82 and where == 'A' and self.helpers and self.calls < 4:
            self.calls += 1
            helper, name, (a, x) = dice.one([x for x in self.helpers if x != 'Near' or not self.hidden] or ['']), dice.one(names), self.expression(names)
            if not helper:
                return ('Check;' if self.pas else 'check_it;'), ('call', '', '', ('text', ''))
            if helper == 'Pick':        # sets two variables together
                other = dice.one([x for x in names if x != name])
                return f'Pick({name}, {other});', ('call', helper, name, ('get', other))
            return {'AddTo': f'AddTo({name}, {a});', 'Make': f'{name} := Make({a});', 'Fill': 'Fill;', 'Near': f'Near({a});'}[helper], ('call', helper, name, x)
        name, (a, x) = dice.one(names), self.expression(names)
        return f'{name} := {a};', ('set', name, x)

    # the interpreter. CHOICE decides every test, round and arm
    def value(self, x, held):
        kind = x[0]
        if kind in ('text', 'get', 'typed'):
            return Text(x[1]) if kind == 'text' else held[x[1]] if kind == 'get' else Text(f'~{x[1]}~')
        if kind == 'join':
            return self.value(x[1], held)+self.value(x[2], held)
        text = self.value(x[1], held)
        return made(text.upper() if kind == 'UPPER' else text.replace(x[2], x[3], 1 if x[4] else -1) if kind == 'REPLACE' else
                    text.strip(' \n' if self.pas else ' '), text)        # Delphi removes line breaks as well

    def grow(self, text, step):
        """This statement adds to a text. The same one in another call is another one."""
        text = made(text, text)
        text.grown += (*self.path, id(step)),
        return text

    def fails(self, choice, sure=True):
        """An error can come up here, if anybody would notice. SURE: the statement calls something, so that every card has to know it."""
        if self.watched:
            self.chances += 1
            if choice('error' if sure else 'property', self.chances, 6) == 1:
                raise Leave('error')

    def run(self, body, held, choice, sent):
        for step in body:
            kind, *x = step
            if kind == 'set':
                text, more, typed = self.value(x[1], held), reads(x[1], 'get', x[0]), self.pas and reads(x[1], 'typed')
                if typed and not more:
                    self.fails(choice, False)
                held[x[0]] = self.grow(text, step) if more else text
                if typed and more:      # a text that is still being put together is not listed
                    self.fails(choice, False)
            elif kind == 'send':
                sent.add((x[0], self.value(x[1], held)))
                self.fails(choice)
            elif kind in ('if', 'each'):
                self.fails(choice)      # the test is a function, and so is what gets a method without a name
                if kind == 'if':
                    self.run(x[1] if choice('if', x[0], 2) else x[2], held, choice, sent)
                    continue
                try:
                    self.run(x[1] if choice('if', x[0], 2) else [], held, choice, sent)
                except Leave as leave:
                    if leave.args != ('exit',):
                        raise
                self.fails(choice)
            elif kind == 'case':
                if self.pas:
                    self.fails(choice)
                part = x[0][choice('case', 0, 3)]
                if part is None and not self.pas:       # CASE_NOT_FOUND
                    raise Leave('error')
                self.run(part or [], held, choice, sent)
            elif kind in ('try', 'finally'):
                self.watched += 1
                left = ()
                try:
                    self.run(x[kind == 'try'], held, choice, sent)
                except Leave as leave:
                    left = leave.args
                self.watched -= 1
                if kind == 'finally' and left != ('halt',):
                    self.run(x[1], held, choice, sent)
                elif left == ('error',):
                    handler = x[2+choice('handler', x[0], 2)] if x[0] in self.handlers else x[2]
                    if handler is not None:
                        left = ()
                        self.run(handler, held, choice, sent)
                if left:
                    raise Leave(*left)
            elif kind == 'loop':
                if self.pas:
                    self.fails(choice)
                for _ in range(choice('loop', x[0], 3)):
                    try:
                        self.run(x[1], held, choice, sent)
                    except Leave as leave:
                        if leave.args == ('break', x[0]):
                            break
                        if leave.args != ('continue', x[0]):
                            raise
            elif kind == 'own':
                name, value, inner = x
                saved, value = held[name], self.value(value, held)
                try:
                    held[name] = value
                    self.run(inner, held, choice, sent)
                finally:
                    held[name] = saved
            elif kind == 'goto' and x:          # what stands in front of the label
                try:
                    self.run(x[0], held, choice, sent)
                except Leave as leave:
                    if leave.args != ('goto',):
                        raise
            elif kind in ('break', 'continue', 'exit', 'goto', 'error'):
                raise Leave(*step)
            elif kind in ('add', 'fill'):
                text = self.value(x[0], held)
                line = made(text+'\n', text) if text or kind == 'add' else Text()
                held['L'] = self.grow(held['L']+line, step) if kind == 'add' else line
                if self.pas and reads(x[0], 'typed'):
                    self.fails(choice, False)
            elif kind == 'call' and not x[0]:       # a routine of somebody else
                self.fails(choice)
            elif kind == 'call':
                helper, name, value = x
                near = helper == 'Near' and self.pas        # it is read as a part of the method around it
                if helper != 'Near':
                    self.left.add(held['FSQL'])     # other methods can see the field from here on
                inside = held if helper == 'Near' else dict(dict.fromkeys(['s', 't', 'w', 'Result', 'L'], Text()), x=held[name], FSQL=held['FSQL'])
                inside['y'] = self.value(value, held)
                if not near:
                    self.fails(choice)
                watched, self.watched = self.watched, self.watched if near else 0       # what another method has set before it fails is not known
                self.path.append(id(step))
                try:
                    self.run(self.bodies[helper], inside, choice, sent)
                except Leave as leave:
                    if leave.args != ('exit',):
                        raise Leave(*(leave.args if near else ('halt',)))
                finally:
                    self.watched = watched
                    self.path.pop()
                held['FSQL'] = inside['FSQL']
                if helper == 'Make':        # the call can fail after it has set the field. What it returns is only stored later
                    self.fails(choice)
                if helper not in ('Fill', 'Near'):
                    text = inside['Result' if helper == 'Make' else 'x']
                    held[name] = self.grow(text, step) if helper == 'Make' and reads(value, 'get', name) else text
                if helper == 'Pick':
                    held[value[1]] = inside['y']
                if not near and helper != 'Make':
                    self.fails(choice)

    def sent(self, choice, before=''):
        """What one run sends, and where. The field keeps its text for the next one."""
        found = set()
        for name in ['Fill']*('Fill' in self.helpers)+['A']:        # an event can call Fill as well
            self.path, self.watched, self.chances = ['event']*(name == 'Fill'), 0, 0
            held = dict(dict.fromkeys(['s', 't', 'w', 'L'], Text()), FSQL=earlier(before))
            left = ()
            try:
                self.run(self.bodies[name], held, choice, found)
            except Leave as leave:
                left = leave.args
            self.left |= {held['FSQL']} if left in ((), ('exit',)) else set()       # what an error leaves in the field is not known
        return found

    def runs(self):
        """Combinations of choices, with at most one round of a loop. A second one adds to a text what a card does not repeat."""
        names = [*(('if', n) for n in range(1, self.tests+1)), *(('loop', n) for n in range(1, self.loops+1)), *[('case', 0)]*self.cases, *(('handler', n) for n in self.handlers), *[('error', 0)]*bool(self.tries)]
        sizes = [{'case': 3, 'error': 9}.get(kind, 2) for kind, _ in names]
        many, dice, self.left = math.prod(sizes) > 600, Dice(1), {''}
        for before in ('',)*(1+self.kept):
            for before in sorted(self.left, key=len)[:4]:
                for made in ((int(dice.next()*size) for size in sizes) for _ in range(600)) if many else itertools.product(*map(range, sizes)):
                    chosen = dict(zip(names, made))
                    # At most one error, at one of the first statements that can bring it up.
                    yield from self.sent(lambda kind, n, size: chosen[kind, n] if kind not in ('error', 'property') else kind == 'error' and chosen['error', 0] == n, before)


    # the same for all runs at once: every state that a part can leave behind, when each test comes out in every way at any time
    NAMES = 's', 't', 'w', 'FSQL', 'L', 'x', 'y', 'Result'

    def reach(self, body, states, out):
        """OUT holds the states that skip the rest of the part, by the reason."""
        value = lambda x, state: str(self.value(x, dict(zip(self.NAMES, state))))
        put = lambda state, **new: tuple(new.get(name, old) for name, old in zip(self.NAMES, state))
        get = lambda state, name: state[self.NAMES.index(name)]
        for step in body:
            kind, *x = step
            if sum(len(text) for state in states for text in state) > 2000000:
                raise OverflowError
            before, near, after = states, kind == 'call' and x[0] == 'Near', set()
            if kind in ('set', 'add', 'fill'):
                line = lambda state: value(x[0], state)+'\n'*(kind == 'add' or value(x[0], state) != '')
                states = {put(state, **{x[0]: value(x[1], state)} if kind == 'set' else dict(L=get(state, 'L')*(kind == 'add')+line(state))) for state in states}
                if self.pas and reads(x[-1], 'typed'):
                    out['error', ] |= before
                continue
            if kind in ('send', 'if', 'each') or kind in ('case', 'loop') and self.pas or kind == 'call' and not (near and self.pas):
                out['error', ] |= states
            if kind == 'send':
                self.found |= {(x[0], value(x[1], state)) for state in states}
            elif kind == 'if':
                states = self.reach(x[1], states, out) | self.reach(x[2], states, out)
            elif kind == 'case':
                if None in x[0] and not self.pas:
                    out['error', ] |= states
                states = set().union(*(self.reach(part or [], states, out) for part in x[0] if part is not None or self.pas))
            elif kind == 'each' or near:
                inner = collections.defaultdict(set)
                start = states if kind == 'each' else {put(state, y=value(x[2], state)) for state in states}
                after = self.reach(x[1] if kind == 'each' else self.bodies['Near'], start, inner) | inner.pop(('exit', ), set())
                states = after | (states if kind == 'each' else set())
                for reason, some in inner.items():
                    out[reason] |= some if kind == 'each' or self.pas else set()
            elif kind == 'call' and x[0]:
                helper, name, more = x
                self.fields |= {get(state, 'FSQL') for state in states}
                for state in states:
                    key = helper, get(state, name), value(more, state), get(state, 'FSQL')
                    if key not in self.known:
                        inner = collections.defaultdict(set)
                        given = ('',)*3+(key[3], '', key[1], key[2], '')
                        self.known[key] = self.reach(self.bodies[helper], {given}, inner) | inner['exit', ]
                    for end in self.known[key]:
                        new = dict(FSQL=get(end, 'FSQL'))
                        out['error', ] |= {put(state, **new)} if helper == 'Make' else set()
                        if helper != 'Fill':
                            new[name] = get(end, 'Result' if helper == 'Make' else 'x')
                        if helper == 'Pick':
                            new[more[1]] = get(end, 'y')
                        after.add(put(state, **new))
                states = after
            elif kind == 'loop':
                start = states
                for _ in range(self.rounds):
                    inner = collections.defaultdict(set)
                    more = self.reach(x[1], start, inner) | inner.pop(('continue', x[0]), set())
                    after |= more | inner.pop(('break', x[0]), set())
                    for reason, some in inner.items():
                        out[reason] |= some
                    start = more-states
                    states = states | more
                states = states | after
            elif kind in ('try', 'finally'):
                inner = collections.defaultdict(set)
                after = self.reach(x[kind == 'try'], states, inner)
                if kind == 'finally':
                    states = self.reach(x[1], after, out)
                    for reason, some in inner.items():
                        out[reason] |= self.reach(x[1], some, out)
                    continue
                failed, states = inner.pop(('error', ), set()), after
                for handler in x[2:] if x[0] in self.handlers else x[2:3]:
                    if handler is None:
                        out['error', ] |= failed
                    else:
                        states = states | self.reach(handler, failed, out)
                for reason, some in inner.items():
                    out[reason] |= some
            elif kind == 'own':
                name, first, inside = x
                for saved in {get(state, name) for state in states}:
                    inner = collections.defaultdict(set)
                    after |= {put(state, **{name: saved}) for state in self.reach(inside, {put(state, **{name: value(first, state)}) for state in states if get(state, name) == saved}, inner)}
                    for reason, some in inner.items():
                        out[reason] |= {put(state, **{name: saved}) for state in some}
                states = after
            elif kind == 'goto' and x:
                states = self.reach(x[0], states, out) | out.pop(('goto', ), set())
            elif kind != 'call':
                out[step] |= states
                states = set()
            if kind == 'each' or kind == 'call' and x[0] != 'Make' and not (near and self.pas):
                out['error', ] |= states
        return states

    def reached(self, rounds=query6.MAX_TURNS):
        """Everything that any run can send, and where. ROUNDS: how often it goes through a loop."""
        self.found, self.known, self.fields, self.rounds = set(), {}, {''}, rounds
        for _ in range(1+2*self.kept):
            start, self.known = {('', '', '', text, '', '', '', '') for text in sorted(self.fields, key=lambda x: (len(x), x))[:40]}, {}
            for name in ['Fill']*('Fill' in self.helpers)+['A']:
                out = collections.defaultdict(set)
                self.fields |= {state[3] for state in self.reach(self.bodies[name], start, out) | out['exit', ]}
        return self.found


class Paths(unittest.TestCase):
    def cards(self, program):
        r = build({'uLot.pas' if program.pas else 'pkg.sql': program.code})
        cards = [n for n in r['knowledge']['nodes'] if n['kind'] == 'QUERY']
        whole = not any('未全部' in x or '未完整' in x for x in [*(x for n in cards for x in n['reasons']), *(g['reason'] for g in r['gap'])])
        return cards if whole else None     # a limit was reached, and that was said

    def claims(self, program, cards):
        """What the cards list in A without an unknown mark."""
        return {(n['line'], flat(n['sql']).upper()) for n in cards if n['line'] in program.own and UNKNOWN not in n['sql'] and COMPLETE.match(n['sql']) and
                (not program.pas or re.match(r'(?:Q\d+\.)?Open', n['name']))}

    def check(self, language, seed):
        program = Program(Dice(seed), language)
        cards = self.cards(program)
        if cards is None:
            return False
        rows = {}
        for n in cards:
            rows.setdefault(n['line'], []).append(flat(n['sql']))
        everywhere = [x for some in rows.values() for x in some]
        runs = set(program.runs())
        # In a second round, a statement can use what the first one has left. What a loop only repeats is listed once.
        dice = Dice(seed+2)
        for _ in range(40*bool(program.loops or program.tries)):
            runs |= program.sent(lambda kind, n, size: kind != 'property' and int(dice.next()*size))
        if not program.kept and 'Fill' not in program.mixed:
            with contextlib.suppress(OverflowError):        # too many states, so that single runs have to do
                runs = {(n, Text(text)) for n, text in program.reached(1)} | runs
        for n, text in sorted(runs):        # what a helper sends is listed there or at the call
            if COMPLETE.match(text) and not repeats(text, 'Fill' in program.mixed):
                self.assertTrue(any(matches(x, text) for x in (rows.get(program.place[n], ()) if program.place[n] in program.own else everywhere)), ('missing', program.place[n], text))
        if program.kept and program.mixed or 'Fill' in program.mixed:
            return True         # a function is applied to everything that the field can ever hold, not only to what it holds in this run
        real, claims, dice = {(program.place[n], flat(text).upper()) for n, text in runs}, self.claims(program, cards), Dice(seed+1)
        if claims-real:
            with contextlib.suppress(OverflowError):
                real |= {(program.place[n], flat(text).upper()) for n, text in program.reached()}
        for turn in range(100000 if claims-real else 0):    # a test can change from one round to the next
            if turn % 100 == 0:
                fields = sorted(program.left, key=lambda x: (len(x), x))[:200] if program.kept else ['']
            before, always, seldom = dice.one(fields), {}, dice.one([2, 3, 8])

            def choice(kind, n, size):
                """Many of the tests give the same answer every time."""
                size = seldom if kind in ('error', 'property') else size+3*(kind == 'loop')
                if (kind, n) not in always:
                    always[kind, n] = int(dice.next()*size) if dice.chance(.6) else None
                return int(dice.next()*size) if always[kind, n] is None else always[kind, n]
            real |= {(program.place[n], flat(text).upper()) for n, text in program.sent(choice, before)}
            if claims <= real:
                break
        else:
            if claims-real:     # a text that remembers all of its ways takes part in no other combination
                with unittest.mock.patch.multiple(query6, MAX_WAYS=1000, MAX_CHOICES=500):
                    claims &= self.claims(program, self.cards(program) or [])
        self.assertLessEqual(claims, real, 'no run sends this')
        return True

    def test_random_programs(self):
        for language in ('pas', 'pls'):
            done = 0
            for seed in range(ROUNDS):
                with self.subTest(language, seed=seed):
                    done += self.check(language, seed)
            self.assertGreater(done, ROUNDS*.9)


# ---------------------------------------------------------------- functions on a text of which only parts are known
class Functions(unittest.TestCase):
    """What is claimed about UPPER, TRIM and StringReplace has to be true for everything that an unknown part can hold."""
    def change(self, dice, letters):
        """One function: what it does to a text, and what is claimed about it."""
        word = lambda size: ''.join(dice.one(letters) for _ in dice.many(0, size))
        if dice.chance(.3):
            name = dice.one(['UPPER', 'LOWER', 'TRIM', 'LTRIM', 'RTRIM'])
            real = {'UPPER': str.upper, 'LOWER': str.lower, 'TRIM': lambda x: x.strip(' '), 'LTRIM': lambda x: x.lstrip(' '), 'RTRIM': lambda x: x.rstrip(' ')}[name]
            return real, lambda text: query6.changed(text, name)
        old, new, once, fold = word(3).replace(' ', '') or 'a', dice.one([word(3), 'X', '', query6.HOLE]), dice.chance(.4), dice.chance(.3)
        find, typed = re.compile(re.escape(old), re.I if fold else 0), new.replace(query6.HOLE, word(3))
        return lambda text: find.sub(typed, text, count=int(once)), lambda text: query6.exchanged(text, old, new, once, fold)

    def test_unknown_parts(self):
        exact = 0
        for seed in range(ROUNDS*20):
            dice = Dice(seed)
            letters = dice.one(['ab', 'abc', 'aAb', 'ab '])
            known = [''.join(dice.one(letters) for _ in dice.many(0, 5)) for _ in dice.many(1, 4)]
            marks = [dice.one([query6.HOLE, f'\x02p{i}\x02']) for i in range(len(known)-1)]       # a parameter can be known later
            claim, steps = known[0]+''.join(a+b for a, b in zip(marks, known[1:])), []
            for _ in dice.many(1, 3):
                step, told = self.change(dice, letters)
                steps.append(step)
                claim = told(claim)
            for _ in range(5):
                given = [''.join(dice.one(letters) for _ in dice.many(0, 5)) for _ in marks]
                real = known[0]+''.join(a+b for a, b in zip(given, known[1:]))
                for step in steps:
                    real = step(real)
                text = re.sub('\x02p(\\d)(?::\\w+)?\x02', lambda m: query6.applied(m[0], given[int(m[1])]), claim)
                text = query6.HOLE if query6.LOST in text else text
                parts = [x.strip(' ') for x in text.split(query6.HOLE)]         # blanks beside an unknown part belong to it
                with self.subTest(seed=seed, claim=claim, given=given):
                    self.assertTrue(re.fullmatch('.*'.join(map(re.escape, parts)), real.strip(' ')), (text, real))
                exact += len(parts) == 1
        self.assertGreater(exact, ROUNDS*20)


# ---------------------------------------------------------------- SQL that is changed line by line
ROWS = [['SELECT *', 'SELECT A'], ['FROM LOT_T', 'FROM EQP_T'], ['JOIN TOOL_T ON 1 = 1', 'JOIN STEP_T ON 2 = 2'], ['WHERE A = 1', 'WHERE B = 2', 'AND C = 3'], ['ORDER BY A', 'ORDER BY B']]
WORKS = re.compile(r'SELECT [A*] FROM \w+(?: JOIN \S+ ON \d = \d)*(?: WHERE [AB] = \S+(?: AND C = 3)*)?(?: ORDER BY \S+)?')


class Lines:
    """Two methods and two helpers that build the SQL of one component with Add, Insert, Delete, SQL[n] := and IndexOf."""
    def __init__(self, dice):
        self.dice, self.tests, self.typed, self.anywhere, self.bodies = dice, 0, 0, False, {'Prepare': [], 'Change': [], 'Extend': []}
        texts, self.bodies['Setup'] = {'Setup': "FOrder := 'ORDER BY A';"}, [('order', ('text', 'ORDER BY A'))]
        for name in ('Change', 'Extend'):
            if dice.chance(.5):
                texts[name], self.bodies[name] = self.block('D' if name == 'Extend' else 'Q', (1, 3), ())
        helpers = [x for x in ('Change', 'Extend') if x in texts]
        first = [dice.one(rows) for rows in ROWS[:2]+[x for x in ROWS[2:] if dice.chance(.6)]]
        clear = 'Q.SQL.Clear; '+''.join(f"Q.SQL.Add('{x}'); " for x in first), [('clear',), *(('add', ('text', x)) for x in first)]
        self.prepared = dice.chance(.5)
        if self.prepared:
            text, body = self.block('Q', (1, 4), helpers)
            texts['Prepare'], self.bodies['Prepare'] = clear[0]+text, clear[1]+body
        text, body = self.block('Q', (1, 6), helpers)
        if not self.prepared or dice.chance(.2):
            text, body = clear[0]+text, clear[1]+body
        texts['A'], self.bodies['A'] = text+' with Q do Open;', body
        heads = {x: f'procedure TF.{x}'+'(D: TQuery)'*(x == 'Extend')+';' for x in sorted(texts, key=lambda x: dice.next())}
        self.code = unit('\n'.join(f'{head}\nvar i: Integer;\nbegin\n  {texts[x]}\nend;' for x, head in heads.items()), ' '.join(heads.values()).replace('TF.', '')+' FOrder: string;')

    def block(self, q, size, helpers, depth=0):
        parts = [self.statement(q, helpers, depth) for _ in self.dice.many(*size)]
        return ' '.join(x for x, _ in parts), [x for _, x in parts]

    def line(self, n):
        """A line for this place of a statement, now and then any other one."""
        part = self.dice.next()
        if part < .86 or self.typed > 1 and part < .93:
            text = self.dice.one(ROWS[n] if self.dice.chance(.92) else self.dice.one(ROWS))
            return f"'{text}'", ('text', text)
        if part < .93:
            self.typed += 1
            text = self.dice.one(['ORDER BY ', 'WHERE A = ', 'JOIN '])
            return f"'{text}' + Edit{self.typed}.Text", ('typed', text, self.typed)
        return 'FOrder', ('order',)

    def index(self, q):
        part, n = self.dice.next(), self.dice.one([0, 1, 2, 3])
        if part < .45:
            return str(n), ('first', n)
        if part < .6:
            return f'{q}.SQL.Count-{n % 2+1}', ('last', n % 2+1)
        if part < .68:
            return f'{n+1}-1', ('first', n)
        if part < .8:
            self.anywhere = True
            return 'i', ('any',)
        text, x = self.line(n+1)
        return f'{q}.SQL.IndexOf({text})', ('same', x)

    def statement(self, q, helpers, depth):
        part = self.dice.next()
        if part < .13 and depth < 2 and self.tests < 5:
            self.tests += 1
            n = self.tests
            (a, x), (b, y) = self.block(q, (1, 2), helpers, depth+1), self.block(q, (1, 1), helpers, depth+1) if self.dice.chance(.4) else ('', [])
            return f'if C{n} then begin {a} end'+f' else begin {b} end'*bool(y)+';', ('if', n, x, y)
        if part < .2 and helpers:
            name = self.dice.one(helpers)
            return name+f'({q})'*(name == 'Extend')+';', ('call', name)
        text, x = self.line(self.dice.one([2, 3, 4]))
        if part < .45:
            return f'{q}.SQL.Add({text});', ('add', x)
        if part < .47:
            return f'{q}.SQL.Text := {text};', ('text', x)
        if part < .48:
            return f'{q}.SQL.Clear;', ('clear',)
        if part > .97:
            return f'FOrder := {text};', ('order', x)
        at, n = self.index(q)
        text, x = self.line(min(n[1], 4) if n[0] == 'first' else self.dice.one([2, 3, 4]))
        if part < .72:
            return f'{q}.SQL[{at}] := {text};', ('=', n, x)
        return (f'{q}.SQL.Delete({at});', ('-', n, None)) if part < .87 else (f'{q}.SQL.Insert({at}, {text});', ('+', n, x))

    def run(self, body, held, tests, at, typed):
        rows, value = held['rows'], lambda x: x[1] if x[0] == 'text' else x[1]+typed[x[2]-1] if x[0] == 'typed' else held['order']
        for kind, *x in body:
            if kind == 'if':
                self.run(x[1] if tests(x[0]) else x[2], held, tests, at, typed)
            elif kind == 'call':
                self.run(self.bodies[x[0]], held, tests, at, typed)
            elif kind == 'order':
                held['order'] = value(x[0])
                self.orders.update(re.findall(r'JOIN (\w+_T)', held['order']))
            elif kind in ('clear', 'text'):
                rows[:] = [value(x[0])] if x else []
            elif kind == 'add':
                rows.append(value(x[0]))
            else:
                (way, *n), new = x[0], [] if x[1] is None else [value(x[1])]
                if way == 'same':
                    line = value(n[0]).lower()
                    n = next((i for i, row in enumerate(rows) if row.lower() == line), -1)
                    held['guess'] = held['guess'] or n < 0      # perhaps an earlier call has added it
                else:
                    n = at if way == 'any' else n[0] if way == 'first' else len(rows)-n[0]
                if 0 <= n < len(rows)+(kind == '+'):
                    rows[n:n+(kind != '+')] = new
                else:
                    held['stops'] = True
                    rows += new

    def once(self, tests, before=()):
        """The SQL of the component when A opens it with these choices, after BEFORE. Where a line does not exist, the program stops.

        A card does not know that. STOPPED is what the program would send with the new lines behind the others.
        """
        for at in range(5 if self.anywhere else 1):
            for typed in itertools.product(('X1', 'B'), repeat=self.typed):
                held = dict(rows=[], order='', guess=False, stops=False)
                for name in ('Setup', *(before or ['Prepare']*self.prepared), 'A'):
                    self.run(self.bodies[name], held, tests, at, typed)
                text = flat(' '.join(held['rows']))
                if held['stops']:
                    self.stopped.add(text)
                else:
                    yield text
                self.guess = self.guess or held['guess']

    def runs(self):
        self.guess, self.stopped, self.orders = False, set(), set()
        for tests in itertools.product((0, 1), repeat=self.tests):
            yield from self.once(lambda n: tests[n-1])


class SingleLines(unittest.TestCase):
    def check(self, seed):
        program = Lines(Dice(seed))
        real = set(program.runs())
        good = {x for x in real if WORKS.fullmatch(x)}
        if not good or any(x.count('SELECT') > 1 for x in real):
            return False        # no such program works
        names = lambda text: set(re.findall(r'\b(?:FROM|JOIN)\s+(\w+_T)\b', text))
        cards = [n for n in build({'uLot.pas': program.code})['knowledge']['nodes'] if n['kind'] == 'QUERY']
        rows = [flat(n['sql']) for n in cards]
        for text in sorted(good):       # a line at an unknown place stands behind the others, but its table is there. FOrder shows no SQL, so that it stays unknown
            self.assertTrue(any(matches(x, text) or x.startswith(UNKNOWN) or UNKNOWN in x and names(text) <= names(x) | program.orders for x in rows), ('missing', text, rows))
        dice = Dice(seed+1)
        for n in cards:
            text, tables = flat(n['sql']), {x['name'] for x in n['references']}
            if n['name'].endswith('TF.A') and n['status'] == 'candidate' and not program.guess and not any('未全部' in x for x in n['reasons']):
                found = lambda: program.guess or (tables <= set().union(*map(names, real | program.stopped)) if UNKNOWN in text else text in real or not WORKS.fullmatch(text))
                for turn in range(2000):    # a test can change from one call to the next, and an event can call the methods in another order
                    if found():
                        break
                    real.update(program.once(lambda n: dice.chance(.5), [(), ('Prepare', 'A'), ('A',), ('Change',), ('Prepare', 'Change'), ('Extend',), ('Prepare', 'Extend')][turn % 7]))
                self.assertTrue(found(), ('no run does this', text))
        return True

    def test_random_changes(self):
        done = 0
        for seed in range(ROUNDS*6):
            with self.subTest(seed=seed):
                done += self.check(seed)
        self.assertGreater(done, ROUNDS/3)


# ---------------------------------------------------------------- components that several methods set and open
TOOLS = {'Fetch': 'D.SQL.Text := x;\n  D.Open;', 'Put': 'D.SQL.Text := x;', 'Maybe': 'if Tag = 1 then D.SQL.Text := x;\n  D.Open;', 'Extend': 'D.SQL.Add(x);', 'Run': 'D.Open;'}
COMPONENTS = 'Q', 'Dm.Q'


class Openers:
    """Methods that set, extend, clear and open the SQL of two components, also through helpers of this unit or of another one."""
    def __init__(self, dice):
        self.dice, self.marks, self.tests, self.loops, self.tries = dice, 0, 0, 0, 0
        self.tools = {x: dice.one(['TF.', '']) for x in TOOLS if dice.chance(.3)}
        self.two, near, texts, self.foreign = dice.chance(.3), dice.chance(.25), {}, set()      # statements that are calls of a helper
        self.bodies, self.methods, self.usable = {}, ['P1', 'P2', 'P3', 'A'][dice.one(range(4)):], []
        for name in self.methods[:-1]+['Near']*near+['A']:
            texts[name], self.bodies[name], _ = self.block((1, 6 if name == 'A' else 4), 0, frozenset(), '')
            self.usable.append(name)
        if near and not any(' Near;' in row for row in texts['A']):
            del texts['Near'], self.bodies['Near']      # nobody would run it
        head = lambda x, front='': f'procedure {front}{x}'+('' if x in texts else '(D: TQuery)' if x == 'Run' else '(D: TQuery; const x: string)')+';'
        whole = lambda x: [head(x, 'TF.'), *(['procedure Near;', 'begin', *texts['Near'], 'end;'] if x == 'A' and 'Near' in texts else []), 'begin', *texts[x], 'end;']
        tool = lambda x, front: f'{head(x, front)}\nbegin\n  {TOOLS[x]}\nend;'
        mine, others = [x for x in self.tools if self.tools[x]], [x for x in self.tools if not self.tools[x]]
        order = sorted([*self.methods, *mine], key=lambda x: dice.next())
        self.files = {'uLot.pas': unit('\n'.join('\n'.join(whole(x)) if x in texts else tool(x, 'TF.') for x in order), ' '.join(map(head, [*self.methods, *mine])), 'Classes'+', uBase'*bool(others))}
        if others:
            self.files['uBase.pas'] = '\n'.join(['unit uBase;\ninterface', *map(head, others), 'implementation', *(tool(x, '') for x in others), 'end.\n'])
        rows = self.files['uLot.pas'].split('\n')
        self.line = {int(m[1]): n for n, row in enumerate(rows, 1) if (m := re.search(r'{(\d+)}', row))}
        self.runners = [n for n, line in self.line.items() if re.search(r'\bOpen;|Active|Fetch|Maybe|Run', rows[line-1])]
        # A helper that opens its parameter runs the statement at the call or in its own row, whoever has listed it.
        self.at = {}
        for name in self.tools:
            place = 'uLot.pas' if self.tools[name] else 'uBase.pas'
            here = self.files[place].split('\n')
            self.at[name] = place, max(i for i, row in enumerate(here, 1) if row == head(name, self.tools[name]))+TOOLS[name].count('\n')+2
        self.inside = {n: [('uLot.pas', line), *(self.at[x] for x in self.tools if f' {x}(' in rows[line-1])] for n, line in self.line.items()}

    # source text and tree of one part. KNOWN: components that hold a statement for certain, so that a line can be added
    def block(self, size, depth, known, inside):
        rows, body = [], []
        for _ in self.dice.many(*size):
            (more, x), known = self.statement(depth, known, inside)
            rows, body = rows+more, body+[x]
            if self.stops(x):
                break           # nothing behind it ever runs
        return rows, body, known

    def stops(self, x, words=('exit', 'break', 'continue')):
        last = lambda body, words=words: bool(body) and self.stops(body[-1], words)
        return x[0] in words or x[0] in ('if', 'except') and last(x[1]) and last(x[2]) or x[0] == 'finally' and last(x[1]) or x[0] == 'repeat' and last(x[1], ('exit',))

    def statement(self, depth, known, inside):
        part, dice, q = self.dice.next(), self.dice, self.dice.one(COMPONENTS) if self.two else 'Q'
        self.marks += 1
        n = self.marks
        first, last = ('DROP TABLE', f'T{n}_T') if n % 7 == 0 else ('SELECT *', f'FROM T{n}_T')       # a command is known by its place as well
        text = first+' '+last
        row = lambda *rows: [*rows[:-1], f'{rows[-1]} {{{n}}}']
        tools = [x for x in self.tools if x != 'Extend']
        if 'try' in inside and dice.chance(.15):
            return (['  Check;'], ('check',)), known
        if part < .1:
            return (row(f"  {q}.SQL.Text := '{text}';"), ('set', n, q, text)), known | {q}
        if part < .15:
            return (row(f"  with {q} do begin SQL.Text := '{text}'; Open; end;"), ('fetch', n, q, text)), known | {q}
        if part < .19:
            return (row(f"  s := '{text}';", f'  {q}.SQL.Text := s;'), ('set', n, q, text)), known | {q}
        if part < .25:
            return (row(f'  {q}.SQL.Clear;', f"  {q}.SQL.Add('{first}');", f"  {q}.SQL.Add('{last}');"), ('set', n, q, text)), known | {q}
        if part < .33 and q in known:
            more = f"'AND A = {n}'"
            self.foreign |= {n} if 'Extend' in self.tools and dice.chance(.5) else set()
            return (row(f'  Extend({q}, {more});' if n in self.foreign else f'  {q}.SQL.Add({more});'), ('add', n, q, more[1:-1])), known
        if .25 < part < .33 and dice.chance(.7) and 'try' not in inside:       # goes on with what is there, whoever has set it, runs it and replaces it
            name = dice.one(self.usable) if self.usable and dice.chance(.4) else ''
            self.marks += 2
            text = f'SELECT * FROM T{n+2}_T'
            return ([f"  {q}.SQL.Add('AND A = {n}'); {{{n}}}", f"  {name or q+'.Open'}; {{{n+1}}}", f"  {q}.SQL.Text := '{text}'; {{{n+2}}}"],
                    ('steps', [('add', n, q, f'AND A = {n}'), ('call', n+1, name) if name else ('open', n+1, q), ('set', n+2, q, text)])), known | {q}
        if part < .35:
            return (row(f'  {q}.SQL.Clear;'), ('set', n, q, '')), known-{q}
        if .53 < part < .69 and self.usable:
            name, self.sent = dice.one(self.usable), set()
            left = self.whole(name, {('KEPT', 'KEPT')})
            clears = {x for x, texts in zip(COMPONENTS, zip(*left)) if any(not t or t.startswith('AND') for t in texts)}
            return (row(f'  {name};'), ('call', n, name)), known-clears
        if .69 < part < .81 and tools:
            name = dice.one(tools)
            self.foreign.add(n)
            if name == 'Run':
                return (row(f'  Run({q});'), ('open', n, q)), known
            return (row(f"  {name}({q}, '{text}');"), ({'Fetch': 'fetch', 'Put': 'set', 'Maybe': 'maybe'}[name], n, q, text)), known if name == 'Maybe' else known | {q}
        if .81 < part < .89 and depth < 2 and self.tests < 4:
            self.tests += 1
            test = self.tests
            a, x, first = self.block((1, 3), depth+1, known, inside)
            b, y, second = self.block((1, 2), depth+1, known, inside) if dice.chance(.4) else ([], [], known)
            return ([f'  if C{test} then begin', *a, *['  end else begin']*bool(y), *b, '  end;'], ('if', x, y)), first & second
        if .89 < part < .93 and depth < 2 and self.loops < 2:
            self.loops += 1
            a, x, _ = self.block((1, 3), depth+1, frozenset(), inside+' loop')
            again = dice.chance(.3)
            return (['  repeat', *a, '  until Done;'] if again else ['  while Busy do begin', *a, '  end;'], ('repeat' if again else 'loop', x)), frozenset()
        if .93 < part < .97 and depth < 2 and not self.tries:
            self.tries, kind = 1, dice.one(['finally', 'except', 'except'])
            (a, x, _), (b, y, last) = self.block((1, 3), depth+1, known, inside+' try'), self.block((1, 2), depth+1, frozenset(), kind if kind == 'finally' else inside)
            a, x = (['  Check;', *a], [('check',), *x]) if self.stops(x[-1]) else ([*a, '  Check;'], [*x, ('check',)])
            return (['  try', *a, f'  {kind}', *b, '  end;'], (kind, x, y)), last if kind == 'finally' else frozenset()
        if .97 < part < .98 and depth and 'finally' not in inside:
            word = dice.one(['Break', 'Continue', 'Exit']) if 'loop' in inside else 'Exit'
            return ([f'  {word};'], (word.lower(),)), known
        return (row(dice.one([f'  {q}.Open;', f'  with {q} do Open;', f'  {q}.Active := True;'])), ('open', n, q)), known

    # every state that the components can be in, taken together. OUT holds those behind EXIT, BREAK and CONTINUE, and those in which something fails
    def run(self, body, states, out):
        for kind, *x in body:
            if kind in ('set', 'add', 'open', 'fetch', 'maybe'):
                n, i, text = x[0], COMPONENTS.index(x[1]), x[2] if len(x) > 2 else ''
                put = lambda state, new: tuple(new if j == i else old for j, old in enumerate(state))
                if n in self.foreign:
                    out['error'] |= states
                if kind == 'add' and any(text in (state[i] or '') for state in states):     # every call adds the same line once more
                    self.endless, states = True, {state for state in states if text not in (state[i] or '')}
                kept = states if kind in ('open', 'maybe') else set()
                states = kept | (set() if kind == 'open' else {put(state, (state[i] or '')+' '+text if kind == 'add' else text) for state in states})
                if kind in ('open', 'fetch', 'maybe'):
                    self.sent |= {(n, state[i]) for state in states if state[i]}
                if n in self.foreign or kind in ('open', 'fetch'):
                    out['error'] |= states
            elif kind == 'check':
                out['error'] |= states
            elif kind == 'call' and x[1] == 'Near':         # it is read as a part of the method around it
                inner = dict(out, exit=set())
                states = self.run(self.bodies['Near'], states, inner) | inner['exit']
            elif kind == 'call':        # what another method has set before it fails is not known
                out['error'] |= states
                states = self.whole(x[1], states)
                out['error'] |= states
            elif kind == 'steps':
                states = self.run(x[0], states, out)
            elif kind == 'if':
                out['error'] |= states          # the test is a function
                states = self.run(x[0], states, out) | self.run(x[1], states, out)
            elif kind in ('loop', 'repeat'):
                start, ends, more = set(states), set() if kind == 'repeat' else set(states), states
                while more:
                    out['error'] |= start if kind == 'loop' else set()
                    inner = dict(out, **{'break': set(), 'continue': set()})
                    more = self.run(x[0], start, inner) | inner['continue']
                    out['error'] |= more
                    ends |= inner['break'] | more
                    more = more-start
                    start |= more
                states = ends
            elif kind == 'finally':
                inner = {word: set() for word in out}
                states = self.run(x[1], self.run(x[0], states, inner), out)     # FINALLY runs in any case
                for word, some in inner.items():
                    out[word] |= self.run(x[1], some, out)
            elif kind == 'except':
                inner = dict(out, error=set())
                states = self.run(x[0], states, inner)
                states = states | self.run(x[1], inner['error'], out)
            else:
                out[kind] |= states
                states = set()
            if not states:
                break
        return states

    def whole(self, name, states):
        out = {'exit': set(), 'break': set(), 'continue': set(), 'error': set()}
        return self.run(self.bodies[name], states, out) | out['exit']

    def runs(self):
        """The place and the text of every statement, when events call the methods in any order."""
        self.sent, self.endless, states, more = set(), False, {(None, None)}, True
        while more:
            more = set().union(*(self.whole(name, states) for name in self.methods))-states
            states |= more
        return self.sent


class Components(unittest.TestCase):
    def check(self, seed):
        program = Openers(Dice(seed))
        r = build(program.files)
        cards = {n['id']: n for n in r['knowledge']['nodes'] if n['kind'] == 'QUERY'}
        if any('未全部' in x or '未完整' in x for x in [*(x for n in cards.values() for x in n['reasons']), *(g['reason'] for g in r['gap'])]):
            return False
        real, places = {(n, flat(text)) for n, text in program.runs() if flat(text).startswith(('SELECT', 'DROP'))}, {}
        if program.endless:
            return False
        for e in (e for e in r['knowledge']['edges'] if e['kind'] == 'USES_SQL'):
            card, text = cards[e['dst']], flat(cards[e['dst']]['sql'])
            if UNKNOWN not in text and text.startswith(('SELECT', 'DROP')) and not any('沒看到開啟它的程式' in x or '接上其他文字後執行' in x for x in card['reasons']):
                some = places.setdefault(text, set())
                if card['line'] != e['line'] or '.SQL · ' not in card['name']:      # q.SQL stands at the row that sets it
                    some.add((e['file'], e['line']))
        self.assertEqual(set(places), {text for _, text in real})
        for n, text in real:
            self.assertTrue(places[text].intersection(program.inside[n]), ('nothing says that this place runs it', program.line[n], text))
        calls = {program.line[n] for n in program.runners}
        claims = {(line, text) for text, some in places.items() for name, line in some if name == 'uLot.pas' and line in calls}
        self.assertLessEqual(claims, {(program.line[n], text) for n, text in real}, 'no run does this here')
        return True

    def test_random_components(self):
        done = 0
        for seed in range(ROUNDS*3):
            with self.subTest(seed=seed):
                done += self.check(seed)
        self.assertGreater(done, ROUNDS*2)


class Circles:
    """Methods that call each other and themselves, with texts, components and lists that one of them changes for the next."""
    KINDS = dict(text='procedure P{}(x: string);', var='procedure P{}(var x: string);', function='function P{}(x: string): string;',
                 component='procedure P{}(D: TQuery; x: string);', list='procedure P{}(L: TStrings; x: string);')
    CHANGES = ("{0}", "{0}", "Trim({0})", "UpperCase({0})", "StringReplace({0}, 'LOT_T', 'EQP_T', [])", "{0} + ' AND A = 1'", "'SELECT * FROM (' + {0} + ')'", "FSQL + {0}")
    FRAMES = ('{}', '{}', '{}', 'if i = 1 then begin {} end;', 'while i < 3 do begin {} end;', 'for i := 1 to 3 do begin {} if Tag = 2 then Exit; end;', 'try {} except Beep; end;')

    def __init__(self, dice):
        self.dice, self.tables = dice, []
        self.kinds = [dice.one(list(self.KINDS)) for _ in dice.many(2, 4)]
        heads = [self.KINDS[kind].format(n) for n, kind in enumerate(self.kinds)]
        methods = [self.method(head.replace(' P', ' TF.P', 1), dict(text='x', var='x', function='x', component='x', list='x')[kind], kind) for head, kind in zip(heads, self.kinds)]
        text = '\n'.join(methods+[self.method('procedure TF.A;', 's', '')])
        self.files = {'uLot.pas': unit(text, ' '.join(heads)+' procedure A; FSQL: string;')}

    def method(self, head, x, kind):
        q, held = 'D' if kind == 'component' else 'Q', 'L' if kind == 'list' else 'M'
        inner = f"procedure N;\nbegin\n  {self.step(x, q, held)}\nend;\n" if self.dice.chance(.3) else ''
        steps = [self.step(x, q, held)]+['N;']*bool(inner)+[self.step(x, q, held) for _ in self.dice.many(0, 3)]
        return f"{head}\nvar s: string; i: Integer; M: TStringList;\n{inner}begin\n"+'\n'.join('  '+step for step in steps)+'\nend;\n'

    def step(self, x, q, held):
        dice = self.dice
        value = dice.one(self.CHANGES).format(dice.one([x, 's', "'SELECT * FROM LOT_T'"]))
        n = int(dice.next()*len(self.kinds))
        call = dict(text=f'P{n}({value});', var=f'P{n}({dice.one(["s", "FSQL", x])});', function=f'{dice.one(["s", "FSQL"])} := P{n}({value});',
                    component=f'P{n}({q}, {value});', list=f'P{n}({dice.one([held, q+".SQL"])}, {value});')[self.kinds[n]]
        self.tables.append(f'T{len(self.tables)}')
        sent = f"with {q} do begin SQL.Text := 'SELECT * FROM {self.tables[-1]}'; Open; end;"
        kept = dice.one([call, call, call, sent, f'{q}.SQL.Add({value});', f'{held}.Add({value});', f's := {value};', f'FSQL := {value};', f'{q}.Open;', f'{q}.SQL.Assign({held});'])
        if kept is not sent:
            self.tables.pop()
        return dice.one(self.FRAMES).format(kept)


class Endless(unittest.TestCase):
    def test_random_circles(self):
        """The reading comes to an end, and every statement that stands in the source is there. Otherwise a note says that some are missing."""
        whole = 0
        for seed in range(ROUNDS):
            program = Circles(Dice(seed))
            with self.subTest(seed=seed), unittest.mock.patch.object(query6, 'MAX_WORK', 100000):
                r = build(program.files)
                missing = {t for t in program.tables if not any(t in n['sql'].split() for n in r['knowledge']['nodes'] if n['kind'] == 'QUERY')}
                notes = ' '.join(g['reason'] for g in map(dict, r['gap']))
                self.assertTrue(not missing or '未完整讀取' in notes or '未全部列出' in notes, missing)
                whole += '未完整讀取' not in notes
        self.assertGreater(whole, ROUNDS//3)


if __name__ == '__main__':
    unittest.main()

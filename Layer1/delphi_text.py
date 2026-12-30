"""Candidate SQL read from the text of Delphi methods.

dataflow.py proves which string reaches which component. It stops at loops,
exception blocks, WITH, RAISE, build conditions and calls it cannot resolve.
This module reads the same methods in source order, keeps every unknown part as
a hole and reports the tables and routines the text still shows. All results are
candidates. Nothing is executed and an unknown name is never guessed.
SQL that a designer stored in the form file comes from dfm.py.
"""
import bisect
import functools
import re
from collections import defaultdict
import delphi
import dfm
import oracle_sql
import plsql
import query6

HOLE = oracle_sql.UNKNOWN
MARK = HOLE.strip('_')      # part of every name that contains an unknown piece
MAX_VALUES = 8
MAX_TEXT = 128000
MAX_NESTING = 120
ROUNDS = 5
NOTE = '依字串內容還原，需核對實際執行路徑'

# A value is a tuple of alternatives. Each one is (text, source lines of its literals).
UNKNOWN = ((HOLE, frozenset()),)
EMPTY = (('', frozenset()),)

_PARAM = re.compile('\x02(\\w+)\x02')
_PROPERTY = re.compile(r'(.+?)\.(sql|selectsql|commandtext)(?:\.(?:text|strings|lines))?')
_LINE = re.compile(r'(.+?)\.(?:sql|selectsql|commandtext)(?:\.(?:strings|lines))?\[(.*)\]')
_FORMAT = re.compile(r'%(?:(\d+):)?-?(?:\d+|\*)?(?:\.(?:\d+|\*))?([sdufegnmxp%])', re.I)
_VERB = re.compile(r'[\s(]*(?:(?:--[^\n]*\n|/\*.*?\*/)\s*)*(SELECT|WITH|INSERT|UPDATE|DELETE|MERGE|TRUNCATE|BEGIN|DECLARE|CALL|EXEC(?:UTE)?)\b', re.I | re.S)
_N = r'["\w$#.@]+'
# A message can start with "Update" or "Select". Require the rest of a statement as well.
_SHAPE = re.compile(rf'\bSELECT\b.+?\bFROM\b|\bINSERT\s+(?:ALL|FIRST|INTO)\b|\bUPDATE\s+{_N}(?:\s+\w+)?\s+SET\b|\bMERGE\s+INTO\b|'
                    rf'\bDELETE\s+(?:FROM\s+)?{_N}(?:\s+\w+)?\s*(?:\Z|;|\n|WHERE\b)|\bTRUNCATE\s+TABLE\s+\w|'
                    rf'\b(?:BEGIN|DECLARE)\b.*;|\b(?:CALL|EXEC(?:UTE)?)\s+(?:@\w+\s*=\s*)?["\w$#]+[.(;\s]*|\bEXEC(?:UTE)?\s*\(\s*[@N\']', re.I | re.S)
# Parts end with a line break. A list of single keywords never puts a name beside one.
_BESIDE = re.compile(r'\b(?:FROM|JOIN|INTO|UPDATE|TABLE)[ \t]+["\w\[]', re.I)
_HINT = re.compile(r"\b(?:select|insert|update|delete|merge|truncate|begin|declare|call|exec|execute)\b", re.I)
_EXECUTES = re.compile(r'open|exec|run|query|send|call|fetch|submit|post', re.I)
_WORDS = re.compile(r'[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+')

_TAIL = re.compile(r'\s*(?:'+HOLE+r'\s*)?(AND|OR|WHERE|UNION)\b.*?\bSELECT\b.+?\bFROM\b', re.I | re.S)
# Session settings in front of the statement that matters.
_PRELUDE = re.compile(r'\s*(?:SET\s+(?!\w+\s*=)[^\n;=]*|(?:START|BEGIN)\s+TRAN(?:SACTION)?|USE\s+\w+|ALTER\s+SESSION\b[^\n;]*)\s*(?:;|\n)', re.I)
# &TABLE, %TableName and !where are macros that a component fills in. %s is left for Format.
_MACRO = re.compile(r"""('(?:[^']|'')*')|(?<![\w"\])])[&%!]{1,2}[^\W\d]\w*|(?<=\w)%(?:\d+:)?[sd](?!\w)""")
# FROM ROUTINE(:X) and FROM TABLE(PKG.ROUTINE(:X)) read the rows that a routine returns.
_ROWS = re.compile(r'\b(?:FROM|JOIN)\s+(?:TABLE\s*\(\s*)?("?[^\W\d][\w$#."]*)\s*\(', re.I)
_TRIM = re.compile(r'\b(?:TRIM|EXTRACT|SUBSTRING|OVERLAY)\s*\([^()]*\Z', re.I)      # TRIM(BOTH ' ' FROM UPPER(X))
_UPSERT = re.compile(r'\bUPDATE\s+OR\s+INSERT\s+INTO\b|\bINSERT\s+OR\s+(?:REPLACE|IGNORE)\s+INTO\b|\bINSERT\s+IGNORE\s+INTO\b|\A\s*REPLACE\s+INTO\b', re.I)
_BRACKET = re.compile(r'(?<![\w\])"])\[([^\[\]"\n]+)\]')

_BINARY = set('- * / = < > and or xor div mod shl shr in is as'.split())
_SAME = set('trim trimleft trimright uppercase lowercase ansiuppercase ansilowercase string ansistring widestring pchar pansichar pwidechar'.split())
_LINEBREAK = {'slinebreak', 'crlf', 'slinefeed'}
_SECTION = {'var', 'const', 'type', 'label', 'resourcestring', 'threadvar'}
_LISTS = {'add', 'append', 'insert', 'clear', 'assign', 'addstrings', 'text'}
# Members reached through WITH. Any other bare name keeps its own meaning.
_MEMBERS = _LISTS | set('''sql commandtext storedprocname procedurename open close execsql execute execproc execquery active
 selectsql insertsql modifysql updatesql deletesql refreshsql sqltext'''.split())
# Methods of a data component that do not send its SQL.
_NEUTRAL = _LISTS | set('''close free destroy create next prior first last moveby edit post cancel delete fieldbyname
 parambyname params parameters fetchparams fields findfield locate lookup disablecontrols enablecontrols isempty setfocus
 prepare unprepare eof bof recordcount getbookmark gotobookmark freebookmark assigned freeandnil release'''.split())
_OPENS = {'open', 'execsql', 'execute', 'execproc', 'execquery'}
# Members that run SQL stored in the form file again, or its statements for saving a row.
_AGAIN = {'refresh', 'requery', 'reopen'}
_SAVES = {'post': {'insert', 'modify'}, 'delete': {'delete'}, 'insertrecord': {'insert'}, 'appendrecord': {'insert'},
          'applyupdates': dfm.SAVES, 'flushupdates': dfm.SAVES}
_EDITS = {'insert': 'insert', 'append': 'insert', 'edit': 'modify'}
_REPORTS = re.compile(r'(?:preview|print|show|prepare|export|save|build|generate)(?!er)')       # QuickRep1.DataSet = qryLot
_RUNS = re.compile(r'(?:do|re)?(?:open|exec|run|query|send|call|fetch|submit)')
_LOADS = {'loadfromfile', 'loadfromstream'}
_FILES = _LOADS | {'savetofile', 'savetostream'}
# Assigned(qryLot.BeforeOpen) and OnExecute name an event. Reading it runs nothing.
_EVENT = re.compile(r'(?:before|after|on)(?:open|close|exec|run|query|send|call|fetch|submit|post|insert|edit|delete|cancel|update|apply|scroll|refresh)')
# Members of the usual datasets that take arguments. WITH qryLot do SendMessage(Handle, ..) is no member.
_OWN = _OPENS | _AGAIN | set(_SAVES) | set(_EDITS) | {'execdirect', 'executedirect', 'openorexecute', 'fetchall', 'executeall', 'executescript'}
_REPLACES = {'stringreplace', 'ansireplacestr', 'ansireplacetext', 'replacestr', 'replacetext'}
_DATASET = re.compile(r't\w*(?:query|dataset|table|proc|sql|command)')
# Properties that show or store a text instead of sending it.
_DISPLAY = set('caption hint title simpletext displaylabel displayname name filename filter asstring aswidestring value'.split())
_SHOWN_LISTS = {'lines', 'items', 'strings', 'tabs', 'picklist'}
_QUIET = set('''log logger logging trace tracer debug metrics print preview format audit display show cache record msg message
 messages dialog dlg warn warning alert confirm ask prompt hint caption assert status'''.split())
_ACTIVE = {'sql', 'query', 'exec', 'execute', 'recordset'}
_FETCH = {'get', 'open', 'load', 'fetch', 'find', 'read', 'select', 'query', 'exists'}
_RUNTIME = set('''write writeln savetofile outputdebugstring copy pos length delete insert setlength comparestr comparetext sametext
 ansicomparetext ansipos posex leftstr rightstr midstr'''.split())


def words(name):
    return {w.lower() for w in _WORDS.findall(name.replace('RecordSet', 'Recordset'))}


def active(call):
    found = words(call.rpartition('.')[2])
    return bool(found & _ACTIVE or found & {'record', 'records'} and found & _FETCH)


def quiet(call):
    """Logging, previews, messages and string functions never prove that SQL is sent."""
    base, _, last = call.rpartition('.')
    return last.lower() in _RUNTIME or not active(call) and bool((words(base) | words(last)) & _QUIET)


def passive(last):
    """Members that never run a component: rows, cursor, parameters, and events that are only read."""
    return last in _NEUTRAL or bool(_EVENT.match(last))


def glued(a, b):
    """Joining the two would create one longer identifier."""
    return bool(a and b) and bool(re.match(r'[\w$#.]', a[-1]) and re.match(r'[\w$#]', b[0]))


def tidy(values):
    """Merge equal alternatives and drop those a longer one already contains."""
    found = {}
    for text, lines in values:
        text = text if len(text) <= MAX_TEXT else HOLE
        found[text] = found.get(text, frozenset()) | lines
    kept = [t for t in found if not any(o != t and o.startswith(t) and not glued(t, o[len(t):]) for o in found)]
    if len(kept) > MAX_VALUES:
        longest = set(sorted(kept, key=len, reverse=True)[:MAX_VALUES])
        kept = [t for t in kept if t in longest]
    return tuple((t, found[t]) for t in kept)


def join(parts):
    result = EMPTY
    for part in parts:
        result = tidy((a+b, x | y) for a, x in result for b, y in part)
    return result


def merge(*envs):
    """State after a choice. Branches that ended with EXIT or RAISE do not reach it."""
    live = [e for e in envs if '!' not in e]
    if len(live) < 2:
        return dict(live[0] if live else envs[-1])
    first, joined = live[0], {}
    for k in dict.fromkeys(k for e in live for k in e):
        value = first.get(k)        # most names are not touched in any branch
        joined[k] = value if value is not None and all(e.get(k) is value for e in live) else tidy(v for e in live for v in e.get(k, ()))
    return joined


def close(ts, i):
    """Matching bracket of ts[i]."""
    depth = 0
    for j in range(i, len(ts)):
        depth += (ts[j].key in ('(', '[')) - (ts[j].key in (')', ']'))
        if not depth:
            return j
    return len(ts)-1


def commas(ts):
    parts, depth, start = [], 0, 0
    for i, t in enumerate(ts):
        depth += (t.key in ('(', '[')) - (t.key in (')', ']'))
        if t.key == ',' and not depth:
            parts.append(ts[start:i])
            start = i+1
    return parts+[ts[start:]] if ts else []


def word(t):
    return bool(delphi._IDENT.fullmatch(t.text))


def plain(text):
    """{call NAME(?)} and {? = call NAME(?)} mean CALL NAME(?). SQL Server writes [NAME]."""
    text = _UPSERT.sub('INSERT INTO', text)
    m = re.fullmatch(r'\s*\{\s*(?:\?\s*=\s*)?(call\s.*?)\}\s*;?\s*', text, re.I | re.S)
    text = m[1] if m else text
    while m := _PRELUDE.match(text):
        text = text[m.end():]
    if '&' in text or '%' in text or '!' in text:
        text = _MACRO.sub(lambda m: m[1] or HOLE, text)
    m = _TAIL.match(text)
    if m:       # added to a statement that another method or the form supplies
        text = 'SELECT 1 FROM DUAL '+('WHERE 1=1 ' if m[1].upper() in ('AND', 'OR') else '')+text[m.start(1):]
    return _BRACKET.sub(lambda m: m[1] if re.fullmatch(r'[^\W\d_][\w$#]*', m[1]) else '"'+m[1]+'"', text) if '[' in text else text


def is_sql(text):
    text = plain(text)
    return bool(_VERB.match(text) and _SHAPE.search(text))


def dotted(tokens):
    """Names such as DM.qryLot.Open in a method, and those that follow WITH."""
    names, heads, i, head = set(), set(), 0, False
    while i < len(tokens):
        k = tokens[i].key
        if k in ('with', 'do'):
            head = k == 'with'
        elif word(tokens[i]):
            path = [k]
            while i+2 < len(tokens) and tokens[i+1].key == '.' and word(tokens[i+2]):
                path.append(tokens[i+2].key)
                i += 2
            path = tuple(path[1:] if path[0] == 'self' else path)
            names.add(path)
            if head:
                heads.add(path)
        i += 1
    return names, heads


def declared(method):
    """Parameters and local variables. They hide components of the same name."""
    keys = [t.key for t in method.tokens]
    names = set(method.params)
    for i in range(keys.index('begin') if 'begin' in keys else len(keys)):
        j = i-1
        while keys[i] == ':' and j > 0 and word(method.tokens[j]):
            names.add(keys[j])
            j -= 2 if keys[j-1] == ',' else j
    return names


class Design:
    """What the form file stores in one component."""
    def __init__(self, forms, part):
        self.part, source = part, forms.source(part)
        self.asks = source.name if source.name != part.name and source.form is part.form else ''
        self.linked = source.name != part.name or source.form is not part.form
        self.sql, self.more, self.names = (), [], {'table': (), 'procedure': ()}
        self.saves = [(t, ((t.value, t.places),)) for t in forms.saves(source)]
        self.standard = bool(_DATASET.fullmatch(part.cls))
        for role, t in forms.opens(source):
            if role != 'sql':
                name = forms.routine(source, t) if role == 'procedure' else t.value
                self.names[role] += ((name, t.places),)
            elif source is part and re.fullmatch(r'(?:sql|selectsql|commandtext)(?:\.strings)?', t.property.lower()):
                self.sql += ((t.value, t.places),)
            else:
                self.more.append((t, ((t.value, t.places),)))
        self.sql = tidy(self.sql)


class Method:
    """One implementation and what the reading found in it."""
    def __init__(self, path, name, start, end, tokens, info):
        self.path, self.name, self.start, self.end = path, name, start, end
        self.tokens, self.info = tokens, info
        self.leaf = name.rpartition('.')[2].casefold()
        self.params = list(info.args) if info else []
        self.defaults = info.defaults if info else {}
        self.result = ()
        self.uses = []      # every place that receives a text, in source order
        self.patterns = []  # statements in which a parameter supplies a table or routine name
        self.opens = set()  # components this method runs without setting their SQL
        self.left = {}      # component -> SQL that was set here and not run here
        self.saves = set()  # (form class, component) whose changed rows this method sends
        self.errors = []
        self.role = {}      # parameter -> 'sends', 'maybe' or 'shows'


class Walk:
    """Read one method in source order. Branches are read separately and joined."""
    def __init__(self, reader, method):
        self.reader, self.m = reader, method
        self.t = method.tokens
        self.k = [t.key for t in self.t]
        self.i = 0
        self.scopes, self.guards = [], []
        self.locals = set(method.params)
        self.nested = {}
        self.uses, self.errors, self.fields = [], [], defaultdict(tuple)
        self.opens, self.ran = set(), defaultdict(set)
        self.parts, self.whole = {}, set()
        self.designs = dict(reader.components(method))
        self.edits = defaultdict(set)       # component -> the kinds of rows this method starts

    # ---------------------------------------------------------------- structure
    def run(self):
        env = {p: (('\x02'+p+'\x02', frozenset()),) for p in self.m.params}
        for name, design in self.designs.items():
            self.place(name, design, env)
        head = next((i for i, k in enumerate(self.k) if k in delphi._METHOD), None)
        if head is None:
            return self
        self.i = head
        env = self.routine(env, self.m.leaf)
        self.m.result = tuple(v for v in env.get('result', ())+env.get('result.text', ()) if v[0] != HOLE)
        for key in list(env):
            if key.startswith('sum:'):
                self.close_parts(key, env)
            elif key.endswith('.text') and (self.owned(key[:-5]) or key[:-5] in self.m.params) and not key.startswith('sql:'):
                value = tuple(v for v in env[key] if _BESIDE.search(v[0]))
                self.use('property', key[:-5], 1, max((n for _, at in value for _, n in at), default=self.m.start), value)
        self.m.uses, self.m.errors = self.uses, self.errors
        self.m.opens, self.m.left = self.opens, {}
        for key, value in env.items():
            name = key[4:]
            value = tuple(v for v in value if v[0] not in self.ran[name] and is_sql(_PARAM.sub(HOLE, v[0]))) if key.startswith('sql:') else ()
            if name in self.designs:
                value = tuple(v for v in value if v not in self.designs[name].sql)
            if value and re.split(r'\W', name, maxsplit=1)[0] not in self.locals:
                self.m.left[name] = value
        self.m.patterns = [(u, *v) for u in self.uses for v in u['texts'] if named(v[0]) or u['kind'] == 'procedure' and _PARAM.search(v[0])]
        return self

    def routine(self, env, name):
        """Declarations, nested routines and the body share one scope."""
        self.i = delphi._semicolon(self.k, self.i)+1
        while self.i < len(self.k) and self.k[self.i] in delphi._DIRECTIVE:
            self.i = delphi._semicolon(self.k, self.i)+1
        section = ''
        while self.i < len(self.k):
            k = self.k[self.i]
            if k in ('begin', 'asm'):
                break
            if k in _SECTION:
                section = k
                self.i += 1
            elif k in delphi._METHOD and self.k[self.i-1] not in (':', '=', 'to', 'of'):
                self.inner(env)
                section = ''
            else:
                stop = delphi._semicolon(self.k, self.i)
                self.declare(section, self.t[self.i:stop], env)
                self.i = stop+1
        self.own = name
        env = self.statement(env, 0)
        return {k: v for k, v in env.items() if k != '!'}

    def inner(self, env):
        """A nested routine. Its SQL belongs to the method that contains it."""
        name = self.k[self.i+1]
        stop = delphi._semicolon(self.k, self.i)
        for part in self.header(self.t[self.i:stop]):
            env[part] = UNKNOWN
        outer = getattr(self, 'own', self.m.leaf), env.pop('result', None)
        ended = self.routine(dict(env), name)
        while self.i < len(self.k) and self.k[self.i] == ';':
            self.i += 1
        self.nested[name] = ended.pop('result', UNKNOWN)
        env.update({k: v for k, v in ended.items() if not k.startswith('sql:')})
        self.own = outer[0]
        if outer[1]:
            env['result'] = outer[1]

    @staticmethod
    def header(ts):
        a = next((i for i, t in enumerate(ts) if t.key == '('), None)
        if a is None:
            return []
        names = []
        for part in re.split(r';', ' '.join(t.key for t in ts[a+1:close(ts, a)])):
            left = part.partition(':')[0].split()
            names += [x for x in left if x not in ('const', 'var', 'out', ',')]
        return names

    def declare(self, section, ts, env):
        keys = [t.key for t in ts]
        if section in ('const', 'resourcestring') and '=' in keys:
            env[keys[0]] = self.reader.literal(self, ts, env)
        if section in ('var', 'const') and ':' in keys:
            self.locals.update(k for k in keys[:keys.index(':')] if k != ',')

    def until(self, stops):
        """Take tokens up to a stop word outside brackets."""
        a, depth = self.i, 0
        while self.i < len(self.k):
            k = self.k[self.i]
            if not depth and k in stops:
                break
            depth += (k in ('(', '[')) - (k in (')', ']'))
            self.i += 1
        return self.t[a:self.i]

    def skip(self, key):
        if self.i < len(self.k) and self.k[self.i] == key:
            self.i += 1

    def block(self, env, stops, depth):
        while self.i < len(self.k) and self.k[self.i] not in stops:
            before = self.i
            env = self.statement(env, depth+1)
            if self.i == before:
                self.i += 1
        return env

    def branch(self, env, guard, depth):
        self.guards.append(guard)
        env = self.statement(dict(env), depth+1)
        self.guards.pop()
        return env

    def statement(self, env, depth):
        if self.i >= len(self.k) or depth > MAX_NESTING:
            self.i = max(self.i, len(self.k) if depth > MAX_NESTING else self.i)
            return env
        k = self.k[self.i]
        if k == ';':
            self.i += 1
            return env
        if k == 'begin':
            self.i += 1
            env = self.block(env, ('end',), depth)
            self.skip('end')
            return env
        if k == 'asm':
            self.until(('end',))
            self.skip('end')
            return env
        if k == 'try':
            self.i += 1
            tried = self.block(dict(env), ('except', 'finally', 'end'), depth)
            handler = self.k[self.i:self.i+1] == ['except']
            self.i += 1
            if handler:
                caught = self.block(merge(env, tried), ('end',), depth)
                self.skip('end')
                return merge(tried, caught)
            env = self.block({x: v for x, v in tried.items() if x != '!'}, ('end',), depth)
            self.skip('end')
            return dict(env, **({'!': True} if '!' in tried else {}))
        if k == 'if':
            ends = []
            while True:         # ELSE IF chains can be very long
                self.i += 1
                test = self.until(('then', ';'))
                self.value(test, env)
                self.skip('then')
                text = self.source(test)
                ends.append(self.branch(env, text, depth))
                if self.k[self.i:self.i+1] != ['else']:
                    return merge(*ends, env)
                self.i += 1
                if self.k[self.i:self.i+1] != ['if']:
                    return merge(*ends, self.branch(env, 'NOT ('+text+')', depth))
        if k == 'case':
            self.i += 1
            subject = self.source(self.until(('of', ';')))
            self.skip('of')
            arms = []
            while self.i < len(self.k) and self.k[self.i] not in ('end', 'else'):
                label = self.source(self.until((':', ';', 'end')))
                if self.k[self.i:self.i+1] != [':']:
                    break
                self.i += 1
                arms.append(self.branch(env, subject+' = '+label, depth))
                self.skip(';')
            last = env
            if self.k[self.i:self.i+1] == ['else']:
                self.i += 1
                self.guards.append(subject+' = else')
                last = self.block(dict(env), ('end',), depth)
                self.guards.pop()
            self.skip('end')
            return merge(*arms, last)
        if k in ('for', 'while', 'with', 'on'):
            self.i += 1
            head = self.until(('do', ';'))
            self.skip('do')
            if k == 'on':
                return self.statement(env, depth+1)
            if k == 'with':
                outer = len(self.scopes)
                for part in commas(head):       # WITH A, B means WITH A do WITH B
                    self.scopes.append(self.scoped(self.flat(part)))
                env = self.statement(env, depth+1)
                del self.scopes[outer:]
                return env
            self.value([t for t in head if t.key != ':='], env)
            return merge(env, self.statement(dict(env), depth+1))
        if k == 'repeat':
            self.i += 1
            env = self.block(env, ('until', 'end'), depth)
            self.skip('until')
            self.value(self.until((';', 'end', 'else', 'until', 'except', 'finally')), env)
            return env
        if k in ('else', 'end', 'until', 'except', 'finally'):
            if k == 'else':     # the default part of an exception handler list
                self.i += 1
            return env
        self.simple(self.until((';', 'end', 'else', 'until', 'except', 'finally')), env)
        return env

    # -------------------------------------------------------------- expressions
    @staticmethod
    def flat(ts):
        name = ''.join(t.key for t in ts)
        return name[5:] if name.startswith('self.') else name

    @staticmethod
    def source(ts):
        text = ''
        for t in ts:
            text += ' ' if text and (word(t) or t.text[0] in "'<>=") and text[-1] not in '.(<>@' else ''
            text += t.text
        return text[:220]

    def scoped(self, name, count=0):
        first = re.split(r'[.(\[]', name, maxsplit=1)[0]
        if self.scopes and first in _MEMBERS and first not in self.locals:
            # WITH Q, Q.SQL: Add belongs to the string list, Open to the component.
            lists = [s for s in self.scopes if s.rpartition('.')[2] == 'sql']
            others = [s for s in self.scopes if s not in lists]
            return ((lists if first in _LISTS else others) or self.scopes)[-1]+'.'+name
        if self.scopes and self.designs and first not in self.locals:
            # WITH qryLot do Post belongs to the component. Delete(S, 1, 2) and a method of the unit do not.
            if first == name and (first in _AGAIN or _RUNS.match(first) or not count and (first in _SAVES or first in _EDITS)):
                scope = next((s for s in reversed(self.scopes) if s in self.designs), None)
                if scope and self.reader.member(self.m, name, count, self.designs[scope]):
                    return scope+'.'+name
            # WITH DM do qryLot.Open means DM.qryLot.
            path = re.split(r'[(\[]', name, maxsplit=1)[0].split('.')
            for scope in reversed(self.scopes):
                if any(scope+'.'+'.'.join(path[:n]) in self.designs for n in range(1, min(len(path), 3)+1)):
                    return scope+'.'+name
        return name

    def simple(self, ts, env):
        if not ts:
            return
        keys = [t.key for t in ts]
        if keys[0] in ('exit', 'abort', 'halt'):
            if len(ts) > 3 and keys[0] == 'exit':
                env['result'] = self.value(ts[2:-1], env)
            env['!'] = True
            return
        if keys[0] == 'raise':
            self.error(ts, env)
            env['!'] = True
            return
        if keys[0] == 'inherited':
            ts, keys = ts[1:], keys[1:]
        depth = 0
        for i, k in enumerate(keys):
            depth += (k in ('(', '[')) - (k in (')', ']'))
            if k == ':=' and not depth:
                return self.assign(ts[:i], ts[i+1:], env)
        if ts:
            self.value(ts, env, True)

    def assign(self, left, right, env):
        name = self.scoped(self.flat(left))
        line = left[0].line
        value = self.value(right, env)
        base, _, last = name.rpartition('.')
        prop, item = _PROPERTY.fullmatch(name), _LINE.fullmatch(name)
        # Q := DM.qryLot and Provider.DataSet := qryLot name another component.
        other = self.scoped(self.flat(right)) if last == 'dataset' or name in self.designs or self.designs and name in self.locals else ''
        if prop:
            env['sql:'+prop[1]] = value
        elif item and 'sql:'+item[1] in env:
            env['sql:'+item[1]] = self.edited(env['sql:'+item[1]], item[2], value)
        elif last in ('storedprocname', 'procedurename'):
            env['procedure:'+base] = ()
            self.use('procedure', self.source(left), 1, line, value)
        elif last == 'tablename' and base:
            env['table:'+base] = value
        elif last == 'dataset' and 'sql:'+other in env and not self.untouched(other, env):
            self.execute(other, self.source(left), line, env)     # a provider or data source opens it
        elif last == 'active':
            if base and right[:1] and right[0].key != 'false':
                self.execute(base, self.source(left), line, env)
        else:
            if name == self.own:
                name = 'result'
            env[name] = value
            if name in self.designs and name != other:      # from here on the name means something else
                del self.designs[name]
                for kind in ('sql:', 'table:', 'procedure:'):
                    env.pop(kind+name, None)
            if other in self.designs and name != other:
                self.designs[name] = self.designs[other]
                env.update({k+name: env[k+other] for k in ('sql:', 'table:', 'procedure:') if k+other in env})
            if base and last not in _DISPLAY and last != 'text' or last == 'text' and self.owned(base):
                self.use('property', self.source(left), 1, line, value)
            elif not base and name != 'result' and name not in self.locals:
                self.fields[name] += value

    def value(self, ts, env, statement=False):
        """Alternatives held by an expression. Calls inside it are reported as they are met."""
        parts, text, i = [], True, 0
        while i < len(ts):
            k = ts[i].key
            if k in ('+', '@', 'not'):
                i += 1
            elif k in _BINARY:
                text = False
                i += 1
            else:
                part, i = self.operand(ts, i, env, statement)
                parts.append(part)
        return join(parts) if parts and text else UNKNOWN

    def operand(self, ts, i, env, statement):
        t, start = ts[i], i
        if t.text[0] in "'#":
            text, lines = '', set()
            while i < len(ts) and ts[i].text[0] in "'#":
                if ts[i].text[0] == "'":
                    text += ts[i].text[1:-1].replace("''", "'")
                    lines.add((self.m.path, ts[i].line))
                    i += 1
                else:           # a control character such as #13#10
                    text += '\n'
                    i += 3 if ts[i+1:i+2] and ts[i+1].text == '$' else 2
            return ((text, frozenset(lines)),), i
        if t.text[0].isdigit():
            return ((t.text, frozenset()),), i+1
        if t.key == '[':
            j = close(ts, i)
            for part in commas(ts[i+1:j]):
                self.value(part, env)
            return UNKNOWN, j+1
        if t.key == '(':
            j = close(ts, i)
            value = self.value(ts[i+1:j], env)
            if ts[j+1:j+2] == [] or ts[j+1].key != '.':
                return value, j+1
            name, i = self.flat(ts[i:j+1]), j+1
        elif word(t):
            name, i = t.key, i+1
        else:
            return UNKNOWN, i+1
        value = None
        while i < len(ts):
            k = ts[i].key
            if k == '.' and i+1 < len(ts) and word(ts[i+1]):
                name, value, i = name+'.'+ts[i+1].key, None, i+2
            elif k == '^':
                i += 1
            elif k == '[':
                j = close(ts, i)
                name, value, i = name+self.flat(ts[i:j+1]), None, j+1
            elif k == '(':
                j = close(ts, i)
                args = commas(ts[i+1:j])
                full = self.scoped(name[5:] if name.startswith('self.') else name, len(args))
                value = self.call(full, self.source(ts[start:i]), args, t.line, env)
                name, i = name+self.flat(ts[i:j+1]), j+1
            else:
                break
        if value is None:
            full = self.scoped(name[5:] if name.startswith('self.') else name)
            value = self.refer(full, self.source(ts[start:i]), t.line, env, statement and i == len(ts))
        return value, i

    def read(self, name, env):
        prop = _PROPERTY.fullmatch(name)
        for key in (name, name+'.text', 'sql:'+prop[1] if prop else ''):
            if key in env:
                return env[key]
        value = self.stored(name)
        if value:
            return value
        if name in _LINEBREAK:
            return (('\n', frozenset()),)
        return None if name in self.locals else self.reader.shared(self, name)

    def refer(self, name, shown, line, env, statement):
        """A variable, a constant, a property or a routine without arguments."""
        base, _, last = name.rpartition('.')
        if last == 'clear' and base:
            prop = _PROPERTY.fullmatch(base)
            env['sql:'+prop[1] if prop else base+'.text'] = EMPTY
            return UNKNOWN
        if last == 'tostring' and base+'.text' in env:
            return env[base+'.text']
        if base in self.designs and last in _EDITS:
            self.edits[base].add(_EDITS[last])
        if base in self.designs and last in _SAVES:
            self.save(base, last, shown, line)
        elif not passive(last) and (statement or _EXECUTES.search(last)):
            if self.sends(base, last, env, shown):
                self.execute(base, shown, line, env)
            elif not base and 'sql.text' in env and last in _MEMBERS:
                self.use('component', shown, 1, line, env['sql.text'])
            elif base and last in _OPENS:
                self.opens.add(base)
        value = self.read(name, env)
        if value is None and name not in self.locals:
            self.supply(self.reader.target(self.m, name, 0), [], shown, line)
            value = self.returned(name, [], env)
        return value if value is not None else UNKNOWN

    def returned(self, name, args, env):
        """Text built by another routine, with this call's arguments in place."""
        if name in self.nested:
            return self.nested[name]
        target = self.reader.target(self.m, name, len(args))
        if target is None or not target.result:
            return None
        given = self.given(target, args)
        return tidy(v for text, lines in target.result for v in self.fill(text, lines, given))

    def given(self, target, args):
        found = dict(zip(target.params, args))
        for name in target.params[len(args):]:
            found[name] = self.value(target.defaults[name], {})
        return found

    @staticmethod
    def fill(text, lines, given):
        value = (('', lines),)
        for n, piece in enumerate(_PARAM.split(text)):
            value = join((value, given.get(piece, UNKNOWN) if n % 2 else ((piece, frozenset()),)))
        return value

    def supply(self, target, args, shown, line):
        """This call supplies the name that a helper puts into its own statement."""
        if target is None or target is self.m or not target.patterns:
            return
        given = self.given(target, args)
        for u, text, lines in target.patterns:
            values = [v for v in self.fill(text, lines, given) if _PARAM.search(v[0]) or HOLE not in v[0] or u['kind'] != 'procedure']
            if values:
                self.uses.append(dict(u, kind='procedure' if u['kind'] == 'procedure' else 'supply', via=shown, line=line, texts=values,
                                      origin=u.get('origin', u), shape=_PARAM.sub(HOLE, text), helper=target.name, guards=list(self.guards)))

    def call(self, name, shown, args, line, env):
        base, _, last = name.rpartition('.')
        if last == 'format' and args and base in ('', 'sysutils'):
            return self.template(args, env)
        values = [self.value(a, env) for a in args]
        if base in ('', 'sysutils', 'strutils'):
            if last == 'quotedstr':
                return join(((("'", frozenset()),), values[0] if values and HOLE not in str(values[0]) else UNKNOWN, (("'", frozenset()),)))
            if last in _SAME and values:
                return values[0]
            if last == 'concat':
                return join(values)
            if last in ('ifthen', 'iif') and len(values) == 3:
                return tidy(values[1]+values[2])
            if last in _REPLACES and len(values) > 2:
                return self.replaced(*values[:3])
            if last in ('adjustlinebreaks', 'wraptext') and values:
                return values[0]
            if last == 'appendstr' and len(args) == 2:
                env[self.flat(args[0])] = join((values[0], values[1]))
                return UNKNOWN
        if last in _LISTS and base:
            return self.collect(base, last, args, values, env)
        lines = _PROPERTY.fullmatch(base)
        if lines and last in _LOADS:
            env['sql:'+lines[1]] = UNKNOWN
        elif lines and last == 'delete' and args and 'sql:'+lines[1] in env:
            env['sql:'+lines[1]] = self.edited(env['sql:'+lines[1]], self.flat(args[0]), ((None, frozenset()),))
        target = self.reader.target(self.m, name, len(args))
        for n, value in enumerate(values):
            self.use('call', shown, n+1, line, value, target, len(args))
            component = self.scoped(self.flat(args[n]))
            if last in _NEUTRAL or quiet(shown):
                continue
            # A helper that opens its parameter, or a name such as OpenQuery that is defined elsewhere.
            runs = target.params[n] in target.opens if target and n < len(target.params) else bool(_EXECUTES.search(last))
            if runs and component in self.m.params:
                self.opens.add(component)
            if self.untouched(component, env) and any(is_sql(_PARAM.sub(HOLE, text)) for v in values for text, _ in v):
                self.replace(self.designs[component].sql)       # GetRec(qryLot, 'select ..') runs a text of its own
            elif 'sql:'+component in env and not self.untouched(component, env) or runs and component in self.designs:
                self.execute(component, shown, line, env)
        if base in self.designs and last in _SAVES:
            self.save(base, last, shown, line)
        elif not passive(last) and self.sends(base, last, env, shown) or base and last in _OPENS:
            self.execute(base, shown, line, env)
        self.supply(target, values, shown, line)
        self.gather(base, last, shown, args, values, line, target, env)
        found = self.returned(name, values, env)
        return found if found is not None else UNKNOWN

    @staticmethod
    def owned(name):
        """A string list property of a component, such as Lookup.SelectText. Memo lines are for display."""
        return '.' in name and name.rpartition('.')[2] not in _SHOWN_LISTS | _DISPLAY

    def gather(self, base, last, shown, args, values, line, target, env):
        """AddSQL(Q, 'select ..'); AddSQL(Q, 'from ..'): one object receives a statement in parts."""
        texts = [n for n, value in enumerate(values) if any(lines for _, lines in value)]
        if len(texts) != 1 or quiet(shown):
            return
        first = args[0]
        thing = base or (self.flat(first) if texts[0] and all(t.key == '.' or word(t) for t in first) else last)
        key, piece = 'sum:'+thing, values[texts[0]]
        if any(_VERB.match(text) for text, _ in piece):
            self.close_parts(key, env)
            env.pop(key, None)
        elif key not in env:
            return
        env[key] = join((env.get(key, EMPTY), piece, (('\n', frozenset()),)))
        self.parts[key] = shown, texts[0]+1, line, target, len(args)
        self.whole.update(text.strip() for text, _ in piece)

    def close_parts(self, key, env):
        """Report a statement that needed more than one part."""
        value = tuple(v for v in env.get(key, ()) if v[0].strip() not in self.whole and _BESIDE.search(v[0]))
        if value and key in self.parts:
            shown, position, line, target, count = self.parts[key]
            self.use('parts', shown, position, line, value, target, count)

    def collect(self, base, last, args, values, env):
        """String lists. Memo lines and combo box items are for display."""
        prop = _PROPERTY.fullmatch(base)
        if not prop and base.rpartition('.')[2] in _SHOWN_LISTS:
            return UNKNOWN
        key = 'sql:'+prop[1] if prop else base+'.text'
        if last == 'insert' and len(values) == 2 and key in env:
            env[key] = self.edited(env[key], self.flat(args[0]), values[1], False)
        elif last in ('add', 'append') and values or last == 'insert' and len(values) == 2:
            # Every item is a line of its own, also after Text := '...'.
            before = tuple((x+'\n' if x and x[-1] != '\n' else x, y) for x, y in env.get(key, EMPTY))
            env[key] = join((before, values[-1], (('\n', frozenset()),)))
        elif last in ('assign', 'addstrings') and values:
            env[key] = values[0]
        return UNKNOWN

    def template(self, args, env):
        """Format(text, [values]). Only values that are completely known are inserted."""
        a = args[1] if len(args) > 1 else []
        inner = commas(a[1:-1]) if a and a[0].key == '[' else []
        given = [self.value(x, env) for x in inner]
        out = []
        for text, lines in self.value(args[0], env):
            value, last, count = (('', lines),), 0, 0
            for m in _FORMAT.finditer(text):
                if m[2] == '%':
                    part = (('%', frozenset()),)
                else:
                    index = int(m[1]) if m[1] else count
                    count = index+1
                    part = given[index] if index < len(given) else UNKNOWN
                value = join((value, ((text[last:m.start()], frozenset()),), part))
                last = m.end()
            out.extend(join((value, ((text[last:], frozenset()),))))
        return tidy(out)

    # -------------------------------------------------------------- observations
    def use(self, kind, via, position, line, value, target=None, count=1):
        texts = [v for v in value if _PARAM.search(v[0]) or is_sql(v[0]) or kind in ('procedure', 'table') and v[0] not in (HOLE, '')]
        if texts:
            self.uses.append(dict(kind=kind, via=via, position=position, count=count, line=line, texts=texts,
                                  target=target, guards=list(self.guards)))

    def execute(self, base, via, line, env):
        value = env.get('sql:'+base, ()) or tuple(v for k, x in env.items() if re.fullmatch(re.escape(base)+r'\.\w*sql\w*(\.text)?', k) for v in x)
        design = self.designs.get(base)
        if design and design.asks:      # a client dataset sends what the query behind its provider holds
            other = base[:-len(design.part.name)]+design.asks if base.endswith(design.part.name) else ''
            if other in self.designs and not self.untouched(other, env):
                return self.execute(other, via, line, env)
            if other:
                self.opens.add(other)
        if design:
            for t, x in design.more:
                inner = 'sql:'+base+'.'+t.property.lower().rpartition('.commandtext')[0]
                if inner in env or any(base+'.'+k in env for k in self.spelled(t)):
                    value += env.get(inner, ())
                    self.replace(x)
                else:
                    value += x
            if not any(at & places for _, at in value for _, places in design.sql):
                self.replace(design.sql)
            for kind, given in design.names.items():
                self.replace(v for v in given if v not in env.get(kind+':'+base, ()))
        self.use('component', via, 1, line, value)
        self.ran[base].update(text for text, _ in value)
        if not any(is_sql(_PARAM.sub(HOLE, text)) for text, _ in value) or self.untouched(base, env):
            self.opens.add(base)    # the statement was set by another method
        for kind in ('table', 'procedure'):
            self.use(kind, via, 1, line, env.get(kind+':'+base, ()))

    # -------------------------------------------------------------- form files
    @staticmethod
    def place(name, design, env):
        """The values a component starts with. Statements of the method may replace or extend them."""
        if design.sql:
            env['sql:'+name] = design.sql
        for kind, value in design.names.items():
            if value:
                env[kind+':'+name] = value

    def replace(self, given):
        """This method runs the component with a value of its own instead of what the form holds."""
        for _, places in given:
            for place in places:
                self.reader.replaced[place].setdefault(self.m.name, self.m)

    @staticmethod
    def spelled(text):
        name = text.property.lower().removesuffix('.strings')
        return name, name+'.text', name+'.strings'

    def untouched(self, base, env):
        """The component still holds what the form file gave it."""
        design = self.designs.get(base)
        return bool(design) and env.get('sql:'+base, ()) == design.sql

    def sends(self, base, last, env, shown):
        """Does this member run the component? SQL that this method set itself needs less evidence."""
        if not self.untouched(base, env):
            return 'sql:'+base in env
        if last in _AGAIN or _EXECUTES.search(last):
            return True
        design = self.designs[base]
        if last in _FILES or design.standard:
            return False
        return bool(_REPORTS.match(last)) if design.linked else not quiet(shown)

    def save(self, base, last, via, line):
        """Post, Delete and ApplyUpdates send the statements stored for changed rows."""
        sent = _SAVES[last]
        if last == 'post' and self.edits[base]:     # Append .. Post in one method adds a row and changes none
            sent = self.edits[base]
        part = self.designs[base].part
        self.m.saves.update((part.form.cls, x.casefold()) for x in (part.name, part.refs.get('updateobject', '')) if x)
        for t, value in self.designs[base].saves:
            if t.group in sent or t.group == 'open':    # RefreshSQL reads the row again
                self.use('component', via, 1, line, value)

    @staticmethod
    def replaced(text, old, new):
        """StringReplace on a statement. Without a known search text the statement stays as it is."""
        if len(old) != 1 or not old[0][0] or HOLE in old[0][0] or _PARAM.search(old[0][0]):
            return text
        return tidy((x.replace(old[0][0], y), a | b if old[0][0] in x else a) for x, a in text for y, b in new)

    def stored(self, name):
        """A text property read back from a form component, such as Memo1.Text."""
        path = name.split('.') if self.designs else ()
        for n in range(len(path)-1, 0, -1):
            design = self.designs.get('.'.join(path[:n]))
            if design:
                rest = '.'.join(path[n:])
                return tuple((t.value, t.places) for t in design.part.texts.values()
                             if rest in self.spelled(t) or rest == 'text' and t.property.lower() == 'lines.strings')
        return ()

    @staticmethod
    def edited(old, index, new, replace=True):
        """SQL[3] := text, SQL.Insert(3, text) and SQL.Delete(3). With an unknown number nothing is removed."""
        out = []
        for text, at in old:
            rows = text.split('\n')
            n = int(index) if index.isdigit() and int(index) < len(rows) else None
            for piece, more in new:
                fresh = [] if piece is None else [piece]
                if n is None:
                    changed = rows[:-1]+([rows[-1]] if rows[-1] else [])+fresh+['']
                else:
                    changed = rows[:n]+fresh+rows[n+replace:]
                out.append(('\n'.join(changed), at | more))
        return tidy(out)

    def error(self, ts, env):
        """RAISE with a message. The identifier form is read by delphi_routes."""
        a = next((i for i, t in enumerate(ts) if t.key == '('), None)
        if a is None or not ts[a-1].key.startswith('create'):
            return
        args = commas(ts[a+1:close(ts, a)])
        if not args or not any(t.text[0] == "'" for t in args[0]):
            return
        value = self.template(args, env) if ts[a-1].key == 'createfmt' else self.value(args[0], env)
        text = ' '.join(_PARAM.sub(HOLE, value[0][0]).replace(HOLE, '⟨?⟩').split())[:300]
        if re.search(r'\w', text.replace('⟨?⟩', '')):
            self.errors.append(dict(line=ts[0].line, end=ts[-1].last, message=text, known='⟨?⟩' not in text and len(value) == 1,
                                    guard=self.guards[-1] if self.guards else None))


class Reader:
    """All Delphi methods of one snapshot."""
    def __init__(self, lines, symbols, engine):
        self.engine = engine
        self.methods, self.at = [], {}
        self.consts = defaultdict(dict)
        self.fields = defaultdict(tuple)
        self.busy = set()
        self.idle = []      # SQL that was set and is not run anywhere in its class
        self.forms = dfm.Forms(lines, engine, is_sql)
        self.designs, self.found = {}, {}
        self.openers, self.savers = {}, {}      # (form class, component) -> a method that opens it or sends its changed rows
        self.replaced = defaultdict(dict)       # lines of a form whose SQL a method replaces before running it
        self.units = defaultdict(set)
        info = {(m.path, m.start): m for m in engine.methods}
        wanted = defaultdict(list)
        for s in symbols:
            if s['kind'] == 'method' and s['path'].lower().endswith('.pas') and s.get('language', 'Delphi') == 'Delphi':
                wanted[s['path']].append(s)
        ignore = lambda *args: None
        for path, items in sorted(wanted.items()):
            tokens = delphi._lex('\n'.join(lines[path]), ignore)
            starts = [t.line for t in tokens]
            keys = [t.key for t in tokens]
            self.units[keys[1] if keys[:1] == ['unit'] else ''].add(path)
            items.sort(key=lambda s: (s['start'], -s['end']))
            for n, s in enumerate(items):
                body = self.cut(tokens, keys, bisect.bisect_left(starts, s['start']), s)
                others = []     # another parser reports nested routines on their own
                for o in items[n+1:]:
                    if o['start'] > s['end']:
                        break
                    if s['start'] < o['start'] and o['end'] <= s['end']:
                        others.append((o['start'], o['end']))
                if others:
                    body = [t for t in body if not any(a <= t.line <= b for a, b in others)]
                method = Method(path, s['name'], s['start'], s['end'], body, info.get((path, s['start'])))
                self.methods.append(method)
                self.at[path, s['start']] = method
            self.constants(path, tokens, keys, [(s['start'], s['end']) for s in items])

    @staticmethod
    def cut(tokens, keys, i, s):
        """Tokens of one method, even when several share a line."""
        leaf = s['name'].rpartition('.')[2].casefold()
        for i in range(i, len(tokens)):
            if tokens[i].line > s['end']:
                break
            if keys[i] in delphi._METHOD:
                name = keys[i+3] if keys[i+2:i+3] == ['.'] else keys[i+1] if i+1 < len(keys) else ''
                if name != leaf:
                    continue
                begin = delphi._own_body(keys, delphi._semicolon(keys, i)+1)[0]
                end = delphi._block_end(keys, begin) if begin is not None else None
                return tokens[i:end+1] if end is not None else [x for x in tokens[i:] if x.line <= s['end']]
        return []

    def constants(self, path, tokens, keys, methods):
        """Unit level constants and resource strings that contain text."""
        i = 0
        while i < len(tokens):
            if keys[i] not in ('const', 'resourcestring') or any(a <= tokens[i].line <= b for a, b in methods):
                i += 1
                continue
            i += 1
            while i+1 < len(tokens) and word(tokens[i]) and keys[i+1] in ('=', ':'):
                stop = delphi._semicolon(keys, i)
                if any(t.text[0] == "'" for t in tokens[i:stop]):
                    self.consts[path][keys[i]] = tokens[i:stop]
                i = stop+1

    def literal(self, walk, ts, env):
        """Value of `name = text` or of every element of a constant array."""
        keys = [t.key for t in ts]
        right = ts[keys.index('=')+1:]
        if 'array' in keys[:keys.index('=')] and right and right[0].key == '(':
            return tidy(v for part in commas(right[1:-1]) for v in walk.value(part, env))
        return walk.value(right, env)

    def shared(self, walk, name):
        """A constant of this unit or an imported one, else a field set elsewhere in the unit."""
        path = walk.m.path
        imports = walk.m.info.imports if walk.m.info else ()
        unit, _, short = name.rpartition('.')
        places = [path]+sorted(p for u in ([unit] if unit else imports) for p in self.units.get(u, ()))
        for place in places:
            ts = self.consts.get(place, {}).get(short)
            if ts and (place, short) not in self.busy:
                self.busy.add((place, short))
                try:
                    reader = Walk(self, Method(place, '', 0, 0, [], None))
                    return self.literal(reader, ts, {})
                finally:
                    self.busy.discard((place, short))
        return self.fields.get((path, name))

    def components(self, method):
        """Form components that a method names -> their stored values."""
        found = self.found.get(method) if method.tokens else {}
        if found is None:
            found = self.found[method] = {}
            names, heads = dotted(method.tokens) if self.forms.known and any(t.key in self.forms.known for t in method.tokens) else ((), ())
            hidden = declared(method) if names else ()
            for path in names:
                for n in range(1, min(len(path), 5)+1):
                    if path[n-1] not in self.forms.known and path[n-1] not in ('dataset', 'datasource'):
                        continue
                    for head in [(), *heads]:
                        name = '.'.join(head+path[:n])
                        part = self.forms.find(method, name, hidden) if name not in found else None
                        if part:
                            key = part.form.path, part.name
                            if key not in self.designs:
                                self.designs[key] = Design(self.forms, part)
                            found[name] = self.designs[key]
        return found

    def member(self, method, name, count, design):
        """After WITH qryLot: does this name belong to the component, or is it a routine that the method can call as well?"""
        found = self.engine.index.get(name, ())
        if any(not x.owner or x.path == method.path or x.owner.casefold() in self.forms.classes for x in found):
            return False        # a plain routine, or a method of a form
        # Not defined in this project: SendMessage(Handle, ..) or a routine of a shared library.
        return bool(found) or not count or name in _OWN or not design.standard

    def target(self, method, name, count):
        if not method.info:
            return None
        found, _ = self.engine.resolve(method.info, name, count)
        return self.at.get((found.path, found.start)) if found else None

    def read(self):
        """Read every method that may hold SQL. Read a method again when a name it uses gained text."""
        texts = {n for group in self.consts.values() for n in group} | _MEMBERS | {'raise'} | self.forms.known
        names = [frozenset(t.key for t in m.tokens) for m in self.methods]
        todo = [m for m, used in zip(self.methods, names) if used & texts or any('sql' in k for k in used) or
                any(t.text[0] == "'" and _HINT.search(t.text) for t in m.tokens)]
        for _ in range(ROUNDS):
            news = set()
            for m in todo:
                before = m.result, [p[1:] for p in m.patterns], m.opens.intersection(m.params)
                walk = Walk(self, m).run()
                if before != (m.result, [p[1:] for p in m.patterns], m.opens.intersection(m.params)):
                    news.add(m.leaf)
                for field, value in walk.fields.items():
                    value = tidy((_PARAM.sub(HOLE, x), y) for x, y in value)
                    if any(_HINT.search(x) for x, _ in value):
                        value = tidy(self.fields[m.path, field]+value)
                        if value != self.fields[m.path, field]:
                            self.fields[m.path, field] = value
                            news.add(field)
            todo = [m for m, used in zip(self.methods, names) if used & news]
            if not todo:
                break
        self.elsewhere()
        return self

    def elsewhere(self):
        """Forms often set the SQL of a component in one event and open it in another."""
        ran = defaultdict(dict)
        for m in self.methods:
            for name in m.opens:
                ran[m.path, m.name.rpartition('.')[0].casefold(), name].setdefault(m.name, m)
                part = self.components(m)[name].part if name in self.components(m) else None
                self.openers.setdefault((part.form.cls, part.name) if part else (m.name.rpartition('.')[0].casefold(), name), m.name)
            for key in m.saves:
                self.savers.setdefault(key, m.name)
        for m in self.methods:
            for name, value in m.left.items():
                found = [n for n, x in ran[m.path, m.name.rpartition('.')[0].casefold(), name].items() if x is not m]
                line = max((n for _, at in value for p, n in at if p == m.path and m.start <= n <= m.end), default=m.start)
                if not found:
                    self.idle.append((m, name, line))
                else:
                    m.uses.append(dict(kind='component', via=name+'.SQL', position=1, count=1, line=line, texts=list(value), target=None,
                                       guards=[], note='在 '+'、'.join(sorted(found)[:3])+' 執行'))


_COMMENT = re.compile(r"('(?:[^']|'')*')|--[^\n]*|/\*.*?(?:\*/|\Z)", re.S)


def repair(text):
    """Close what a missing part left open, so that the readable part can be parsed. Brackets in comments do not count."""
    if '--' in text or '/*' in text:
        text = _COMMENT.sub(lambda m: m[1] or ' '+'\n'*m[0].count('\n'), text)
    out, depth, quoted = [], 0, False
    for ch in text:
        if ch == "'":
            quoted = not quoted
        elif not quoted and ch in '()':
            if ch == ')' and not depth:
                continue
            depth += 1 if ch == '(' else -1
        out.append(ch)
    return ''.join(out)+("'" if quoted else '')+')'*depth


def scripted(tokens):
    """What EXEC runs in SQL Server: the texts of EXEC('select ..'+@X) and SP_EXECUTESQL, and the routines called by name."""
    tokens = list(tokens)
    keys = [t.key for t in tokens]
    texts, routines = [], []
    for i, key in enumerate(keys):
        if key not in ('EXEC', 'EXECUTE'):
            continue
        j = keys.index('=', i)+1 if keys[i+1:i+2] == ['@'] and '=' in keys[i+2:i+5] else i+1      # EXEC @RESULT = NAME
        j += keys[j:j+1] == ['PROCEDURE']       # Firebird
        name, end = plsql._name(keys, j) if j < len(keys) and word_key(keys[j]) else ('', j)
        inside = keys[j:j+1] == ['(']
        if inside or name.endswith('SP_EXECUTESQL'):
            start = stop = j+1 if inside else end
            depth = 0
            while stop < len(keys) and (depth or keys[stop] != ')' and (inside or keys[stop] not in (',', ';'))):
                depth += (keys[stop] == '(') - (keys[stop] == ')')
                stop += 1
            pieces = [query6.quoted(t.raw) for t in tokens[start:stop] if t.key != '+']
            texts.append(''.join(x if x is not None else HOLE for n, x in enumerate(pieces) if x is not None or not n or pieces[n-1] is not None))
        elif name and name != 'IMMEDIATE' and MARK not in name:
            routines.append(name)
    return texts, routines


def word_key(key):
    return bool(re.match(r'[^\W\d]|"', key))


def analyse(text):
    """Return (tables, statement level routines, functions in expressions, notes)."""
    text = repair(plain(text))
    verb = _VERB.match(text)[1].upper()
    call = re.match(r"[\s(]*(?:EXEC(?:UTE)?|CALL)\s+(?!IMMEDIATE)", text, re.I)
    truncate = query6._TRUNCATE.match(text)
    if truncate:
        name = truncate[1].replace('"', '').upper()
        return [] if MARK in name else [dict(kind='TRUNCATES', name=name, alias='', line=1)], [], [], []
    try:
        tokens = list(plsql._tokens(text[call.end():] if call else text))
    except ValueError:
        return [], [], [], ['SQL 字串不完整']
    texts, named = scripted(plsql._tokens(text) if call else tokens)
    if texts or named:
        found = [analyse(x) for x in texts if is_sql(x)]+([] if call else [_script(tokens, verb, text)])
        refs, routines, functions, notes = ([x for part in found for x in part[n]] for n in range(4))
        return refs, named+routines, functions, notes+(['動態 SQL，需核對執行期參數'] if texts else [])
    if call:
        name = plsql._name([t.key for t in tokens], 0)[0]
        return [], [name] if name and MARK not in name else [], [], []
    return _script(tokens, verb, text)


def _script(tokens, verb, text):
    found, made = dict(edges=[], gaps=[], rules=[], queries=[]), []
    plsql._effects(tokens, '', '', found, made)
    refs = [r for q in found['queries'] for r in q['refs'] if MARK not in r['name']]
    notes = [n for q in found['queries'] for n in q['reasons'] if not n.startswith('未找到')]
    made = [c for c in made if MARK not in c['dst']]
    block = verb in ('BEGIN', 'DECLARE')
    rows = {m[1].replace('"', '').upper() for m in _ROWS.finditer(text) if not _TRIM.search(text[:m.start()])} if any('表函式' in n for n in notes) else ()
    return refs, [c['dst'] for c in made if (c['dst'].upper() in rows if c.get('inline') else block)], [c['dst'] for c in made if c.get('inline')], notes


@functools.lru_cache(4096)
def named(text):
    """Does a parameter stand where the statement expects the name of a table or routine?"""
    text = _PARAM.sub(lambda m: 'CC_GIVEN_'+m[1]+'_', text)
    if 'CC_GIVEN_' not in text or not is_sql(text):
        return False
    refs, routines, functions, _ = analyse(text)
    return any('CC_GIVEN_' in n for n in [r['name'].upper() for r in refs]+routines+functions)


def accepted(methods, cfg):
    """Decide which receivers may send SQL. Follow parameters through local helpers."""
    names = {r['call'].casefold(): r['sql_arg'] for r in cfg.get('patterns', [])}
    reviewed = {(r['call'].casefold(), r['arity']): r['sql_arg'] for r in cfg.get('reviewed', []) if r.get('mode') != 'IGNORE'}
    ignored = {(r['call'].casefold(), r['arity']) for r in cfg.get('reviewed', []) if r.get('mode') == 'IGNORE'}
    declared = bool(names or reviewed)

    def role(u):
        """'sends' has evidence. 'maybe' is an unregistered receiver."""
        u = u.get('origin', u)
        if u['kind'] in ('component', 'procedure', 'table'):
            return 'sends'
        if u['kind'] == 'property':
            return 'maybe'
        parts = u['kind'] == 'parts'
        via = re.sub(r'\s', '', u['via']).casefold().removeprefix('self.')
        if (via, u['count']) in ignored:
            return 'shows'
        position = reviewed.get((via, u['count']), names.get(via))
        if position is not None:
            return 'sends' if position == u['position'] else 'shows'
        if u['target'] and u['position'] <= len(u['target'].params):
            found = u['target'].role.get(u['target'].params[u['position']-1]) or ('maybe' if parts else None)
            return 'shows' if found != 'sends' and quiet(u['via']) else found
        return 'shows' if quiet(u['via']) else 'maybe'

    order = [None, 'shows', 'maybe', 'sends']
    changed = True
    while changed:
        changed = False
        for m in methods:
            for u in m.uses:
                found = role(u)
                for p in {p for text, _ in u['texts'] for p in _PARAM.findall(text)}:
                    if order.index(found) > order.index(m.role.get(p)):
                        m.role[p] = found
                        changed = True

    def check(u):
        found = role(u)
        return found == 'sends' if declared else found != 'shows'
    return check, declared


_LOGIN = re.compile(r'password|pwd|connectionstring|user_?name|user id', re.I)


def unopened(reader, lines, out, consumed, record, direct):
    """SQL of components that no method was seen to run. The component itself becomes the source."""
    forms = reader.forms
    for form in forms.all:
        for name in form.parts:
            part = forms.part(form, name)
            stored = [(role, t) for role, t in forms.opens(part)]+[('sql', t) for t in part.texts.values() if t.group in dfm.SAVES]
            fresh = sorted(((role, t) for role, t in stored if t.path == form.path and not t.places & consumed), key=lambda x: x[1].first)
            title = form.shown+'.'+part.shown
            automatic = part.refs.get('active', '').lower() == 'true'
            if not automatic:
                for role, t in fresh:
                    who = sorted(reader.replaced.get((form.path, t.first), ()))
                    if who:
                        out['gaps'].append(dict(src=title, path=form.path, start=t.first, end=t.last, reason=title+' · '+'、'.join(who[:2])+
                            (' 等 '+str(len(who))+' 個方法' if len(who) > 2 else '')+' 會先換掉表單裡的 '+
                            {'sql': 'SQL', 'table': '資料表名稱', 'procedure': '程序名稱'}[role]+' 再執行，未建立關聯。'))
                fresh = [(role, t) for role, t in fresh if (form.path, t.first) not in reader.replaced]
            if not fresh:
                continue
            # The card quotes these rows. Never quote a login that stands between two statements.
            a, b = fresh[0][1].first, max(t.last for _, t in fresh)
            quoted = {n for _, t in fresh for n in range(t.first, t.last+1)}
            whole = not any(_LOGIN.search(lines[form.path][n-1]) for n in range(a, b+1) if n not in quoted)
            # The opening code of an inherited component often stands in the parent form.
            up, above, saver = form, None, None
            for _ in range(dfm.MAX_LINKS):
                up = forms.parent(up) if up else None
                above = above or up and reader.openers.get((up.cls, part.name))
                saver = saver or up and reader.savers.get((up.cls, part.name))
            for group in [fresh] if whole else [[x] for x in fresh]:
                first, last = group[0][1].first, max(t.last for _, t in group)
                holder = Method(form.path, title if whole else title+'.'+group[0][1].property.partition('.')[0], first, last, [], None)
                before = len(out['edges'])
                for role, t in group:
                    saving = t.group in dfm.SAVES or 'update' in part.cls
                    note = ('由父表單的 '+saver+' 儲存資料列時送出' if saving and saver else '儲存資料列時由元件送出' if saving else
                            '表單載入時自動開啟（Active = True）' if automatic else
                            '由父表單的 '+above+' 開啟' if above else '沒看到開啟這個元件的程式，可能由資料感知元件或共用程式開啟')
                    if role == 'sql':
                        record(holder, t.first, t.property, t.value, t.places, [], ['表單元件 '+part.type+' 的 SQL', note])
                        continue
                    found = object_name(forms.routine(part, t) if role == 'procedure' else t.value)
                    if found:
                        direct(holder, t.first, role, found, t.places)
                if len(out['edges']) > before:
                    out['symbols'].append(dict(path=form.path, start=first, end=last, name=holder.name, kind='component', language='Delphi'))
                    out['forms'].add(form.path)


def object_name(text):
    """A table or routine name on its own, as [LOT], "LOT", SCHEMA.LOT or ROUTINE;1. Anything unknown gives none."""
    name = re.sub(r'["\[\]]|;\s*\d+\s*$', '', text.strip()).upper()
    return name if MARK not in name and re.fullmatch(r'[^\W\d][\w$#]*(?:\.[^\W\d][\w$#]*){0,3}', name) else ''


def recover(lines, symbols, engine, flows, cfg, resolve, linked):
    """Statements, table links, routine links and raised messages that the text shows."""
    reader = Reader(lines, symbols, engine).read()
    check, declared = accepted(reader.methods, cfg)
    proven, near = [], defaultdict(set)     # flows by the line of their call and of every literal they carry
    for n, f in enumerate(flows):
        who = {f['src']} | {s['symbol'] for s in f['steps']} | {s['symbol'] for s in f['route']}
        at = {(s['path'], s['line']) for s in f['steps'] if s['kind'] == 'literal'}
        proven.append((f, who, at))
        for place in at | {(f['path'], f['line'])}:
            near[place].add(n)
    out = dict(edges=[], queries=[], errors=[], gaps=[], recovered=set(), symbols=[], forms=set())
    consumed, shown_rows = set(), set()

    def proof(m, first, last, literals, name):
        """Evidence has to show the name. For a component that may be the text in the form file."""
        held = sorted(x for x in literals if x[0] != m.path and x[0].lower().endswith('.dfm'))
        shown = re.compile(r'(?<![\w$#])'+re.escape(name.rpartition('.')[2])+r'(?![\w$#])', re.I)
        if not held or any(shown.search(row) for row in lines[m.path][first-1:last]):
            return {}
        # The rows of one statement. Two components can stand far apart, with a login between them.
        parts = []
        for path, n in held:
            if parts and parts[-1][0] == path and parts[-1][2] == n-1:
                parts[-1][2] = n
            else:
                parts.append([path, n, n])
        path, start, end = next((x for x in parts if any(shown.search(row) for row in lines[x[0]][x[1]-1:x[2]])), parts[0])
        out['forms'].add(path)
        return dict(proof=dict(path=path, start=start, end=end))

    def direct(m, line, kind, name, literals):
        """A table or a routine that a component names without SQL."""
        found = resolve(name) if kind == 'procedure' else ''
        kind, name, literal = ('DB_CALL', found or name, name) if kind == 'procedure' else ('READS', name, None)
        consumed.update(literals)
        if (m.path, m.name, kind, name) in linked:
            return
        linked.add((m.path, m.name, kind, name))
        x = dict(src=m.name, path=m.path, start=line, end=line, kind=kind, dst=name, **proof(m, line, line, literals, literal or name))
        if kind == 'DB_CALL':
            x.update(literal=literal, resolution='candidate' if found else 'unresolved')
        else:
            x.update(resolution='candidate', text=True)
        out['edges'].append(x)

    def record(m, line, via, text, literals, guards, notes, shape=None):
        text = _PARAM.sub(HOLE, text)
        close_by = sorted(set().union(*(near.get(place, ()) for place in {(m.path, line), *literals})))
        for f, who, at in (proven[n] for n in close_by):
            same = f['path'] == m.path and f['line'] == line and f['call'].casefold() == via.casefold()
            if f['state'] == 'LINKED' and m.name in who and literals and literals <= at or f['state'] == 'EXCLUDED' and same:
                return consumed.update(literals)
        refs, routines, functions, issues = analyse(text)
        # What the helper shows without this call belongs to the helper itself.
        base = analyse(shape) if shape else ([], [], [], [])
        seen = {(r['kind'], r['name']) for r in base[0]} | set(base[1]+base[2])
        targets = []
        for name in dict.fromkeys(routines+functions):
            found = resolve(name)
            if name not in seen and (found or name in routines):
                targets.append((found or name, name, bool(found)))
        fresh = [r for r in refs if (r['kind'], r['name']) not in seen and (m.path, m.name, r['kind'], r['name']) not in linked]
        # A query or a change without any table was not understood. A block may have none.
        lost = not refs and not targets and not routines and not shape and 'DUAL' not in text.upper() and (
            issues or HOLE in text or not re.match(r'[\s(]*(?:BEGIN|DECLARE|CALL|EXEC)', plain(text), re.I))
        # Say so once. The tracer may have reported the same call already.
        lost = lost and not any(proven[n][0]['state'] in ('PENDING', 'UNRESOLVED') and
                                (proven[n][0]['path'], proven[n][0]['line']) == (m.path, line) for n in close_by)
        held = sorted(x for x in literals if x[0].lower().endswith('.dfm'))
        # A form keeps many statements on the same table. Show each of them once per method.
        again = bool(held and refs) and (m.path, m.name, text, *held[:1]) not in shown_rows
        if not fresh and not targets and not lost and not again:
            return consumed.update(literals if refs else ())
        shown_rows.add((m.path, m.name, text, *held[:1]))
        consumed.update(literals)
        own = [n for p, n in literals if p == m.path and m.start <= n <= m.end]
        first = min(own+[line])
        last = max(own+[line])
        if lost:
            out['gaps'].append(dict(src=m.name, path=m.path, start=line, end=last,
                                    reason=m.name+' · '+via+' · 看得出是 SQL，資料表由執行期決定或無法解析。'))
        where = dict(src=m.name, path=m.path, start=line, end=last, evidence_start=first)
        held = [x for x in held if x[0] != m.path]
        if held:
            notes = notes+['SQL 寫在表單檔 '+held[0][0]+' 第 '+str(held[0][1])+' 行']
            out['forms'].update(p for p, _ in held)
        reasons = [NOTE]+notes+list(dict.fromkeys(issues))
        if HOLE in text:
            reasons.append('含執行期參數或未解析的字串片段')
        out['queries'].append(dict(file=m.path, line=line, lines=own, form=[list(x) for x in held], method=m.name, target=via, sql=text.replace(HOLE, '⟨?⟩')[:MAX_TEXT],
                                   refs=refs, status='candidate' if refs or targets else 'unresolved', reasons=reasons, conditions=guards))
        for r in {(r['kind'], r['name']): r for r in fresh}.values():
            linked.add((m.path, m.name, r['kind'], r['name']))
            out['edges'].append(dict(where, kind=r['kind'], dst=r['name'], resolution='candidate', text=True,
                                     **proof(m, first, last, literals, r['name'])))
        for name, literal, known in targets:
            if (m.path, m.name, 'DB_CALL', name) not in linked:
                linked.add((m.path, m.name, 'DB_CALL', name))
                out['edges'].append(dict(where, kind='DB_CALL', dst=name, literal=literal, resolution='candidate' if known else 'unresolved',
                                         **proof(m, first, last, literals, literal)))
        for n in close_by:
            f, who, at = proven[n]
            if f['state'] in ('PENDING', 'UNRESOLVED') and f['path'] == m.path and (at & literals or f['line'] == line and f['src'] == m.name):
                out['recovered'].add(n)

    for m in reader.methods:
        for u in m.uses:
            if not check(u):
                continue
            for text, literals in u['texts']:
                if u['kind'] in ('procedure', 'table'):
                    name = object_name(text)
                    if name:
                        direct(m, u['line'], u['kind'], name, literals)
                elif is_sql(_PARAM.sub(HOLE, text)):
                    note = ['元件尚未登錄，請確認用途'] if u.get('origin', u)['kind'] in ('call', 'property', 'parts') and not declared else []
                    if u['kind'] == 'parts':
                        note.append('SQL 由多次呼叫組成')
                    if u.get('note'):
                        note.append(u['note'])
                    if u['kind'] == 'supply':
                        note.append('SQL 寫在 '+u['helper']+'，名稱由這裡傳入')
                    record(m, u['line'], u['via'], text, literals, u['guards'], note, u.get('shape'))
        for e in m.errors:
            out['errors'].append(dict(e, src=m.name, path=m.path))
    unopened(reader, lines, out, consumed, record, direct)
    for m, name, line in reader.idle:
        out['gaps'].append(dict(src=m.name, path=m.path, start=line, end=line,
                                reason=m.name+' · '+name+' 設定了 SQL，但同一類別沒看到執行，未建立關聯。'))
    if not declared:
        # A routine that only builds SQL. Its caller may live in another repository.
        shown = {x for f, _, at in proven for x in at}
        for m in reader.methods:
            for text, literals in m.result:
                own = sorted(n for p, n in literals if p == m.path and m.start <= n <= m.end)
                if own and is_sql(_PARAM.sub(HOLE, text)) and not literals & (consumed | shown):
                    record(m, own[0], 'Result', text, literals, [], ['SQL 字串未追蹤到資料庫呼叫'])
    return out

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
import itertools
import re
from collections import Counter, defaultdict
import dataflow
import delphi
import dfm
import oracle_sql
import plsql
import query6

HOLE = oracle_sql.UNKNOWN
MARK = HOLE.strip('_')      # part of every name that contains an unknown piece
MORE = query6.MORE
BEFORE = '__CC_BEFORE__'    # the SQL that a component held before the method started
START = '\x04'      # SQL.Add('SELECT ..') begins a statement, so it stands for nothing. A caller that has set a part of it knows better.
MAX_TEXT = 128000
MAX_NESTING = 120
MAX_INSIDE = 6              # nested routines that call each other
MAX_EXPANDED = 500         # calls of nested routines that are read for one method
TOGETHER = 4                # rounds in which a method tells its callers which texts belong together
ROUNDS = 12                 # methods that build on the text of others, one after the other
MAX_GROWTH = 2048           # characters that a method may tell the others when they get more in every round
MAX_LISTED = 1000           # statements at one place. Methods that call each other can put together any number of them
NOTE = '依字串內容還原，需核對實際執行路徑'
NO_QUERY = '執行的語句不是可解析的查詢或增刪改'
NO_NAME = {'table': '資料表名稱由執行期決定或無法解析', 'procedure': '程序名稱由執行期決定或無法解析'}

# A value is a tuple of alternatives. Each one is (text, source lines of its literals).
UNKNOWN = ((HOLE, frozenset()),)
EMPTY = (('', frozenset()),)
NOT_SET = ((BEFORE, frozenset()),)        # a component as another method has left it

_PARAM = re.compile('\x02(\\w+)(?::\\w+)?\x02')       # with the functions that the method applies to it, see query6.later
_LEADS = re.compile('\\s*'+_PARAM.pattern+'(?=.*\\S)', re.S)     # a parameter in front of other text
_FIELD = re.compile('\x03([^\x03]+)\x03')        # what a field or a variable of the unit holds when the method starts
# A change of one line that cannot be made yet: = + or -, its place, and how many new lines follow.
# It waits for the text of another method. With ? for a place nobody can tell which line it is.
_CHANGE = '\x02#{}{}:{}\x02'
_WAITS = re.compile('\x02#([=+-])(count)?([+-]?\\d+):(\\d+)\x02\n')
_ASIDE = re.compile('\x02#[^\x02]*:(\\d+)\x02')
_FIRST = re.compile('\\A'+BEFORE+'\n\x02#=0:(\\d+)\x02\n([^\n]*\n)')
_GONE = re.compile('\x02#(?![+])[^\x02]*\x02')
_GIVEN = re.compile('[\x02\x03][^\x02\x03]+[\x02\x03]')
_LINES = re.compile(r'^[ \t]*'+HOLE+r'[ \t]*(?:\n[ \t]*'+HOLE+r'[ \t]*)+$', re.M)     # lines of which nothing is known
_HEAD = re.compile(r'(?:\w+:)*([^.\[(]*)')       # sql:qry.x and qry.text are about QRY
_PROPERTY = re.compile(r'(.+?)\.(sql|selectsql|commandtext)(?:\.(?:text|strings|lines))?')
_SQL_LINES = re.compile(r'(.+)\.(?:select)?sql')
_LINE = re.compile(r'(.+?)\.(?:sql|selectsql|commandtext)(?:\.(?:strings|lines))?\[(.*)\]')
_FORMAT = re.compile(r'%(?:(?:(\d+):)?(-?)(\d+|\*)?(?:\.(\d+|\*))?([sdufegnmxp])|(%))', re.I)
_BLANK = re.compile(r'(?:\s|--[^\n]*\n|/\*.*?\*/|'+HOLE+')*', re.S)       # what can stand in front of a statement
_INSIDE = re.compile(r'(?:[(;]|\b(?:UNION(?:\s+ALL)?|MINUS|INTERSECT|EXCEPT|AS|BEGIN|INTO\s+[\w$#.]+))\s*\Z', re.I)
_VERB = re.compile(r'[\s(]*(?:(?:--[^\n]*\n|/\*.*?\*/)\s*)*(SELECT|WITH|INSERT|UPDATE|DELETE|MERGE|TRUNCATE|BEGIN|DECLARE|CALL|EXEC(?:UTE)?)\b', re.I | re.S)
# Other statements. ALTER TABLE .. can go on with DROP COLUMN in a line of its own.
_COMMAND = re.compile(r'\s*(?:(?:ALTER|DROP)\s+(?!COLUMN|CONSTRAINT|PRIMARY|UNIQUE|FOREIGN|PARTITION)|(?:CREATE|GRANT|REVOKE|RENAME|TRUNCATE|ANALYZE|COMMIT|ROLLBACK|'
                      r'SAVEPOINT|PURGE|EXPLAIN|DBCC|COMMENT\s+ON|LOCK\s+TABLE)\b)', re.I)
_BEGINS = re.compile(BEFORE+r'\n?(?='+_VERB.pattern+'|'+_COMMAND.pattern+')', re.I | re.S)
_N = r'["\w$#.@]+'
# A message can start with "Update" or "Select". Require the rest of a statement as well.
_SHAPE = re.compile(rf'\bSELECT\b.+?\bFROM\b|\bINSERT\s+(?:ALL|FIRST|INTO)\b|\bUPDATE\s+{_N}(?:\s+\w+)?\s+SET\b|\bMERGE\s+INTO\b|'
                    rf'\bDELETE\s+(?:FROM\s+)?{_N}(?:\s+\w+)?\s*(?:\Z|;|\n|WHERE\b)|\bTRUNCATE\s+TABLE\s+\w|'
                    rf'\b(?:BEGIN|DECLARE)\b.*;|\b(?:CALL|EXEC(?:UTE)?)\s+(?:@\w+\s*=\s*)?["\w$#]+[.(;\s]*|\bEXEC(?:UTE)?\s*\(\s*[@N\']', re.I | re.S)
# Parts end with a line break. A list of single keywords never puts a name beside one.
_BESIDE = re.compile(r'\b(?:FROM|JOIN|INTO|UPDATE|TABLE)[ \t]+["\w\[]', re.I)
_NAMES = re.compile(r'\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\b', re.I)
_HINT = re.compile(r"(?:\b|(?<=__))(?:select|insert|update|delete|merge|truncate|begin|declare|call|exec|execute)(?:\b|(?=__))", re.I)     # also beside a mark
_EXECUTES = re.compile(r'open|exec|run|query|send|call|fetch|submit|post', re.I)
_DOTTED = re.compile(r'[^\W\d]\w*(?:\.\w+)*')
_WORDS = re.compile(r'[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+')

# Two names never stand side by side in a method, except for these.
_RESERVED = frozenset('''absolute and array as asm at begin case class const constructor destructor div do downto else end except external file
 finally for function generic goto if in index inherited initialization finalization inline interface is label message mod name nil not object of on operator
 or out packed procedure raise record repeat resourcestring set shl shr specialize string then threadvar to try type until uses var while with xor'''.split())
_SETTINGS = r'(?:connection|database|session|server|type|param|dialect|monitor)'       # Q.SQLConnection holds no text
_OTHER = re.compile(r'\s*[A-Z]+\s+\S', re.I)        # any other command of two words or more
_TAIL = re.compile(r'\s*(?:'+HOLE+r'\s*)?(AND|OR|WHERE|UNION)\b.*?\bSELECT\b.+?\bFROM\b', re.I | re.S)
# Session settings in front of the statement that matters.
_PRELUDE = re.compile(r'\s*(?:SET\s+(?!\w+\s*=)[^\n;=]*|(?:START|BEGIN)\s+TRAN(?:SACTION)?|USE\s+\w+|ALTER\s+SESSION\b[^\n;]*)\s*(?:;|\n)', re.I)
# &TABLE, %TableName and !where are macros that a component fills in. %s is left for Format.
_MACRO = re.compile(r"""('(?:[^']|'')*')|(?<![\w"\])])[&%!]{1,2}[^\W\d]\w*|(?<=\w)%(?:\d+:)?[sd](?!\w)""")
# FROM ROUTINE(:X) and FROM TABLE(PKG.ROUTINE(:X)) read the rows that a routine returns.
_ROWS = re.compile(r'\b(?:FROM|JOIN)\s+(?:TABLE\s*\(\s*)?("?[^\W\d][\w$#."]*)\s*\(', re.I)
_TRIM = re.compile(r'\b(?:TRIM|EXTRACT|SUBSTRING|OVERLAY)\s*\([^()]*\Z', re.I)      # TRIM(BOTH ' ' FROM UPPER(X))
_UPSERT = re.compile(r'\bUPDATE\s+OR\s+INSERT\s+INTO\b|\bINSERT\s+OR\s+(?:REPLACE|IGNORE)\s+INTO\b|\bINSERT\s+IGNORE\s+INTO\b|\A\s*REPLACE\s+INTO\b', re.I)
# dataflow.py writes :CC_VALUE_1 for a value that is only known at run time.
_VALUE = re.compile(r"'(?:[^']|'')*'|"+HOLE+r"|\x01|:CC_VALUE_\d+|⟨\?⟩", re.I)
_BRACKET = re.compile(r'(?<![\w\])"])\[([^\[\]"\n]+)\]')

_BINARY = set('- * / = < > and or xor div mod shl shr in is as'.split())
_SAME = set('string ansistring widestring unicodestring pchar pansichar pwidechar'.split())
_CHANGES = {'uppercase': 'UPPER', 'ansiuppercase': 'UPPER', 'lowercase': 'LOWER', 'ansilowercase': 'LOWER',
            'trim': 'TRIM', 'trimleft': 'LTRIM', 'trimright': 'RTRIM'}
_BLANKS = ''.join(map(chr, range(33)))      # Trim removes control characters as well
_CUTS = {'delete': 0, 'setlength': 0, 'insert': 1}      # which argument they change
_NEW_LIST = re.compile(r't\w*stringlist\.create(?:\(.*\))?')
_CREATES = re.compile(r't\w*(?:query|sql)\.create(?:\(.*\))?')
_LINEBREAK = {'slinebreak', 'crlf', 'slinefeed'}
_STRINGS = {'string', 'ansistring', 'widestring', 'unicodestring', 'shortstring'}
_NUMBERS = set('''integer longint smallint shortint byte word cardinal longword int64 uint64 nativeint real single double extended
 comp currency boolean bytebool wordbool longbool tdatetime tdate ttime'''.split())
_LETTERS = {'char', 'ansichar', 'widechar'}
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
_FIRST_CALLS = {'create', 'formcreate', 'datamodulecreate', 'afterconstruction', 'loaded'}      # these run before all others
_FILES = _LOADS | {'savetofile', 'savetostream'}
# Assigned(qryLot.BeforeOpen) and OnExecute name an event. Reading it runs nothing.
_EVENT = re.compile(r'(?:before|after|on)(?:open|close|exec|run|query|send|call|fetch|submit|post|insert|edit|delete|cancel|update|apply|scroll|refresh)')
# Members of the usual datasets that take arguments. WITH qryLot do SendMessage(Handle, ..) is no member.
_OWN = _OPENS | _AGAIN | set(_SAVES) | set(_EDITS) | {'execdirect', 'executedirect', 'openorexecute', 'fetchall', 'executeall', 'executescript'}
_FLAG_SET = re.compile(r'\[(?:(?:sysutils\.)?rf(?:replaceall|ignorecase)(?:,(?:sysutils\.)?rf(?:replaceall|ignorecase))*)?\]')
_REPLACES = {'stringreplace', 'ansireplacestr', 'ansireplacetext', 'replacestr', 'replacetext'}
# Functions that give a part of a text, or another order of it, and the same as members of a string.
_PIECES = set('copy leftstr rightstr midstr leftbstr rightbstr midbstr ansileftstr ansirightstr ansimidstr reversestring ansireversestring stuffstring dupestring'.split())
_STRING_MEMBERS = set('replace substring remove insert trim trimleft trimright trimend trimstart toupper tolower toupperinvariant tolowerinvariant padleft padright'.split())
_DATASET = re.compile(r't\w*(?:query|dataset|table|proc|sql|command)')
# Properties that show or store a text instead of sending it.
_DISPLAY = set('caption hint title simpletext displaylabel displayname name filename filter asstring aswidestring value'.split())
_SHOWN_LISTS = {'lines', 'items', 'strings', 'tabs', 'picklist'}
_QUIET = set('''log logger logging trace tracer debug metrics print preview format audit display show cache record msg message
 messages dialog dlg warn warning alert confirm ask prompt hint caption assert status'''.split())
_ACTIVE = {'sql', 'query', 'exec', 'execute', 'recordset'}
_FETCH = {'get', 'open', 'load', 'fetch', 'find', 'read', 'select', 'query', 'exists'}
_RUNTIME = delphi._STRINGS | set('write writeln savetofile outputdebugstring freeandnil assigned indexof'.split())
# Functions that never fail.
_SURE = delphi._STRINGS | set('''inttostr inttohex floattostr currtostr booltostr datetostr timetostr datetimetostr formatdatetime formatfloat now date time
 ord chr high low inc dec odd round trunc abs min max string ansistring pchar assigned showmessage beep freeandnil free destroy release close
 disablecontrols enablecontrols beginupdate endupdate'''.split())


@functools.lru_cache(8192)
def words(name):
    return {w.lower() for w in _WORDS.findall(name.replace('RecordSet', 'Recordset'))}


def active(call):
    found = words(call.rpartition('.')[2])
    return bool(found & _ACTIVE or found & {'record', 'records'} and found & _FETCH)


@functools.lru_cache(8192)
def quiet(call):
    """Logging, previews, messages and string functions never prove that SQL is sent."""
    base, _, last = call.rpartition('.')
    return last.lower() in _RUNTIME or not active(call) and bool((words(base) | words(last)) & _QUIET)


@functools.lru_cache(8192)
def passive(last):
    """Members that never run a component: rows, cursor, parameters, and events that are only read."""
    return last in _NEUTRAL or bool(_EVENT.match(last))


def tidy(values):
    """Merge equal alternatives. Every different text is a path of its own."""
    values, found = tuple(values), {}
    if len(values) == 1 and '__CC_' not in values[0][0] and len(values[0][0]) <= MAX_TEXT:
        return values
    for text, lines in values:
        short = query6.single(text) if len(text) <= MAX_TEXT else HOLE
        text = text if short is text else query6.along(short, text)
        if text in found:
            text, lines = query6.either(found[text][0], text), found[text][1] | lines
        found[text] = text, lines
    if len(found) <= query6.MAX_PAIRS and query6.weight(found) <= query6.MAX_SIZE:
        return tuple(found.values())
    return tuple((t, found[t][1] if t in found else frozenset()) for t in query6.fit([text for text, _ in found.values()]))


def pair(left, right, change=lambda a, b: a+b):
    """Every text that one path can make of an alternative of LEFT and one of RIGHT."""
    pairs, whole = query6.product(left, right)
    return tidy([(query6.along(change(a, b), a, b), x | y) for (a, x), (b, y) in pairs]+[(MORE, frozenset())]*(not whole))


def join(parts):
    return functools.reduce(pair, parts) if parts else EMPTY


def bare(value):
    """Without the branches of this method. Another method, or another call, makes choices of its own."""
    return tuple((str(text), lines) for text, lines in value)


def signed(value):
    """What a caller depends on: every text with its lines and the branches that lead to it."""
    return frozenset((text, lines, tuple(frozenset(way.items()) for way in getattr(text, 'ways', ()))) for text, lines in value)


def field(name):
    """The value of a field before this method sets it. The caller, or the other methods, supply it."""
    return (('\x03'+name+'\x03', frozenset()),)


def settle(value, find):
    """Put what FIND knows about a field into the texts that mention it. The marks in what is put in are about an earlier time."""
    for name in dict.fromkeys(n for text, _ in value for n in _FIELD.findall(text)):
        mark = '\x03'+name+'\x03'
        value = tidy([v for v in value if mark not in v[0]]+
                     list(pair([v for v in value if mark in v[0]], find(name), lambda a, b: a.replace(mark, aside(b)))))
    return tuple((query6.along(text.replace('\x05', '\x03'), text), at) for text, at in value) if any('\x05' in text for text, _ in value) else value


def aside(text):
    """Marks that wait until all others have got their values."""
    return text.replace('\x03', '\x05')


def unread(text):
    """Nobody can tell what this runs: the text, or the beginning of it, is only known at run time."""
    return MORE in text or text.lstrip().startswith((HOLE, BEFORE, '\x02#'))


def command(text, component):
    """Is this something to run, although it is no query? A component also takes a single word, such as COMMIT or the name of a routine."""
    return bool(re.match(r'\s*(?!__CC_)(?:[^\W\d]|["[{])', query6._COMMENT.sub(lambda m: m[1] or ' ', text)) if component else _OTHER.match(text))


def compose(value, before, free=False):
    """The SQL of a component after a routine that keeps, extends or replaces what was there."""
    kept = [v for v in value if BEFORE in v[0] or START in v[0]]
    ends = lambda b: '' if b[-1:] in ('', '\n', START) else '\n'      # no empty line may come in between
    follow = lambda a, b: caught_up(re.sub(BEFORE+'(\n?)', lambda m: b+(m[1] and ends(b)), a.replace(START, START if b == BEFORE else b+ends(b))), free)
    return tidy([v for v in value if v not in kept]+[*pair(kept, before, follow)]*bool(kept))


def begun(value):
    """What runs in this method. Nobody has seen anything in front of a statement that begins here, as long as its first line stays."""
    def whole(text):
        rest = text.replace(START, '')
        return query6.along(rest if rest == text or _VERB.match(rest) or _COMMAND.match(rest) or query6._OPEN.match(rest.lstrip()) else BEFORE+'\n'+rest, text)
    return tidy((whole(text), lines) for text, lines in value) if any(START in text for text, _ in value) else value


def visible(text):
    """Every mark stands for an unknown part, and lines that nobody knows for one of them."""
    text = _GIVEN.sub(HOLE, text).replace(BEFORE, HOLE).replace(MORE, HOLE)
    return _LINES.sub(HOLE, text) if text.count(HOLE) > 1 else text


def lines_of(text):
    rows = text.split('\n')
    return rows[:-1] if rows[-1] == '' else rows


def put(text, op, end, n, piece, free):
    """Change line N of a text, counted from the END or the beginning: = replaces it, + puts one in front of it, - deletes it."""
    first, text = START*text.startswith(START), text.replace(START, '')
    rows, take, new = lines_of(text), op != '+', [] if piece is None else piece.split('\n')
    # The lines of an earlier change can stand anywhere. When it has only replaced one, the others are still in their places.
    asides = [(i, i+int(m[1]), m[0][2]) for i, row in enumerate(rows) if (m := _ASIDE.fullmatch(row))]
    moved = max((b for _, b, _ in asides), default=-1) if any(how != '=' for *_, how in asides) else -1
    lines = [i for i in range(len(rows)) if moved >= 0 or not any(a <= i <= b for a, b, _ in asides)]
    at = -1 if n is None else n+len(lines)*bool(end)
    known = 0 <= at <= len(lines)-take
    at = [*lines, len(rows)][at] if known else -1
    # Otherwise only those that were added after it still count from the end.
    known = known and (moved < 0 or bool(end) and at > moved)
    # One that waits further down counts the lines as they are now. A new or missing line has to wait as well.
    known = known and not (op != '=' and any(i > at and _WAITS.match(rows[i]+'\n') for i, *_ in asides))
    # A text that was set as a whole, or by another method, can hold line breaks in its unknown parts.
    if known and not ((free or BEFORE in text) and any(query6._OPEN.search(x) for x in (rows[at:] if end else rows[:at+take]))):
        rows[at:at+take] = new
    else:
        rows += [_CHANGE.format(op, '?' if n is None or BEFORE not in text else f'{end or ""}{n}', len(new)), *new]
    return first+'\n'.join([*rows, ''])


def caught_up(text, free):
    """Make the changes of single lines that had to wait for the text of another method."""
    while '\x02#' in text and BEFORE not in text and (m := _WAITS.search(text)):
        rows, size = text[m.end():].split('\n'), int(m[4])
        text = put(text[:m.start()], m[1], m[2], int(m[3]), '\n'.join(rows[:size]) if size else None, free)+'\n'.join(rows[size:])
    return text


def sought(text, line, op, piece, free):
    """The same for SQL[SQL.IndexOf(LINE)]. IndexOf finds the first one and ignores the case of letters."""
    alike = lambda x, y: re.fullmatch('.*'.join(map(re.escape, query6._OPEN.split(x)[::2])), y, re.I | re.S)
    rows, new = lines_of(text), [] if piece is None else piece.split('\n')
    same = [i for i, row in enumerate(rows) if BEFORE not in row and not _ASIDE.fullmatch(row) and (alike(row, line) or alike(line, row))]
    hidden = BEFORE in text or free and query6._OPEN.search(text)      # the first one can stand in a part that nobody knows
    if same and rows[same[0]].casefold() == line.casefold() and not hidden and not query6._OPEN.search(line):
        rows[same[0]:same[0]+(op != '+')] = new
        return '\n'.join([*rows, ''])
    if op != '+' and re.search(r'\w', ''.join(query6._OPEN.split(line)[::2])) and not any(_NAMES.search(x) for x in [line]*bool(hidden)+[rows[i] for i in same]):
        # An earlier call has added this line, or it is one of those that look like it. No table goes with it.
        if not any(_ASIDE.fullmatch(row) for row in rows[min(same, default=len(rows)):]):       # another change still counts it
            rows = [row for i, row in enumerate(rows) if i not in same]
        op = '+' if same or hidden else ''
    return '\n'.join([*rows, *[_CHANGE.format(op, '?', len(new))]*bool(op), *new, ''])


def shaped(text, m):
    """%-5s, %.3s and %.3d on a known value. Other forms depend on the computer, so they stay unknown."""
    width, precision, kind = m[3] or '0', m[4] or '', m[5].lower()
    if query6._OPEN.search(text):
        return text if kind == 's' and not precision else HOLE
    if '*' in (width, precision) or kind not in 'sdu' or kind != 's' and not text.isdigit():
        return HOLE
    text = text if not precision else text[:int(precision)] if kind == 's' else text.zfill(int(precision))
    return text.ljust(int(width)) if m[2] else text.rjust(int(width))


def formatted(text, values, first, more):
    """Format of a text that a caller passes in. MORE values follow in the text around it, so that its own ones would move them."""
    if more and any(not m[6] for m in _FORMAT.finditer(text)):
        return query6.LOST
    out, last, count = '', 0, first
    for m in _FORMAT.finditer(text):
        index = (int(m[1]) if m[1] else count)+(m[3] == '*')+(m[4] == '*')
        value = values[index] if not m[6] and index < len(values) else None
        out += text[last:m.start()]+('%' if m[6] else HOLE if value is None else shaped(value, m) if m[3] or m[4] or m[5].lower() not in 'sdu' else value)
        count, last = count if m[6] else index+1, m.end()
    return out+text[last:]


def merge(envs, before, missing, choice=None):
    """State after a choice that started from BEFORE. Branches that ended with EXIT or RAISE do not reach it.

    MISSING tells what a name holds on a branch that does not set it.
    """
    live = [e for e in envs if '!' not in e]
    if len(live) < 2:
        return dict(live[0] if live else envs[-1])
    first, joined, choice = live[0], {}, query6.choose() if choice is None else choice
    for k in dict.fromkeys(k for e in live for k in e):
        value = first.get(k)        # most names are not touched in any branch
        if value is None or not all(e.get(k) is value for e in live):
            unset = missing(k)
            found = [e[k] if k in e else e.get('later:'+k, unset) for e in live]
            value = tidy(query6.turns(found, choice, before.get(k, ())))
        joined[k] = value
    for k in [k for k in joined if k.startswith('later:') and k[6:] in joined]:     # one of the branches has gone on with it
        del joined[k]
        if joined.pop('free:'+k, None):
            joined['free:'+k[6:]] = EMPTY
    return joined


def share(env, choice, arms):
    """What a state holds on some branches of a choice."""
    mark = query6.branch(choice, *arms)
    return {k: tuple(query6.taken(x, mark) for x in v if query6.agree(x[0], mark)) or v if v is not True and any(isinstance(x[0], query6.Path) for x in v) else v
            for k, v in env.items()}


def close(ts, i):
    """Matching bracket of ts[i]."""
    depth = 0
    for j in range(i, len(ts)):
        depth += (ts[j].key in ('(', '[')) - (ts[j].key in (')', ']'))
        if not depth:
            return j
    return len(ts)-1


def unnamed(keys, i):
    """The END of a method without a name that begins at I, as in P := PROCEDURE BEGIN .. END, or I when there is none."""
    begin = delphi._own_body(keys, i+1)[0] if keys[i] in ('procedure', 'function') and keys[i-1:i] not in ([':'], ['of'], ['to']) else None
    return begin and delphi._block_end(keys, begin) or i


def commas(ts):
    parts, depth, start, end = [], 0, 0, -1
    for i, t in enumerate(ts):
        if i <= end:
            continue
        if t.key in ('procedure', 'function'):
            end = unnamed([t.key for t in ts], i)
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


def sent(text):
    """A statement, or a field that holds one."""
    return bool(_FIELD.search(text)) or is_sql(_PARAM.sub(HOLE, text))


def acts(text):
    """What a component can run."""
    return sent(text) or command(text, True)


def readable(text):
    """SQL, also when the statement that it continues is not known."""
    return is_sql(visible(text))


def stands(text):
    """A statement of its own: a query, a change, or a command such as DROP TABLE."""
    return readable(text) or bool(_COMMAND.match(text))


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


def fits(a, b):
    """The same for Delphi, where two names side by side are no program either."""
    name = lambda k: (k[0].isalnum() or k[0] in "_'") and k not in _RESERVED
    return query6.fits(a, b) and not (name(a) and name(b))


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


def gives(method):
    """A function that returns a text of its own, such as the name of a table."""
    keys = [t.key for t in method.tokens]       # a part that a reviewed pattern has found can have none
    head = keys[:delphi._semicolon(keys, 0)] if keys else []
    return head[:1] == ['function'] and head[-2:-1] == [':'] and head[-1] in _STRINGS and any(t.text[0] == "'" for t in method.tokens)


class Method:
    """One implementation and what the reading found in it."""
    def __init__(self, path, name, start, end, tokens, info, marks=()):
        self.path, self.name, self.start, self.end = path, name, start, end
        self.tokens, self.info = tokens, info
        self.marks, self.whole = marks, True        # build settings inside, and whether every combination was read
        self.leaf = name.rpartition('.')[2].casefold()
        self.params = list(info.args) if info else []
        self.defaults = info.defaults if info else {}
        self.result = self.built = ()       # the text that a function returns, and the same when nobody can tell what it is
        self.uses = []      # every place that receives a text, in source order
        self.patterns = []  # statements in which a parameter supplies the beginning, or the name of a table or routine
        self.opens = set()  # components this method runs without setting their SQL
        self.opened = {}    # component -> the lines that run it that way -> the methods that have set its SQL there, MORE for any of them, and whether it is still the same
        self.asks = {}      # component -> the methods called from here that have set its SQL
        self.key = path+'|'+str(start)
        self.reach = {}     # component -> what is made here of the SQL that it holds when this method is called -> the places that run it: (method, line)
        self.left = {}      # component -> SQL that was set here and not run here
        self.lent = {}      # component -> SQL that a method called from here has run, and the places
        self.shown = {}     # component -> texts that have a place of their own in this method, or in one that it calls
        self.gone = {}      # component -> SQL that was set here and replaced
        self.leaves = {}    # component or field -> what it holds when this method ends
        self.passes = {}    # component -> what the methods called from here have left in it. They list it themselves
        self.free = set()   # those of them that hold line breaks in unknown parts
        self.outs = {}      # var and out parameters -> the text they return
        self.fills = {}     # parameters that are components (sql:) or string lists (.text) -> the kind, and the SQL they get
        self.runs = set()   # those of them that run the SQL right here
        self.handed = {}    # component -> the helper that it is passed to
        self.lines = {}     # component -> the line that has set its SQL last
        self.told = defaultdict(dict)       # component -> texts that a method called from here has set, and lists itself -> the line of the call
        self.short = 0      # the line from which a limit has cut the reading short
        self.heavy = False          # it takes too much to be read again
        self.followed = set()       # components whose SQL a caller goes on with, so that it is listed there
        self.inner = []     # nested routines with a card of their own. They are read as a part of this method
        self.saves = set()  # (form class, component) whose changed rows this method sends
        self.errors = []
        self.takes = set()  # parameters known to hold a statement while methods are still being read
        self.role = {}      # parameter -> 'sends', 'maybe' or 'shows'
        self.carries = set()        # parameters that hold a statement, not only a value or a name inside one
        self.bare = set()           # those that are sent without any other text
        self.raw = set()            # those that some path sends as they are, alone or inside a text
        self.back = set()           # those that come back to the caller as they are
        self.changed = set()        # those that are only sent after a change, or never sent and only given back after one

    def home(self, line):
        """The routine whose card shows this line."""
        return next((x.home(line) for x in self.inner if x.start <= line <= x.end), self)

    def last(self, value, name):
        """The line that gives a component its text: the last literal in this method, or the call of a helper."""
        calls = [self.told[name][text] for text, _ in value if text in self.told[name]]
        return max((n for _, at in value for p, n in at if p == self.path and self.start <= n <= self.end), default=max(calls, default=self.lines.get(name, self.start)))

    def forwards(self, position):
        """Does the text of this parameter come back in the result, a var parameter or a component?"""
        if position > len(self.params):
            return False
        name, values = self.params[position-1], (self.result, *self.outs.values(), *(value for _, value in self.fills.values()))
        return name in self.fills or any(name in _PARAM.findall(text) for value in values for text, _ in value)

    def summary(self):
        """What callers of this method depend on. Only those of the same unit see LEAVES as well."""
        return (signed(self.result), {p[1:] for p in self.patterns}, self.opens.intersection(self.params), self.runs,
                {k: signed(v) for k, v in self.outs.items()}, {k: (kind, signed(v)) for k, (kind, v) in self.fills.items()})

    def size(self):
        """How much text do others get from this method?"""
        return sum(len(text) for value in (self.result, *self.outs.values(), *self.leaves.values(), *self.passes.values(), *(v for _, v in self.fills.values()),
                                           [p[1:] for p in self.patterns], *(runs for runs in self.reach.values())) for text, *_ in value)

    def within(self):
        """What the methods of the same unit depend on as well."""
        return *({k: signed(v) for k, v in held.items()} for held in (self.leaves, self.passes)), self.free, self.asks, \
            {k: {(signed(v), frozenset((m.key, n) for m, n in who)) for v, who in runs.items()} for k, runs in self.reach.items()}


_NOTES = ('opens', 'opened', 'lent', 'reach', 'gone', 'ran', 'theirs')
_OF_ROUTINE = ('own', 'locals', 'fresh', 'scopes', 'testing', 'mine', 'raised', 'trying', 'watch', 'adding', 'late', 'gotos', 'back')      # every nested routine has its own


def turn(first=None):
    """One round of a loop. FIRST is the state in which it begins, None outside loops."""
    return query6.Round(first, lambda value: [text for text, _ in value], lambda name: [HOLE, field(name)[0][0]])


class Walk:
    """Read one method in source order. Branches are read separately and joined."""
    def __init__(self, reader, method):
        self.reader, self.m = reader, method
        self.t = method.tokens
        self.k = [t.key for t in self.t]
        self.i = 0
        self.scopes, self.guards, self.modules = [], [], {}
        self.locals = set(method.params)
        self.nested = {}
        self.uses, self.errors, self.fields = [], [], defaultdict(tuple)
        self.fresh_notes()
        self.parts, self.whole = {}, set()
        self.exits = []                     # states in which the method returns early
        self.rounds = 0                     # loops that were read again
        self.limit = query6.WORK.done+query6.MAX_WORK
        self.jumps = None                   # states in which the loop that is being read ends or starts again
        self.round = turn()                 # what this round of that loop has read and set
        self.raised = None                  # states in which an exception can leave the block that is being read, None outside of TRY
        self.trying, self.later, self.watch = False, frozenset(), {}        # is there a TRY in this routine, what its handler and everything behind it mention, see VISIBLE
        self.adding = self.late = False     # something is added to a text, and that can fail
        self.gotos, self.back = defaultdict(list), {}       # label -> states in which GOTO leaves for it, and those that return to a label in front of them
        self.testing, self.mine = False, ''         # a condition is being read, and the text that the expression is added to
        self.twice = False                  # the condition of a loop was read once more
        self.assigned, self.known = set(), {}       # fields and unit variables that this method sets, and their last values
        self.fixed = {}                     # constants of the unit, or of those that it uses
        self.begins = {}                    # field -> the choice between the texts that it can hold when the method starts
        self.places = {}                    # nested routine -> (first token, parameters)
        self.waiting = {}                   # nested routine -> its uses, as long as nobody has called it
        self.called = set()
        self.own, self.fresh = method.leaf, set()       # the routine that is being read, and its own names
        self.inside = self.expanded = 0     # nested calls that are open, and all that were read
        self.designs = dict(reader.components(method))
        self.edits = defaultdict(set)       # component -> the kinds of rows this method starts
        self.into, self.again = '', ()      # the component whose SQL is being set, and who has set what it goes on with

    def fresh_notes(self):
        """What the method finds out about components. Returns what was noted before."""
        kept = {name: getattr(self, name, None) for name in _NOTES}
        self.opens = set()
        self.opened, self.lent, self.reach = defaultdict(dict), defaultdict(dict), defaultdict(dict)
        self.gone, self.ran = defaultdict(set), defaultdict(set)
        self.theirs = defaultdict(set)      # component -> texts that a method called from here has set, and lists itself
        return kept

    # ---------------------------------------------------------------- structure
    def run(self):
        given = {p: (('\x02'+p+'\x02', frozenset()),) for p in self.m.params}
        env = dict(given)
        held = self.reader.held[self.m.path]        # FSQL, and SQL[0] of an array
        env.update((name, field(name)) for name in held if _HEAD.match(name)[1] not in given and _HEAD.match(name)[1] in set(self.k))
        for name, design in self.designs.items():
            self.place(name, design, env)
        if not any(k in delphi._METHOD for k in self.k):
            return self
        ends = []
        versions, self.m.whole = query6.builds(self.m.tokens, self.m.marks, fits)
        for self.t in versions:         # {$IFDEF FABA} chooses a path like IF does, only earlier
            self.k = [t.key for t in self.t]
            self.i = next(i for i, k in enumerate(self.k) if k in delphi._METHOD)
            self.designs = dict(self.reader.components(self.m))
            self.places, self.nested, self.waiting, self.called = {}, {}, {}, set()
            self.gotos, self.back, self.raised, self.adding, self.late = defaultdict(list), {}, None, False, False
            self.trying, self.later, self.watch = False, frozenset(), {}
            self.rounds = self.expanded = 0
            query6.WORK.limit = self.limit+query6.MAX_WORK
            ends.append(self.attempt(self.routine, dict(env), self.m.leaf) or env)
            query6.WORK.limit = float('inf')
            for uses, notes in self.waiting.values():       # nested routines that are only passed on, never called
                self.uses += uses
                for name, more in notes.items():
                    have = getattr(self, name)
                    if isinstance(more, set):
                        have |= more
                    for base, x in () if isinstance(more, set) else more.items():
                        if isinstance(x, set):
                            have[base] |= x
                        else:
                            for key, who in x.items():
                                have[base].setdefault(key, set()).update(who)
        env = self.merge(ends, env)
        self.remember(env)
        if len(versions) > 1 or self.twice:
            self.together()
        for name, (via, line, some) in self.m.handed.items():       # a component of this method that somebody else opens
            value = goes_with(begun(env.get('sql:'+name, ())), some)
            if name in self.locals and name not in self.m.params and any(acts(text) and text not in self.ran[name] for text, _ in value):
                self.execute(name, via, line, dict(env, **{'sql:'+name: value}))
        env = self.settled(env)
        result = env.get('result', ())+env.get('result.text', ())
        self.m.built = result if self.returns() not in _NUMBERS else ()
        self.m.result = self.m.built if any(not unread(v[0]) for v in result) else ()
        ref = [p for p in self.m.info.byref if self.m.info.types.get(p) not in _NUMBERS | _LETTERS] if self.m.info else ()
        self.m.outs = {p: env[p] for p, start in given.items() if p in ref and env.get(p, start) != start}
        for key in list(env):
            if key.startswith('sum:'):
                self.close_parts(key, env)
            elif key.endswith('.text') and (self.owned(key[:-5]) or key[:-5] in self.m.params) and not key.startswith('sql:'):
                value = tuple(v for v in env[key] if _BESIDE.search(v[0]) and v[0] not in self.ran[key])
                self.use('property', key[:-5], 1, self.m.last(value, key[:-5]), value)
        self.m.uses, self.m.errors = self.uses, self.errors
        self.m.opens, self.m.opened, self.m.left, self.m.leaves = self.opens, dict(self.opened), {}, {}
        self.m.free = {key[5:] for key in env if key.startswith('free:')}
        self.m.fills = {p: (kind, env[key]) for p in self.m.params for kind, key in (('.text', p+'.text'), ('sql:', 'sql:'+p)) if key in env}
        own = lambda value: {text for text, _ in begun(value) if BEFORE not in text}
        self.m.runs = {p for p, (_, value) in self.m.fills.items() if own(value) and own(value) <= self.ran[p]}
        given_here = lambda text: acts(text) or unread(text) and text.strip() != BEFORE
        listed = lambda name: self.ran[name] | self.theirs[name]-self.m.told[name].keys()       # here, or by the method that has set it
        for key, value in env.items():
            name = key[4:]
            if not key.startswith('sql:') or re.split(r'\W', name, maxsplit=1)[0] in self.locals:
                continue
            if name in self.designs:
                value = tuple(v for v in value if v not in self.designs[name].sql)
            if value:
                self.m.leaves[key] = env[key]
            value = tuple(v for v in begun(value) if v[0] not in listed(name) and given_here(v[0]))
            if value:
                self.m.left[name] = bare(value)
        self.m.leaves.update((name, env[name]) for name in self.assigned if name in env)
        self.m.reach = dict(self.reach)
        form = lambda name: self.designs[name].sql if name in self.designs else ()
        self.m.lent = {name: [(tuple(v for v in value if v not in form(name) and given_here(v[0])), who) for value, who in held.items()] for name, held in self.lent.items()}
        self.m.shown = {name: listed(name) for name in self.lent}
        self.m.gone = {name: {v for v in held if v[0] not in listed(name) | self.m.told[name].keys()} for name, held in self.gone.items()}
        self.m.passes = {key[6:]: value for key, value in env.items() if key.startswith('later:')}
        self.m.asks = {key[5:]: {who for who, _ in value} for key, value in env.items() if key.startswith('asks:')}
        self.m.patterns = [(u, *v) for u in self.uses if not u.get('nested') for v in u['texts'] if goes_on(u, v[0]) or named(_FIELD.sub(HOLE, v[0])) or
                           u['kind'] == 'procedure' and _PARAM.search(v[0]) or u['kind'] != 'table' and embedded(v[0])]
        return self

    def settled(self, env):
        """The end of the method for its callers. Only branches that decide on several values matter there, such as a schema and its table.

        They are numbered, so that a caller notices only what has changed. Methods that depend on each other could change these numbers for ever.
        After some rounds they are left out, which allows more combinations.
        """
        mine = self.locals.difference(self.m.params)
        several = [k for k, v in env.items() if len(v) > 1 and _HEAD.match(k)[1] not in mine] if self.reader.turn < TOGETHER else ()
        found = Counter(choice for k in several for choice in {choice for text, _ in env[k] for way in getattr(text, 'ways', ()) for choice in way})
        number = {choice: n for n, choice in enumerate(sorted(choice for choice, times in found.items() if times > 1))}
        return {k: tuple((query6.numbered(text, number), lines) for text, lines in v) if number and k in several else bare(v) for k, v in env.items()}

    def together(self):
        """A place that several builds or rounds share is one use. Its texts are the paths of all of them."""
        found = {}
        for u in self.uses:
            key = *(u.get(k) for k in ('kind', 'via', 'position', 'count', 'line', 'base', 'target', 'shape', 'helper')), *u['guards']
            first = found.setdefault(key, u)
            if first is not u:
                value = tidy((*first['texts'], *u['texts'], *first.get('other', ()), *u.get('other', ())))
                if 'other' in first:
                    self.reader.sort(first, value)
                else:
                    first['texts'] = [v for v in value if v[0] != MORE]
        self.uses = list(found.values())
        self.errors = list({(e['line'], e['message']): e for e in self.errors}.values())

    def returns(self):
        """FUNCTION F(A: string): Integer adds numbers. They are no text."""
        head = self.k[:delphi._semicolon(self.k, 0)]
        after = head[close(self.t, head.index('('))+1:] if '(' in head else head[1:]
        return after[after.index(':')+1] if ':' in after[:-1] else ''

    def routine(self, env, name):
        """Declarations, nested routines and the body share one scope."""
        depth = 0
        while self.i < len(self.k) and (depth or self.k[self.i] != ';' and self.k[self.i] not in _SECTION | {'begin', 'asm'}):     # PROCEDURE BEGIN .. END has no semicolon
            depth += (self.k[self.i] == '(') - (self.k[self.i] == ')')
            self.i += 1
        self.skip(';')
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
        outer, self.exits = self.exits, []
        env = self.statement(env, 0)
        ends, self.exits = self.exits+[env]*('!' not in env), outer     # EXIT returns with what was set so far
        if self.gotos:          # a label that nobody has found
            self.m.short = self.m.short or self.m.start
        return {k: v for k, v in (self.merge(ends, {}) if ends else env).items() if k != '!'}

    def inner(self, env):
        """A nested routine. Its SQL belongs to the method that contains it. Every call reads it again."""
        name, first, before = self.k[self.i+1], self.i, len(self.uses)
        self.places[name] = first, self.header(self.t[first:delphi._semicolon(self.k, first)])
        # Without a call the variables around it can hold anything.
        kept = self.fresh_notes()
        self.enter(name, [], {k: UNKNOWN if k in self.locals and k not in self.m.params else v for k, v in env.items()})
        notes = {x: getattr(self, x) for x in _NOTES}
        self.__dict__.update(kept)
        self.nested[name] = {t.key for t in self.t[first:self.i]}
        while self.i < len(self.k) and self.k[self.i] == ';':
            self.i += 1
        if name not in self.called:
            self.waiting[name] = self.uses[before:], notes
        del self.uses[before:]

    def enter(self, name, values, env):
        """Read a nested routine with these arguments. Return its result, its parameters and the state after it."""
        first, names = self.places[name]
        keep = {x: getattr(self, x) for x in _OF_ROUTINE}
        self.i, self.locals, self.fresh, self.scopes, self.testing, self.mine = first, self.locals | set(names), set(names), [], False, ''
        self.raised, self.trying, self.watch, self.adding, self.late, self.gotos, self.back = None if self.raised is None else [], False, {}, False, False, defaultdict(list), {}
        state = {k: v for k, v in env.items() if k not in ('result', 'result.text')}
        state.update(zip(names, [*values, *[UNKNOWN]*len(names)]))
        ended = self.routine(state, name)
        mine, raised = self.fresh | {'result'}, self.raised         # names that end with the routine
        outside = lambda state: {**{k: v for k, v in state.items() if _HEAD.match(k)[1] not in mine}, **{k: v for k, v in env.items() if _HEAD.match(k)[1] in mine}}
        self.__dict__.update(keep)
        for x in raised or ():
            self.raises(outside(x))
        return ended.get('result', ())+ended.get('result.text', ()) or UNKNOWN, ended, outside(ended)

    def unnamed(self, ts, env):
        """A method without a name. It can run here, later or never."""
        at, jumps = self.i, self.jumps
        first = next((i for i, t in enumerate(self.t) if t is ts[0]), None)
        if first is None:
            return      # it stands in a constant, which no program does
        self.places[''] = first, self.header(ts) if ts[1].key == '(' else {}
        self.jumps = None
        after = self.merge([env, self.enter('', [], env)[2]], env)
        self.i, self.jumps = at, jumps
        env.clear()
        env.update(after)

    def expand(self, name, args, values, env):
        """Call a nested routine. It can change the variables and components of this method."""
        self.called.add(name)
        self.waiting.pop(name, None)
        if self.inside >= MAX_INSIDE or self.expanded >= MAX_EXPANDED:
            for k, v in env.items():        # not read any more: what it can change may have more parts
                if k != '!' and _HEAD.match(k)[1] in self.nested[name]:
                    env[k] = join((v, UNKNOWN))
            return UNKNOWN
        at, self.inside, self.expanded = self.i, self.inside+1, self.expanded+1
        result, ended, after = self.enter(name, values, env)
        self.i, self.inside = at, self.inside-1
        env.clear()
        env.update(after)
        for arg, (n, ref) in zip(args, self.places[name][1].items()):
            if ref and n in ended:
                env[self.scoped(self.flat(arg))] = ended[n]
        return result

    def remember(self, env):
        """Other methods see a field as this method leaves it, or as it stands when this method calls them."""
        for name in self.assigned:
            if name in env and env[name] is not self.known.get(name):
                self.known[name] = env[name]
                self.fields[name] = tidy(self.fields[name]+tuple(v for v in bare(env[name]) if v not in field(name)))

    @staticmethod
    def header(ts):
        """Parameters of a nested routine, and whether they give a value back."""
        a = next((i for i, t in enumerate(ts) if t.key == '('), None)
        names = {}
        for part in ' '.join(t.key for t in ts[a+1:close(ts, a)]).split(';') if a is not None else ():
            left = part.partition(':')[0].split()
            names.update((x, left[0] in ('var', 'out')) for x in left if x not in ('const', 'var', 'out', ','))
        return names

    def declare(self, section, ts, env):
        keys = [t.key for t in ts]
        if section in ('const', 'resourcestring') and '=' in keys:
            env[keys[0]] = self.reader.literal(self, ts, env)
        if section in ('var', 'const') and ':' in keys:
            names = [k for k in keys[:keys.index(':')] if k != ',']
            self.locals.update(names)
            self.fresh.update(names)
            for k in names:         # a local string starts empty
                if section == 'var' and keys[keys.index(':')+1:][:1] and keys[keys.index(':')+1] in _STRINGS:
                    env[k] = EMPTY
                else:
                    env.pop(k, None)
            for k in [x for x in self.reader.held[self.m.path] if x[-1] == ']' and _HEAD.match(x)[1] in names]:
                env.pop(k, None)

    def merge(self, envs, before):
        return self.attempt(merge, envs, before, self.missing) or merge(envs, before, self.missing)

    def missing(self, name):
        """What this method finds in a variable, a property or a component that it does not set."""
        if name.startswith(('sql:', 'later:')) or name.endswith('.text') and name[:-5] in self.m.params:
            return ((BEFORE, frozenset()),)
        if ':' in name:
            return ()
        head = _HEAD.match(name)[1]
        return UNKNOWN if head in self.locals or head == 'result' else field(name)

    def until(self, stops):
        """Take tokens up to a stop word outside brackets."""
        a, depth = self.i, 0
        while self.i < len(self.k):
            k = self.k[self.i]
            if not depth and k in stops:
                break
            depth += (k in ('(', '[')) - (k in (')', ']'))
            self.i = (unnamed(self.k, self.i) if k in ('procedure', 'function') else self.i)+1
        return self.t[a:self.i]

    def skip(self, key):
        if self.i < len(self.k) and self.k[self.i] == key:
            self.i += 1

    def block(self, env, stops, depth):
        while self.i < len(self.k) and self.k[self.i] not in stops:
            before, name = self.i, self.k[self.i] if self.labelled() else ''
            if name and any(self.k[n:n+2] == ['goto', name] for n in range(self.i, len(self.k))):       # it leads back here. The rest of the block is a loop
                env = self.loop(self.arrive(env), lambda e: self.block(e, stops, depth+1), [], label=name)
            else:
                env = self.statement(env, depth+1)
            if self.i == before:
                self.i += 1
        return env

    def labelled(self):
        """DONE: a place where GOTO can lead to."""
        return self.k[self.i+1:self.i+2] == [':'] and self.k[self.i] not in _RESERVED

    def arrive(self, env):
        """The state behind a label, with those that have jumped to it."""
        name, self.i = self.k[self.i], self.i+2
        return self.merge([env, *self.gotos.pop(name, ())], env)

    def branch(self, env, guard, depth):
        self.guards.append(guard)
        env = self.statement(dict(env), depth+1)
        self.guards.pop()
        return env

    def stop(self, heavy, i=None):
        """Read nothing more of this method. HEAVY: it takes too much to be read once more."""
        self.m.heavy = self.m.heavy or heavy
        self.m.short = self.m.short or self.t[min(self.i if i is None else i, len(self.t)-1)].line
        self.i, query6.WORK.limit = len(self.k), float('inf')

    def attempt(self, do, *args):
        """A single step can take far more than a whole method may."""
        first = self.i
        try:
            return do(*args)
        except query6.TooMuch:
            self.stop(True, first)

    def statement(self, env, depth):
        if self.i < len(self.k) and (depth > MAX_NESTING or query6.WORK.done > self.limit):
            self.stop(depth <= MAX_NESTING)
        if self.i >= len(self.k):
            return env
        if self.labelled():
            env = self.arrive(env)
            if self.i >= len(self.k):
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
            return self.guarded(env, depth)
        if k == 'if':
            ends = []
            while True:         # ELSE IF chains can be very long
                self.i += 1
                test = self.until(('then', ';'))
                self.test(test, env)
                self.skip('then')
                text = self.source(test)
                ends.append(self.branch(env, text, depth))
                if self.k[self.i:self.i+1] != ['else']:
                    return self.merge([*ends, env], env)
                self.i += 1
                if self.k[self.i:self.i+1] != ['if']:
                    return self.merge([*ends, self.branch(env, 'NOT ('+text+')', depth)], env)
        if k == 'case':
            self.i += 1
            head = self.until(('of', ';'))
            self.test(head, env)
            subject = self.source(head)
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
            return self.merge([*arms, last], env)
        if k in ('for', 'while', 'with'):
            self.i += 1
            head = self.until(('do', ';'))
            self.skip('do')
            if k == 'with':
                outer = len(self.scopes)
                for part in commas(head):       # WITH A, B means WITH A do WITH B
                    if any(t.key == '(' for t in part):     # WITH OpenQuery('SELECT ..') DO
                        self.attempt(self.value, part, env, True)
                    self.scopes.append(self.scoped(self.flat(part)))
                env = self.statement(env, depth+1)
                del self.scopes[outer:]
                return env
            head = [t for t in head if t.key != ':=']
            self.test(head, env)
            if k == 'for' and len(head) > 2 and head[1].key == 'in':
                env[head[0].key] = UNKNOWN
            return self.loop(env, lambda e: self.statement(e, depth+1), [env], head if k == 'while' and (self.raised is not None or any(t.key == '(' for t in head)) else ())
        if k == 'repeat':
            self.i += 1
            env = self.loop(env, lambda e: self.block(e, ('until', 'end'), depth), [])
            self.skip('until')
            self.test(self.until((';', 'end', 'else', 'until', 'except', 'finally')), env)
            return env
        if k in ('else', 'end', 'until', 'except', 'finally'):
            if k == 'else':     # the default part of an exception handler list
                self.i += 1
            return env
        self.attempt(self.simple, self.until((';', 'end', 'else', 'until', 'except', 'finally')), env)
        return env

    def raises(self, env):
        """An exception can end the block here. Its handler sees these values."""
        if self.raised is not None and '!' not in env:
            state = self.visible(env)
            fresh = not self.raised or not query6.unchanged(self.raised[-1], state)
            if fresh:
                self.raised.append(state)
            if self.round.first is not None and (fresh or not self.round.failed):
                self.round.failed.append(self.raised[-1])

    def visible(self, env):
        """What a handler, anything behind it or another method can use of a state. A local name that nobody mentions again only takes time."""
        for name in env.keys()-self.watch.keys():
            head = _HEAD.match(name)[1]
            mine = head in self.fresh or head == 'result' and self.own != self.m.leaf       # it ends with the nested routine
            told = head not in self.locals and (name.startswith(('sql:', 'later:', 'asks:', 'free:')) or not re.search(r'[.:\[]', name))       # other methods see fields and statements
            self.watch[name] = (self.trying or not mine) and (told or head in self.later)
        return {name: value for name, value in env.items() if self.watch[name]}

    def risk(self, env):
        """This part of a statement can fail. A text that it is added to is not complete before that."""
        if self.adding:
            self.late = True
        else:
            self.raises(env)

    def done(self, env):
        """A statement or a condition has ended."""
        if self.late and not self.adding:
            self.late = False
            self.raises(env)

    def guarded(self, env, depth):
        """TRY .. EXCEPT and TRY .. FINALLY. An exception can leave the block at every statement that calls something."""
        self.i += 1
        ways, last = [(x, len(x)) for x in (self.exits, *(self.jumps or {}).values())], self.ending(self.i)
        handler = self.k[last:last+1] == ['except']
        uses = not handler and self.using(last+1)
        outer, keep = self.raised, (self.trying, self.later, self.watch)
        self.raised = [] if handler or uses or outer is not None else None      # else nobody sees these states
        own = self.places.get(self.own, (0, ()))[1]
        self.trying, self.later, self.watch = True, self.later.union(self.k[last:], self.m.params, own, ['result'], *self.nested.values()), {}
        tried = self.block(dict(env), ('except', 'finally', 'end'), depth)
        known = {**tried, **env}
        used = self.visible(known) if handler else ()
        raised, self.raised, (self.trying, self.later, self.watch) = self.raised, outer, keep
        self.i += 1
        if handler:
            start, arms, every = self.merge(raised or [env, tried], env), [], False
            start.update((k, v) for k, v in known.items() if k not in used and k != '!')
            while self.k[self.i:self.i+1] == ['on']:        # ON E: EDatabaseError DO .. one of them runs, or none
                self.i += 1
                every = [t.key for t in self.until(('do', ';'))][-1:] == ['exception'] or every
                self.skip('do')
                arms.append(self.statement(dict(start), depth+1))
                while self.k[self.i:self.i+1] == [';']:
                    self.i += 1
            if not arms or self.k[self.i:self.i+1] != ['end']:
                arms.append(self.block(dict(start), ('end',), depth))
            elif not every:
                self.raises(start)
            self.skip('end')
            return self.merge([tried, *arms], env)
        # EXIT, BREAK and CONTINUE run the FINALLY part as well, on their way out. So does an exception.
        dead, choice, some = '!' in tried, query6.choose(), raised if uses else []
        ends = [tried]*(not dead)+[e for x, n in ways for e in x[n:]]+some or [{x: v for x, v in tried.items() if x != '!'}]
        env, arm = self.block(merge(ends, env, self.missing, choice), ('end',), depth), int(not dead)
        self.skip('end')
        for x, n in ways:
            size = len(x)-n
            if size:
                x[n:] = [share(env, choice, range(arm, arm+size))]*('!' not in env)
            arm += size
        if some:
            self.raises(share(env, choice, range(arm, arm+len(some))))
            arm += len(some)
        elif raised and outer is not None:
            outer += raised
        return dict(env, **{'!': True}) if dead else share(env, choice, (0,)) if arm > 1 else env

    def ending(self, i):
        """Where the block that begins at I ends: EXCEPT, FINALLY or END."""
        depth = 0
        while i < len(self.k) and (depth or self.k[i] not in ('except', 'finally', 'end')):
            depth += (self.k[i] in ('begin', 'try', 'case', 'asm')) - (self.k[i] == 'end')
            i += 1
        return i

    def using(self, i):
        """Can the FINALLY part that begins at I send a text, or change one for a handler around it? Free and Close do neither."""
        part = range(i, self.ending(i))
        return any(word(self.t[n]) and self.k[n] not in _NEUTRAL and self.k[n+1:n+2] != ['.'] and (
            self.k[n] in self.reader.leafs or self.k[n] in self.nested or self.k[n] == 'active' or _EXECUTES.search(self.k[n])) for n in part) or (
            self.raised is not None and any(self.k[n] == ':=' or self.k[n] in _LISTS | {'delete'} for n in part))

    def loop(self, env, body, skipped, test=(), label=''):
        """BREAK leaves a loop with what is set there. When a round replaces a text, the next one is read as well.

        TEST is the condition of WHILE, if it calls something. It is evaluated once more after every round.
        With LABEL only a GOTO starts the next round.
        """
        first, jumps, outer = self.i, self.jumps, self.round
        found = [(x, len(x)) for x in (self.uses, self.errors, self.exits)]
        start, done = env, []
        for left in reversed(range(query6.MAX_TURNS)):
            self.i, self.round = first, turn(start)
            if label:
                self.back[label] = []
            else:
                self.jumps = {'break': [], 'continue': []}
            done.append(self.round)
            ended = body(dict(start))
            ends = self.back[label] if label else [ended, *self.jumps['continue']]
            after = self.merge(ends, env) if ends else {'!': True}
            if test and '!' not in after:
                self.twice = True
                self.test(test, dict(after))
            other, longer = self.round.shows(self.visible(after), start is not env) if self.round.failed and '!' not in after else ((), ())
            more = '!' not in after and (self.round.changes(after, start is not env) or other or start is env and (
                                         self.round.early & self.round.renewed.keys() or
                                         any(k in env and v is not env[k] and not k.startswith(('sum:', 'free:', 'asks:', 'sql:')) and
                                             query6.renewed([t for t, _ in env[k]], [t for t, _ in v]) for k, v in after.items()) or
                                         len(self.exits) > found[2][1] and any(k.startswith('sql:') and v is not env.get(k) for k, v in after.items())))
            if more and (not left or self.rounds >= query6.MAX_ROUNDS):     # the next round would bring another text
                self.m.short = self.m.short or self.t[min(first, len(self.t)-1)].line
                break
            if not more:
                for x in self.round.longer(after, longer) if longer else ():
                    self.raises(x)
                break
            self.rounds += 1
            for x, n in found:
                del x[n:]
            start = self.merge([start, after], env)
        ends = [ended] if label else ends+self.jumps['break']+skipped
        self.back.pop(label, None)
        self.jumps, self.round = jumps, outer
        for x in done:
            outer.take(x, env)
        return self.merge(ends, env)

    def test(self, ts, env):
        """A condition. What it compares shows up in no text, only what it hands to a routine."""
        outer, self.testing = self.testing, True
        self.attempt(self.value, ts, env)
        self.testing = outer
        self.done(env)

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
        scopes = [s for s in self.scopes if not self.is_form(s)] if first in _MEMBERS and first not in self.locals else ()
        if scopes:
            # WITH Q, Q.SQL: Add belongs to the string list, Open to the component.
            lists = [s for s in scopes if s.rpartition('.')[2] == 'sql']
            others = [s for s in scopes if s not in lists]
            return ((lists if first in _LISTS else others) or scopes)[-1]+'.'+name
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

    def is_form(self, name):
        """WITH DM do SQL := '..' sets a variable. A form or data module has no SQL of its own."""
        if name not in self.modules:
            self.modules[name] = '.' not in name and self.reader.forms.variable(self.m, name, name in self.locals) is not None
        return self.modules[name]

    def simple(self, ts, env):
        if not ts:
            return
        self.perform(ts, [t.key for t in ts], env)
        self.done(env)

    def perform(self, ts, keys, env):
        if keys[0] in ('exit', 'abort', 'halt'):
            if keys[0] == 'abort':
                self.raises(env)
            if keys[0] == 'exit':
                if len(ts) > 3:
                    env['result'] = self.value(ts[2:-1], env)
                self.exits.append(dict(env))
            env['!'] = True
            return
        if len(ts) == 1 and self.jumps and keys[0] in self.jumps:
            self.jumps[keys[0]].append(dict(env))
            env['!'] = True
            return
        if keys[0] == 'raise':
            self.error(ts, env)
            self.raises(env)
            env['!'] = True
            return
        if keys[0] == 'goto' and len(ts) == 2:
            if '!' not in env:
                (self.back if keys[1] in self.back else self.gotos)[keys[1]].append(dict(env))
            env['!'] = True
            return
        above = keys[0] == 'inherited'      # the method of the parent form, which often stands in another unit
        if above:
            ts, keys = ts[1:], keys[1:]
        depth = 0
        for i, k in enumerate(keys):
            depth += (k in ('(', '[')) - (k in (')', ']'))
            if i and k == ':=' and not depth:
                return self.assign(ts[:i], ts[i+1:], env)
        if ts:
            self.value(ts, env, True)
        if above:
            self.risk(env)
            self.unsure(keys[0] if keys else self.m.leaf, None, env, True)
            self.risk(env)

    def assign(self, left, right, env):
        name = self.scoped(self.flat(left))
        line = left[0].line
        base, _, last = name.rpartition('.')
        prop, item = _PROPERTY.fullmatch(name), _LINE.fullmatch(name)
        for i in (i for i, t in enumerate(left) if t.key in ('[', '(')):        # GRID.CELLS[1, COUNT('SELECT ..')] := '..'
            self.test(left[i+1:close(left, i)], env)
        self.into, self.again = prop[1] if prop else '', ()
        key = 'sql:'+prop[1] if prop else name
        if (self.round.first is not None or self.raised is not None) and re.search(r'(?<![\w.])'+re.escape(self.flat(left))+r'(?!\w)', self.flat(right)):
            self.mine, self.adding = key*(self.round.first is not None), self.raised is not None and self.adds(left, right)        # S := S+', '+X
        value = self.value(right, env)
        # Carry a definite local set through normal assignments and joins.
        # An undecidable set must never imply rfReplaceAll.
        if right and right[0].key == '[' and _FLAG_SET.fullmatch(self.flat(right)):
            value = ((self.flat(right), frozenset()),)
        self.adding = False
        if not self.mine:
            self.round.replaces(key, [text for text, _ in value])
        self.into = self.mine = ''
        self.m.lines[(prop or item)[1] if prop or item else name] = line
        # Q := DM.qryLot and Provider.DataSet := qryLot name another component.
        other = self.scoped(self.flat(right)) if last == 'dataset' or name in self.designs or self.designs and name in self.locals else ''
        if prop:
            self.hold('sql:'+prop[1], value, env)
            if self.again:
                env['asks:sql:'+prop[1]] = self.again
        elif item:
            env['sql:'+item[1]] = self.edited('sql:'+item[1], env, self.between(left), value)
        elif name.endswith(']') and self.row(name)+'.text' in env:      # L[2] := text
            env[self.row(name)+'.text'] = self.edited(self.row(name)+'.text', env, self.between(left), value)
        elif name.endswith(']') and self.row(name) in env:      # S[3] := 'x' changes one character
            env[self.row(name)] = UNKNOWN
        elif last in ('storedprocname', 'procedurename'):
            env['procedure:'+base] = ()
            self.use('procedure', self.source(left), 1, line, value)
        elif last == 'tablename' and base:
            env['table:'+base] = value
        elif last == 'dataset' and 'sql:'+other in env and not self.untouched(other, env):
            self.hand(other, self.source(left), line, ())       # a provider or data source opens it, also with another statement
        elif last == 'active':
            if base and right[:1] and right[0].key != 'false':
                self.risk(env)
                self.execute(base, self.source(left), line, env)
        else:
            if name == self.own:
                name = 'result'
            env[name] = value
            if _CREATES.fullmatch(self.flat(right)):
                self.hold('sql:'+name, EMPTY, env)      # a new query holds no SQL
            elif _NEW_LIST.fullmatch(self.flat(right)):
                env[name+'.text'] = env.pop(name) and EMPTY
            if name in self.designs and name != other:      # from here on the name means something else
                del self.designs[name]
                for kind in ('sql:', 'later:sql:', 'asks:sql:', 'table:', 'procedure:'):
                    env.pop(kind+name, None)
            if other in self.designs and name != other:
                self.designs[name] = self.designs[other]
                env.update({k+name: env[k+other] for k in ('sql:', 'table:', 'procedure:') if k+other in env})
            if base and last not in _DISPLAY and last != 'text' or last == 'text' and self.owned(base):
                self.risk(env)
                self.use('property', self.source(left), 1, line, value)
                self.ran[name].update(text for text, _ in value)
            elif not base and name != 'result' and name not in self.locals:
                self.assigned.add(name)

    def adds(self, left, ts):
        """Does this expression go on with the text itself? MAKE(S) only gets it. When that call fails, S stays as it was."""
        name, calls = self.flat(left), []
        for i, t in enumerate(ts):
            if t.key in ('(', '['):
                calls.append(i > 0 and word(ts[i-1]) and ts[i-1].key not in _SURE)
            elif t.key in (')', ']'):
                del calls[-1:]
            elif not any(calls) and (not i or ts[i-1].key != '.') and self.flat(ts[i:i+len(left)]) == name:
                return True
        return False

    def holds(self, base, env):
        """What this method, or one that was called from here, has given to a component."""
        return begun(not self.untouched(base, env) and env.get('sql:'+base) or env.get('later:sql:'+base, ()))

    def used(self, base, env, runs=True):
        """Is the SQL of the component, which is needed here, the one that a loop has begun with? Then its next round needs what this one leaves."""
        key = 'sql:'+base
        now, first = (state.get(key, state.get('later:'+key)) for state in (env, self.round.first or {}))
        if now is first or (any(v in first for v in now) if first and now else any(BEFORE in text for text, _ in now or ())):
            self.round.early.add(key)
        if runs and key != self.mine:
            self.round.needed.add(key)

    def hand(self, base, via, line, value):
        """A component goes to something that can open it with VALUE. Empty: with whatever it holds later."""
        before = self.m.handed.get(base, (via, line, value))[2]
        self.m.handed[base] = via, line, tidy((*before, *bare(begun(value)))) if before and value else ()

    def opening(self, base, line, env):
        """A component runs SQL that this method did not set. A method that was called from here may have set all of it."""
        self.used(base, env)
        held = self.holds(base, env) or NOT_SET
        before = tuple(v for v in held if BEFORE in v[0])
        same = any(text in self.theirs[base] for text, _ in held)
        whose = {(who, same) for who, _ in env.get('asks:sql:'+base, ())} | {(MORE, text.strip() == BEFORE) for text, _ in before}
        self.opens.add(base)
        self.opened[base].setdefault(line, set()).update(whose)
        if before:
            self.reach[base].setdefault(bare(before), set()).add((self.m, line))

    @staticmethod
    def row(name):
        """L[2] and L.Strings[2] belong to L."""
        return name.rpartition('[')[0].removesuffix('.strings')

    @staticmethod
    def between(left):
        """The index in SQL[2] or SQL[SQL.IndexOf(S)]."""
        depth = 0
        for i in range(len(left)-1, -1, -1):
            depth += (left[i].key == ']') - (left[i].key == '[')
            if not depth:
                return left[i+1:-1]
        return []

    def value(self, ts, env, statement=False):
        """Alternatives held by an expression. Calls inside it are reported as they are met."""
        parts, text, i = [], True, 0
        while i < len(ts):
            k = ts[i].key
            if k in ('+', '@', 'not'):
                i += 1
            elif k in _BINARY:
                if (k in ('div', 'mod', '/') and self.raised is not None and
                        (i+1==len(ts) or not re.fullmatch(r'0*[1-9][0-9]*',ts[i+1].key))):
                    self.raises(env)  # failure occurs before the assignment
                text = False
                i += 1
            else:
                text = text and (not parts or ts[i-1].key == '+')       # nothing joins two values that only stand side by side
                part, i = self.operand(ts, i, env, statement)
                parts.append(part)
        return join(parts) if parts and text else UNKNOWN

    def operand(self, ts, i, env, statement):
        t, start = ts[i], i
        if t.text[0] in "'#":
            text, lines = '', set()
            while i < len(ts) and ts[i].text[0] in "'#":
                if ts[i].text[0] == "'":
                    if i > start and ts[i-1].text[0] == "'":
                        break       # 'A' 'B' is no text
                    text += ts[i].text[1:-1].replace("''", "'")
                    lines.add((self.m.path, ts[i].line))
                    i += 1
                else:           # #13#10, #39 or #$0D
                    code, i = self.number(ts, i+1)
                    text += self.letter(code)
            return ((text, frozenset(lines)),), i
        if t.key in ('procedure', 'function') and (end := unnamed([t.key for t in ts], i)) > i:
            self.unnamed(ts[i:end+1], env)
            return UNKNOWN, end+1
        if t.key == '$':
            code, i = self.number(ts, i)
            return ((str(code), frozenset()),) if code >= 0 else UNKNOWN, i
        if t.text[0].isdigit():
            return ((t.text, frozenset()),), i+1
        if t.key == '[':
            j = close(ts, i)
            for part in commas(ts[i+1:j]):
                if len(part) > 1 or part and (part[0].key in env or self.variable(part[0].key)):       # an unknown name in a set, such as rfReplaceAll, is a constant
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
                value = self.call(full, self.source(ts[start:i]), args, t.line, env, statement and j+1 == len(ts))
                name, i = name+self.flat(ts[i:j+1]), j+1
            else:
                break
        if value is None:
            full = self.scoped(name[5:] if name.startswith('self.') else name)
            value = self.refer(full, self.source(ts[start:i]), t.line, env, statement and i == len(ts))
        return value, i

    @staticmethod
    def number(ts, i):
        """The value of 95 or $5F and the index after it. -1 when it is not a number."""
        base = 16 if ts[i:i+1] and ts[i].text == '$' else 10
        i += base == 16
        try:
            return int(ts[i].text, base), i+1
        except (IndexError, ValueError):
            return -1, i+1

    @staticmethod
    def letter(code):
        """What a code from 128 to 255 shows depends on the code page of the computer."""
        return query6.character(code) if 0 <= code < 128 or code > 255 else HOLE

    def read(self, name, env):
        prop = _PROPERTY.fullmatch(name)
        # The text of a list has a line break behind every line, also behind the last one.
        rows = name.endswith('.text') and (prop or dataflow.LIST_TYPE.fullmatch((self.m.info.types if self.m.info else {}).get(name[:-5], '')))
        ended = lambda text: text+'\n'*bool(rows and text and text[-1] != '\n')
        if prop and not self.testing:
            self.used(prop[1], env)
        for key in (name, name+'.text', *(kind+prop[1] for kind in ('sql:', 'later:sql:') if prop)):
            if key in env:
                if not prop and not self.testing:
                    self.round.reads(key, env, self.mine)
                if prop and prop[1] == self.into:       # Q.SQL.Text := Q.SQL.Text+' WHERE A = 1'
                    self.again = env.get('asks:sql:'+prop[1], ())
                    return tuple((query6.along(ended(text), text), at) for text, at in env[key])
                # What a component, a list or a variable held before is a part of its own text. For any other text nobody can tell what it is.
                mark = BEFORE if key in self.reader.held[self.m.path] else field(key)[0][0]
                return tuple((query6.along(ended(text.replace(BEFORE, HOLE).replace(mark, HOLE)), text), at) for text, at in begun(env[key]))
        value = self.stored(name)
        if value:
            return value
        if name in _LINEBREAK:
            return (('\n', frozenset()),)
        if name not in self.locals and name not in self.fixed:      # one build gives a constant one text
            value = self.reader.shared(self, name)
            self.fixed[name] = value and tuple(query6.apart(value))
        value = None if name in self.locals else self.fixed[name]
        if value is None and not self.testing:
            self.round.reads(name, env, self.mine)
        return value

    def refer(self, name, shown, line, env, statement):
        """A variable, a constant, a property or a routine without arguments."""
        base, _, last = name.rpartition('.')
        if last in _STRING_MEMBERS and self.is_text(base) and base in env:
            return self.lost(env[base])
        if last == 'clear' and base:
            prop = _PROPERTY.fullmatch(base)
            self.hold('sql:'+prop[1] if prop else base+'.text', EMPTY, env)
            return UNKNOWN
        if last == 'tostring' and base+'.text' in env:
            return env[base+'.text']
        if base in self.designs and last in _EDITS:
            self.edits[base].add(_EDITS[last])
        sure = last in _SURE or name in self.nested         # what a nested routine does is read in its own statements
        if base in self.designs and last in _SAVES:
            self.save(base, last, shown, line)
        elif not passive(last) and (statement or _EXECUTES.search(last)):
            if self.sends(base, last, env, shown):
                self.execute(base, shown, line, env)
            elif not base and 'sql.text' in env and last in _MEMBERS:
                self.use('component', shown, 1, line, env['sql.text'])
            elif base and last in _OPENS:
                self.opening(base, line, env)
        value = self.read(name, env)
        if value is None and name not in self.locals:
            target = self.reader.target(self.m, name, 0)
            fails = not sure and (target or not self.variable(name))
            if fails:
                self.risk(env)
            self.supply(target, [], shown, line)
            if last in self.reader.leafs or last == 'showmodal':
                self.remember(env)
            turn = defaultdict(query6.choose)
            value = self.returned(name, [], env, turn)
            if target is not None:
                self.affect(target, [], [], line, env, turn)
            self.unsure(name, target, env)
            if fails:       # also after it has set something
                self.risk(env)
        return value if value is not None else UNKNOWN

    def variable(self, name):
        """Reading a variable or a constant never fails. An unknown name can stand for a function, and a property has one behind it."""
        return bool(self.m.info) and name in self.m.info.types or name in ('true', 'false', 'nil', 'self', 'result', 'sender')

    def returned(self, name, args, env, turn):
        """Text built by another routine, with this call's arguments in place."""
        if name in self.nested:
            return self.expand(name, [], args, env)
        target = self.reader.target(self.m, name, len(args))
        if target is None or not target.result:
            return None
        return self.here(target, target.result, args, env, turn)

    def here(self, target, value, args, env, turn):
        """A value of another routine with the arguments of this call. Fields hold what they hold here."""
        given = self.given(target, args)
        value = tidy(v for text, lines in value for v in self.fill(query6.again(text, turn), lines, given, aside))
        find = (lambda name: self.round.reads(name, env, self.mine) or env.get(name) or field(name) if name not in self.locals else field(name)) if target.path == self.m.path else (
            lambda name: self.reader.values(target.path, name))
        return tuple(query6.apart(settle(value, find)))

    def given(self, target, args):
        found = dict(zip(target.params, args))
        for name in target.params[len(args):]:
            found[name] = self.value(target.defaults[name], {})
        return found

    @staticmethod
    def fill(text, lines, given, change=str):
        value, last = (('', lines),), 0
        for m in _PARAM.finditer(text):
            known = tidy((query6.along(change(query6.applied(m[0], x)), x), at) for x, at in given.get(m[1], UNKNOWN))
            value, last = join((value, ((text[last:m.start()], frozenset()),), known)), m.end()
        value = join((value, ((query6.along(text[last:], text), frozenset()),)))
        return tidy((query6.along(HOLE, x) if x == query6.LOST else x, at) for x, at in value)

    def supply(self, target, args, shown, line):
        """This call supplies the name that a helper puts into its own statement, or a statement that the helper goes on with."""
        if target is None or target is self.m or not target.patterns:
            return
        given = self.given(target, args)
        for u, text, lines in target.patterns:
            whole, turned, text = goes_on(u, text), bool(changes(text)), _FIELD.sub(HOLE, text)
            if not whole and u['kind'] != 'procedure' and any(_PARAM.match(x.lstrip()) or is_sql(visible(x)) for name in embedded(text) for x, _ in given.get(name, ())):
                whole = True        # a statement inside another one
            elif not whole and u['kind'] != 'procedure' and not named(text):
                continue
            values = self.fill(text, lines, given)
            if values:
                self.uses.append(dict(u, kind='procedure' if u['kind'] == 'procedure' else 'supply', via=shown, line=line, whole=whole, turned=turned,
                                      texts=[v for v in values if not (whole and unread(v[0]))], other=[v for v in values if whole and unread(v[0])],
                                      origin=u.get('origin', u), shape=_GIVEN.sub(HOLE, text), helper=target.name, guards=list(self.guards)))

    def call(self, name, shown, args, line, env, statement=False):
        base, _, last = name.rpartition('.')
        if last == 'format' and args and base in ('', 'sysutils'):
            return self.template(args, env)
        state = self.testing, self.mine, self.adding
        if last in _LISTS and base:         # L.Add(X+', ')
            self.testing, self.mine, self.adding = False, 'sql:'+m[1] if (m := _PROPERTY.fullmatch(base)) else base+'.text', self.raised is not None
        elif not quiet(shown):      # a text that this routine gets matters, also in a condition
            self.testing, self.mine = False, ''
        values = [self.value(a, env) for a in args]
        self.testing, self.mine, self.adding = state
        # QuoteIdent is a wrapper, not an arbitrary expression evaluator.
        # Prefer a local implementation. Only a single plain identifier is safe
        # to propagate across dialects. SQL syntax and unknown values stay open.
        if last == 'quoteident' and name not in self.nested and 1 <= len(values) <= 2:
            target = self.reader.target(self.m, name, len(args))
            if target is None:
                self.risk(env)
                def identifier(x):
                    return x if re.fullmatch(r'[A-Za-z][A-Za-z0-9_$#]*', x) and x.upper() not in oracle_sql.STOP else HOLE
                return tidy((query6.along(identifier(x), x), at) for x, at in values[0])
        if last in ('include', 'exclude') and base in ('', 'system') and len(args) == 2:
            key, flag = self.flat(args[0]), self.flat(args[1]).split('.')[-1]
            if key in env and any(_FLAG_SET.fullmatch(v) for v, _ in env[key]):
                def amended(v):
                    if not _FLAG_SET.fullmatch(v) or flag not in ('rfignorecase','rfreplaceall'):
                        return HOLE
                    bits = set(re.findall(r'rf(?:ignorecase|replaceall)', v))
                    if last == 'include':
                        bits.add(flag)
                    else:
                        bits.discard(flag)
                    return '['+','.join(sorted(bits))+']'
                env[key] = tidy((query6.along(amended(v),v), at) for v,at in env[key])
                return UNKNOWN
        if last in _STRING_MEMBERS and self.is_text(base) and base in env:
            return self.lost(env[base])
        if base in ('', 'sysutils', 'strutils'):
            if last in _PIECES and values:
                return self.lost(values[0])
            if last == 'quotedstr' and len(values) == 1:
                return tidy((query6.along("'"+x.replace("'", "''")+"'", x), at) for x, at in values[0])
            if last in _SAME and values:
                return values[0]
            if last in _CHANGES and len(values) == 1:
                value = values[0] if last.endswith('case') else self.certain(values[0])         # the blanks of a field count where another text follows
                return tidy((query6.along(query6.changed(x, _CHANGES[last], _BLANKS), x), at) for x, at in value)
            if last in ('chr', 'char', 'ansichar', 'widechar') and len(values) == 1:
                return tidy((query6.along(self.letter(int(x)) if x.isdigit() else HOLE, x), at) for x, at in values[0])
            if last == 'concat':
                return join(values)
            if last in ('ifthen', 'iif') and len(values) == 3:
                return tidy(query6.apart(values[1]+values[2]))
            if last in _REPLACES and len(values) > 2:
                flags = ''
                if last == 'stringreplace':
                    flags = self.flat(args[3]) if len(args) == 4 else ''
                    if flags.startswith('[') and flags.endswith(']'):
                        # Preserve recovery for damaged literal lists with empty slots.
                        flags = '['+','.join(filter(None, flags[1:-1].split(',')))+']'
                    if not _FLAG_SET.fullmatch(flags):
                        options = {v for v, _ in values[3]} if len(values) == 4 else set()
                        if len(options) != 1 or not _FLAG_SET.fullmatch(next(iter(options))):
                            return self.lost(values[0])
                        flags = next(iter(options))
                once = last == 'stringreplace' and 'rfreplaceall' not in flags
                return self.replaced(self.certain(values[0]), *values[1:3], once, 'rfignorecase' in flags or last.endswith('text'))
            if last in ('adjustlinebreaks', 'wraptext') and values:
                return values[0]
            if last == 'appendstr' and len(args) == 2:
                env[self.flat(args[0])] = join((values[0], values[1]))
                return UNKNOWN
        if last in _LISTS and base:
            prop = _PROPERTY.fullmatch(base)
            self.m.lines[prop[1] if prop else base] = line
            return self.collect(base, last, args, values, env)
        if name in self.nested:
            for n, value in enumerate(values):
                if any(_VERB.match(text) for text, _ in value):
                    self.use('call', shown, n+1, line, value, None, len(args), nested=True)
            return self.expand(name, args, values, env)
        if last not in _SURE:
            self.risk(env)
        lines = _PROPERTY.fullmatch(base)
        key = 'sql:'+lines[1] if lines else base+'.text'
        if last in _LOADS and (lines or key in env):
            self.hold(key, UNKNOWN, env)
        elif last == 'delete' and args and (lines or key in env):
            env[key] = self.edited(key, env, args[0], ((None, frozenset()),), '-')
        elif not base and last in _CUTS and args and env.get(self.flat(args[_CUTS[last] % len(args)])):
            env[self.flat(args[_CUTS[last] % len(args)])] = self.cut(last, args, values, env)
        target, turn = self.reader.target(self.m, name, len(args)), defaultdict(query6.choose)
        given = next((v for v in values if any(sent(text) for text, _ in v)), None)
        types = self.m.info.types if self.m.info else {}
        if args and last in ('open', 'execsql') and self.flat(args[0]) not in ('true', 'false') and (
                base in self.designs or 'sql:'+base in env or _DATASET.fullmatch(types.get(base, ''))):
            if base in self.designs:        # Q.Open('select ..') replaces the statement of Q
                self.replace(self.designs[base].sql)
            self.hold('sql:'+base, given or values[0], env)
            self.risk(env)
            self.execute(base, shown, line, env)
            return UNKNOWN
        if target is not None:
            self.reader.fed[target].update(target.params[:len(args)])
        for n, value in enumerate(values):
            self.use('call', shown, n+1, line, value, target, len(args))
            component = self.scoped(self.flat(args[n]))
            if last in _NEUTRAL or quiet(shown):
                continue
            # A helper that opens its parameter, or a name such as OpenQuery that is defined elsewhere.
            param = target.params[n] if target and n < len(target.params) else ''
            runs = param in target.opens if param else bool(_EXECUTES.search(last))
            if runs and (component in self.m.params or component not in self.designs and 'sql:'+component not in env and _DOTTED.fullmatch(component)):
                self.opening(component, line, env)      # another method can have set its SQL
            if given is not None and (component in self.designs or 'sql:'+component in env) and not (param and param in target.fills):
                if component in self.designs:       # GetRec(qryLot, 'select ..') runs a text of its own
                    self.replace(self.designs[component].sql)
                self.hold('sql:'+component, given, env)
                self.ran[component].update(text for text, _ in given)
                continue
            lines = _SQL_LINES.fullmatch(component)     # AddFilter(Q.SQL) and AddFilter(L) hand over a list of lines
            held = 'sql:'+lines[1] if lines else component+'.text'
            if param and param in target.fills:     # the helper adds a filter or opens the component
                self.receive(target, param, held if target.fills[param][0] == '.text' else 'sql:'+component, values, env, turn)
                begins = tuple(v for v in begun(env.get('sql:'+component, ())) if v[0].strip() and v[0] not in self.ran[component] and BEFORE not in v[0])
                if begins and param in target.runs and not runs:        # it runs a statement that starts here and goes on there
                    self.use('component', shown, 1, line, begins, base=component)
                    self.ran[component].update(text for text, _ in begins)
            elif target is None and statement and env.get(held, EMPTY) != EMPTY:
                self.hold(held, join((env[held], (('\n'+HOLE, frozenset()),))), env, True)       # it can add lines as well
            if param and not runs and param not in target.runs and 'sql:'+component in env:
                self.hand(component, shown, line, env['sql:'+component])
            elsewhere = not param and any(text and text not in self.ran[component] for text, _ in begun(env.get('sql:'+component, ()))) and not self.untouched(component, env)
            if elsewhere or runs and ('sql:'+component in env or component in self.designs):
                self.execute(component, shown, line, env)
        if base in self.designs and last in _SAVES:
            self.save(base, last, shown, line)
        elif not passive(last) and self.sends(base, last, env, shown) or base and last in _OPENS:
            self.execute(base, shown, line, env)
        self.supply(target, values, shown, line)
        self.gather(base, last, shown, args, values, line, target, env)
        if last in self.reader.leafs or last == 'showmodal':
            self.remember(env)
        found = self.returned(name, values, env, turn)
        if target is None and not quiet(shown):
            for arg in args:        # an empty string or query that an unknown routine gets comes back filled
                for key in (_HEAD.match(self.flat(arg))[1], 'sql:'+self.scoped(self.flat(arg))):
                    if env.get(key) and not any(text for text, _ in env[key]):
                        env[key] = UNKNOWN
                        self.round.replaces(key, [HOLE])
        elif target is not None:
            self.affect(target, args, values, line, env, turn)
        self.unsure(name, target, env)
        if last not in _SURE:       # also after it has set something
            self.risk(env)
        return found if found is not None else UNKNOWN

    def unsure(self, name, target, env, above=False):
        """Other code has run that nobody follows here. What it can set may hold something else now."""
        info, engine = self.m.info, self.reader.engine
        hit = info and (target is None or target.info) and engine.touched(info, name, target and target.info)
        if not hit:
            return
        # Several methods of this unit can have the name. When every one of them sets it, nothing is left of the old value.
        same = [] if target or '.' in name or above else self.reader.named(self.m, name)
        self.reader.called.update(same)
        leaves = [{**x.passes, **x.leaves} for x in same]
        told = {**target.passes, **target.leaves} if target and target.path == self.m.path else ()      # AFFECT has done these
        for key in list(env):
            base, sql = key.rpartition(':')[2], key.startswith(('sql:', 'later:sql:'))
            head = _HEAD.match(key)[1]
            if head in self.locals or head == 'result' or ':' in key and not sql or not env[key] or key.removeprefix('later:') in told:
                continue
            path, text = base.removesuffix('.text').split('.'), '.sql.text' if sql else '.text' if base.endswith('.text') else ''
            if hit(path[-1]+text, path[-2] if len(path) > 1 else ''):
                kept, old = key.removeprefix('later:'), {field(key)[0][0], *(t for t, _ in env[key])}
                gone = leaves and all(x.get(kept) and not any(BEFORE in t or t in old for t, _ in x[kept]) for x in leaves)
                new = ((BEFORE, frozenset()),) if sql else UNKNOWN      # another method has set the SQL, like before this one started
                value = new if gone else tidy((*env[key], *new))
                self.round.replaces(kept, [HOLE])
                if text:
                    self.hold(key, value, env, True)
                else:
                    env[key] = value

    def affect(self, target, args, values, line, env, turn):
        """What a routine changes besides its result: var parameters, and components or fields of the same form."""
        before = dict(env)
        for name, value in target.outs.items():
            n = target.params.index(name)
            if n < len(args):
                arg = self.scoped(self.flat(args[n]))
                env[arg] = self.here(target, value, values, before, turn)
                self.round.replaces(arg, [text for text, _ in value if not re.search('\x02'+name+r'\b[^\x02]*\x02', text)])
                if arg not in self.locals and '.' not in arg:
                    self.assigned.add(arg)
        if target is self.m or target.path != self.m.path:
            return
        self.reader.called.add(target)
        same = target.name.rpartition('.')[0].casefold() == self.m.name.rpartition('.')[0].casefold()
        for base, runs in target.reach.items():     # it runs what the component holds now, as it is or with something added
            if base in target.params or _HEAD.match(base)[1] in self.locals or not same and '.' not in base:
                continue
            self.used(base, env)
            now, held = env.get('sql:'+base, ()), self.holds(base, env) or NOT_SET
            for value, who in runs.items():
                value = self.here(target, value, values, before, turn)
                if now:
                    self.lent[base].setdefault(bare(begun(compose(value, now, 'free:sql:'+base in env))), set()).update(who)
                mine = tuple(v for v in compose(value, held) if BEFORE in v[0])
                if mine:
                    self.reach[base].setdefault(bare(mine), set()).update(who)
        for key, held in {**target.passes, **target.leaves}.items():
            if _HEAD.match(key)[1] in self.locals or key not in env and not key.startswith('sql:') or not same and key.startswith('sql:') and '.' not in key:
                continue
            value = self.here(target, held, values, before, turn)
            if not key.startswith('sql:'):
                env[key] = value
                self.round.replaces(key, [text for text, _ in held if field(key)[0][0] not in text])
                self.assigned.add(key)
                continue
            base, known, free = key[4:], {text for text, _ in begun(held)}, key in target.free
            left = {text for text, _ in target.left.get(base, ())}      # the other method has run the rest, or knows who does
            self.ran[base].update(text for text, _ in self.here(target, tuple(v for v in begun(held) if v[0] not in left and BEFORE not in v[0]), values, before, turn))
            if key in env:
                target.followed.add(base)
                self.m.lines[base] = line
                self.m.told[base].update((text, line) for text, _ in begun(value) if text in known)
                self.extend(key, value, free, env)
            else:       # the other method lists it. It counts here as soon as this one changes it
                self.theirs[base].update(text for text, _ in begun(value))
                self.extend('later:'+key, value, free, env)
                who = {target.key} | target.asks.get(key, set())
                env['asks:'+key] = tidy((*env.get('asks:'+key, ()), *((x, frozenset()) for x in sorted(who))))

    def receive(self, target, param, key, values, env, turn):
        """The SQL of a component, or the lines of a list, after a helper has set or extended them."""
        kind, value = target.fills[param]
        before, value = begun(env.get(key, ())), self.here(target, value, values, env, turn)
        self.extend(key, value, (kind+param if kind == 'sql:' else param+kind) in target.free, env)
        if param in target.runs:        # the helper lists what it begins, but not what this method has put in front of it
            whole = {text for text, _ in begun(env[key])}.difference(text for text, _ in before)
            self.ran[key[4:]].update(whole.intersection(text for text, _ in begun(value)) if any(START in text for text, _ in value) else whole)

    @staticmethod
    def lost(value):
        """The text has been changed in a way that nobody can follow."""
        return tidy((query6.along(query6.unsure(text), text), at) for text, at in value)

    def is_text(self, name):
        """A parameter or a variable with a string in it. Other names can stand for objects."""
        return bool(self.m.info) and self.m.info.types.get(name) in _STRINGS

    def cut(self, last, args, values, env):
        """Delete, Insert and SetLength change a string. Only a certain position gives a certain text."""
        name, out = self.flat(args[_CUTS[last] % len(args)]), []
        unclear = lambda: self.lost(pair(env[name], values[0]) if last == 'insert' else env[name])
        if len(args) != 2+(last != 'setlength'):
            return unclear()
        where, count = self.flat(args[1+(last == 'insert')]), self.flat(args[2]) if last == 'delete' else '0'
        end = re.fullmatch(r'length\('+re.escape(name)+r'\)((?:[+-]\d+)*)', where)
        if not (end or where.isdigit()) or not (count.isdigit() or count == 'length('+name+')'):
            return unclear()
        for text, at in self.certain(env[name]):
            if not text and last == 'delete':
                out.append((text, at))
                continue
            parts = query6._OPEN.split(text)
            size = int(count) if count.isdigit() else len(text)
            first = len(text)+sum(map(int, re.findall(r'[+-]\d+', end[1]))) if end else int(where)
            start = first-(last != 'setlength')         # characters that stay in front
            if end:         # counted from the end, so the end has to be known
                sure = start >= len(text)-len(parts[-1])
            else:
                sure = len(parts) == 1 or start+size <= len(parts[0])
            if not sure or not 0 <= start <= len(text):
                return unclear()
            rest = '' if last == 'setlength' else text[start+size:]
            out += pair(((query6.along(text[:start], text), at),), values[0] if last == 'insert' else EMPTY, lambda a, b: a+b+rest)
        return tidy(out)

    @staticmethod
    def owned(name):
        """A string list property of a component, such as Lookup.SelectText. Memo lines are for display."""
        return '.' in name and name.rpartition('.')[2] not in _SHOWN_LISTS | _DISPLAY

    def gather(self, base, last, shown, args, values, line, target, env):
        """AddSQL(Q, 'select ..'); AddSQL(Q, 'from ..'): one object receives a statement in parts."""
        texts = [n for n, value in enumerate(values) if any(lines for _, lines in value)]
        # A query execution or a UI call does not append to a generic buffer.
        # Flush fragments only within one receiver, method and argument slot.
        if (last in {'execsql','execute','query','getresults','getvar','getcol','open','runsql','execquery'}
                or display_use(shown) or any((receiver(shown), n+1) in self.reader.registered for n in texts)):
            return
        if len(texts) != 1 or quiet(shown) or base and passive(last):       # Q.FieldByName('A') adds nothing
            return
        if target is not None and target.forwards(texts[0]+1):      # it is known what the helper does with each part
            return
        first = args[0]
        thing = base or (self.flat(first) if texts[0] and all(t.key == '.' or word(t) for t in first) else last)
        key, piece = 'sum:'+thing+':'+last+':'+str(texts[0]), values[texts[0]]
        if any(_VERB.match(text) or _COMMAND.match(text) for text, _ in piece):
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
        if last == 'insert' and len(values) == 2 and (prop or key in env):
            env[key] = self.edited(key, env, args[0], values[1], '+')
        elif last in ('add', 'append') and values or last == 'insert' and len(values) == 2:
            if prop:
                self.used(prop[1], env, False)
            else:
                self.round.reads(key, env, key)
            # Every item is a line of its own, also after Text := '...'.
            start = env.get(key)
            if start is None:       # SQL.Add('AND A = 1') extends what another method, the form or the caller has set
                start = self.start(key, env)
                if not prop and base not in self.m.params:
                    start = compose(start, EMPTY)
            before = tuple((query6.along(x+'\n', x) if x and x[-1] not in ('\n', START) else x, y) for x, y in start)
            env[key] = tuple((query6.along(START+x[m.end():], x), y) if (m := _BEGINS.match(x)) else (x, y)
                             for x, y in join((before, values[-1], (('\n', frozenset()),))))
        elif last == 'addstrings' and values and env.get(key, EMPTY) != EMPTY:
            if prop:
                self.used(prop[1], env, False)
            env[key] = join((env[key], (('\n', frozenset()),), values[0]))
        elif last in ('assign', 'addstrings') and values:
            self.hold(key, values[0], env)
        return UNKNOWN

    def template(self, args, env):
        """Format(text, [values]). Only values that are completely known are inserted."""
        a = args[1] if len(args) > 1 else []
        inner = commas(a[1:-1]) if a and a[0].key == '[' else []
        given = [self.value(x, env) for x in inner]
        known = tuple(v[0][0] if len(v) == 1 and not query6._OPEN.search(v[0][0]) else None for v in given)
        out = []
        for text, lines in self.value(args[0], env):
            value, count, parts = (('', lines),), 0, query6._OPEN.split(text)
            for n, piece in enumerate(parts):
                if n % 2:       # a text from a caller can hold values as well
                    more = any(not m[1] and not m[6] for part in parts[n+1::2] for m in _FORMAT.finditer(part))
                    value = join((value, ((query6.later(piece, formatted, known, count, more), frozenset()),)))
                    continue
                last = 0
                for m in _FORMAT.finditer(piece):
                    if m[6]:
                        part = (('%', frozenset()),)
                    else:
                        index = (int(m[1]) if m[1] else count)+(m[3] == '*')+(m[4] == '*')
                        count = index+1
                        part = given[index] if index < len(given) else UNKNOWN
                        if m[3] or m[4] or m[5].lower() not in 'sdu':
                            part = tidy((query6.along(shaped(x, m), x), at) for x, at in part)
                    value = join((value, ((piece[last:m.start()], frozenset()),), part))
                    last = m.end()
                value = join((value, ((piece[last:], frozenset()),)))
            out.extend(value)
        return tidy(out)

    # -------------------------------------------------------------- observations
    def early(self, text):
        """A part of a statement that is left when nobody has set the field in front of it yet, see Reader.alone."""
        ways = getattr(text, 'ways', ())
        return bool(ways) and all(any(way.get(choice) == {None} for choice in self.begins.values()) for way in ways) and not (
            unread(text) or stands(text) or _GIVEN.search(text))

    def use(self, kind, via, position, line, value, target=None, count=1, base='', nested=False):
        """A place that receives a text. Paths whose text cannot be read are kept beside the others."""
        value = [v for v in value if not self.early(v[0])] or value
        u = dict(kind=kind, via=via, position=position, count=count, line=line, base=base, own=_HEAD.match(base)[1] in self.locals,
                 target=target, guards=list(self.guards), nested=nested)
        value = ((p[0].partition(':')[0]+'\x02' if (p := _PARAM.fullmatch(text.strip())) and ':' in p[0] and query6.trimmed_only(p[0]) else text, at) for text, at in bare(begun(value)))
        if self.reader.sort(u, tuple(value)):
            self.uses.append(u)

    def execute(self, base, via, line, env):
        self.used(base, env)
        value = begun(env.get('sql:'+base, ())) or tuple(v for k, x in env.items() if re.fullmatch(re.escape(base)+r'\.(?!\w*'+_SETTINGS+r')\w*sql\w*(\.text)?', k) for v in x)
        design = self.designs.get(base)
        if design and design.asks:      # a client dataset sends what the query behind its provider holds
            other = base[:-len(design.part.name)]+design.asks if base.endswith(design.part.name) else ''
            if other in self.designs and not self.untouched(other, env):
                return self.execute(other, via, line, env)
            if other:
                self.opening(other, line, env)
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
        head = _HEAD.match(base)[1]
        if head in self.locals and head not in self.m.params:
            value = compose(value, EMPTY)       # a component of this method starts without SQL
        direct = [(kind, env[kind+':'+base]) for kind in ('table', 'procedure') if env.get(kind+':'+base)]
        if direct and all(not text.strip() for text, _ in value):
            value = ()      # TTable and TStoredProc run without SQL
        if 'fetch' in via.rpartition('.')[2].lower() and value and all(text in self.ran[base] for text, _ in value):
            return      # rows of a query that is open already
        self.use('component', via, 1, line, value, base=base)
        self.ran[base].update(text for text, _ in value)
        # Its own statement, also ALTER TABLE .., or one that the callers pass on. They list it themselves.
        own = any(acts(text) or _PARAM.search(text) for text, _ in value)
        if not own or any(BEFORE in text for text, _ in value) or self.untouched(base, env) or 'asks:sql:'+base in env:
            self.opening(base, line, env)       # the statement, or a part of it, was set by another method
        for kind, given in direct:
            self.use(kind, via, 1, line, given)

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
    def replaced(text, old, new, once=False, fold=False):
        """StringReplace on the known parts of a text. With an unknown search text the result is unknown."""
        if any(not x or query6._OPEN.search(x) for x, _ in old):
            return Walk.lost(text)
        pairs, whole = query6.product([(x, a, o) for x, a in text for o, _ in old], new)
        out = []
        for (x, a, o), (y, b) in pairs:
            done = query6.exchanged(x, o, y, once, fold)
            out.append((query6.along(done, x, y), a if done == x else a | b))
        return tidy(out+[(MORE, frozenset())]*(not whole))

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

    def certain(self, value):
        """A function needs the text itself. Put in what other methods give to a field, and remember where it comes from."""
        def find(name):
            path, source = self.m.path, (field(name)[0][0], 0)
            self.reader.asked[path].add(name)
            choice = self.begins.setdefault(name, query6.choose())      # two functions of the field see the same text
            found = [(query6.along(text, query6.branch(choice, text)), at) for text, at in self.reader.values(path, name, source=source)]
            if name in self.reader.held[path] and self.reader.blank(path, name):
                found.append((query6.along('', query6.branch(choice, None)), frozenset()))
            return tuple((text, at | {source}) for text, at in found)
        return settle(value, find)

    def edited(self, key, env, ts, new, op='='):
        """SQL[3] := text, SQL.Insert(3, text) and SQL.Delete(SQL.IndexOf(Order)). NEW is the line, or None without one."""
        index, keys, free = self.flat(ts), [t.key for t in ts], 'free:'+key in env
        number = re.fullmatch(r'(?:[\w.]+\.)?(count)((?:[+-]\d+)*)|()(\d+(?:[+-]\d+)*)', index)
        end, n = (number[1], sum(map(int, re.findall(r'[+-]?\d+', number[2] or number[4] or '')))) if number else ('', None)
        value, wanted, out = self.certain(self.start(key, env)), (), []
        if not end:         # SQL[2] counts from a beginning that this method knows
            value = begun(value)
        if 'indexof' in keys and keys[-1] == ')':
            part = ts[keys.index('indexof')+2:-1]
            wanted, name = self.value(part, env), self.flat(part)
            if len(part) == 1 and name not in self.locals and (name in env or wanted == UNKNOWN):       # a field such as FOrder
                wanted = self.certain(env.get(name) or field(name))
        for line in (line for line, _ in wanted if line):
            out += pair(value, new, lambda a, b: sought(a, line, op, b, free))
        return tidy(out) if out else pair(value, new, lambda a, b: put(a, op, end, n, b, free))

    def hold(self, key, value, env, free=None):
        """A list or a statement gets a complete text. Remember whether its lines can still be counted."""
        if free is None:        # nothing is left of what this method or another one has set
            self.leave(key, env)
            self.round.replaces(key.removeprefix('later:'), [text for text, _ in value])
            for kind in ('asks:', 'later:', 'free:later:'):
                env.pop(kind+key, None)
        env[key] = value
        if any(query6._OPEN.search(text) for text, _ in value) if free is None else free:
            env['free:'+key] = value
        else:
            env.pop('free:'+key, None)

    def leave(self, key, env):
        """A component gets another statement. Keep the old one, in case that nobody runs it."""
        name = key.removeprefix('sql:')
        if name != key and _HEAD.match(name)[1] not in self.locals:
            form = self.designs[name].sql if name in self.designs else ()
            self.gone[name].update(v for v in bare(begun(env.get(key, ()))) if sent(v[0]) and BEFORE not in v[0] and v not in form)

    def extend(self, key, value, free, env):
        """What another routine makes of the SQL that is there."""
        there = self.start(key, env)
        before = 'free:'+key in env
        sure = [text for text, _ in value if BEFORE not in text]
        if sure:
            self.round.replaces(key.removeprefix('later:'), sure)
        if not any(BEFORE in text for text, _ in value):
            env.pop('asks:'+key.removeprefix('later:'), None)
            self.leave(key, env)
        self.hold(key, compose(value, there, before), env, free or before and any(BEFORE in text for text, _ in value))

    def start(self, key, env):
        """The SQL of a component. As long as this method has not set it, a method called from here or any other one has."""
        self.used(key.removeprefix('later:').removeprefix('sql:'), env, False)
        if key in env:
            return env[key]
        if env.pop('free:later:'+key, None):
            env['free:'+key] = EMPTY
        return env.pop('later:'+key, ((BEFORE, frozenset()),))

    def error(self, ts, env):
        """RAISE with a message. The identifier form is read by delphi_routes."""
        a = next((i for i, t in enumerate(ts) if t.key == '('), None)
        if a is None or not ts[a-1].key.startswith('create'):
            return
        args = commas(ts[a+1:close(ts, a)])
        if not args or not any(t.text[0] == "'" for t in args[0]):
            return
        value = self.template(args, env) if ts[a-1].key == 'createfmt' else self.value(args[0], env)
        texts = [' '.join(visible(text).replace(HOLE, '⟨?⟩').split())[:300] for text, _ in value]
        text = next((x for x in texts if re.search(r'\w', x.replace('⟨?⟩', ''))), '')     # _('Lot on hold') may also give something unknown
        if text:
            self.errors.append(dict(line=ts[0].line, end=ts[-1].last, message=text, known='⟨?⟩' not in text and len(value) == 1,
                                    guard=self.guards[-1] if self.guards else None))


class Reader:
    """All Delphi methods of one snapshot."""
    def __init__(self, lines, symbols, engine, cfg):
        self.engine = engine
        self.methods, self.at = [], {}
        self.registered = {(r['call'].casefold(), r['sql_arg']) for r in cfg.get('patterns', [])+cfg.get('reviewed', []) if r.get('mode') != 'IGNORE'}
        self.consts, self.joined = defaultdict(dict), {}        # unit -> constants with a text, and those that may join others
        self.starts = {}            # (unit, variable) -> what it holds before any method has run
        self.imports = defaultdict(list)        # unit -> the units it uses in order, and whether every build does
        self.crowded = []           # constants with more combinations of build settings than are read
        self.fields = defaultdict(dict)         # (unit, name) -> what each method gives to it
        self.held = defaultdict(set)    # unit -> its fields and variables that hold SQL
        self.asked = defaultdict(set)   # unit -> fields whose values a method needs while it is read
        self.called = set()             # methods that others call while they are read. They can change fields and components
        self.seen_by = defaultdict(set)         # method -> those that it has asked for their texts
        self.turn = 0                   # how often methods have been read again
        self.busy, self.targets = set(), {}
        self.fed = defaultdict(set)     # method -> parameters that some call in this project supplies
        self.idle = []      # SQL that was set and is not run anywhere in its class: method, component, line, and the literals of one that was replaced
        self.again = []     # (method, component, text, places): a statement that other methods run once more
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
        for path in sorted(p for p in lines if p.lower().endswith('.pas')):
            marks = []
            tokens = delphi._lex('\n'.join(lines[path]), ignore, marks)
            starts = [t.line for t in tokens]
            keys = [t.key for t in tokens]
            self.units[keys[1] if keys[:1] == ['unit'] and keys[1:] else ''].add(path)
            some = query6.regions(marks, len(tokens))
            for i in (i for i, k in enumerate(keys) if k == 'uses'):
                self.imports[path] += ((keys[j], not any(a <= j < b for a, b, _ in some)) for j in range(i+1, delphi._semicolon(keys, i))
                                       if word(tokens[j]) and keys[j] != 'in' and keys[j-1] != '.')
            inside = lambda a, b: [(n-a, *rest) for n, *rest in marks if a < n < b]
            items = sorted(wanted[path], key=lambda s: (s['start'], -s['end']))
            around = []         # another parser reports nested routines on their own
            for s in items:
                while around and not (around[-1].start < s['start'] and s['end'] <= around[-1].end):
                    around.pop()
                a, b = (0, 0) if around else self.cut(tokens, keys, bisect.bisect_left(starts, s['start']), s)
                method = Method(path, s['name'], s['start'], s['end'], tokens[a:b], info.get((path, s['start'])), inside(a, b))
                if around:
                    around[-1].inner.append(method)
                else:
                    self.methods.append(method)
                    self.at[path, s['start']] = method
                around.append(method)
            self.constants(path, tokens, keys, [(s['start'], s['end']) for s in items], inside)
        self.leafs = defaultdict(list)
        for m in self.methods:
            self.leafs[m.leaf].append(m)
        self.known = {name for group in self.consts.values() for name in group}
        while more := [key for key, group in self.joined.items() if not self.known.isdisjoint(t.key for ts in group for t in ts[1:])]:
            for path, name in more:         # SQL_ALL = SQL_HEAD + SQL_TAIL
                self.consts[path].setdefault(name, []).extend(self.joined.pop((path, name)))
                self.known.add(name)

    @staticmethod
    def cut(tokens, keys, i, s):
        """Where the tokens of one method begin and end, even when several share a line."""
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
                return i, end+1 if end is not None else next((j for j in range(i, len(tokens)) if tokens[j].line > s['end']), len(tokens))
        return 0, 0

    def constants(self, path, tokens, keys, methods, inside):
        """Unit level constants, resource strings and variables that start with a text. A build setting can give one name several texts."""
        i = depth = 0
        while i < len(tokens):
            depth = 0 if keys[i] in ('interface', 'implementation', 'type', 'begin', 'end') else depth+(keys[i] == '(')-(keys[i] == ')')
            # PROCEDURE A(CONST X: STRING = 'A') declares a parameter.
            if keys[i] not in ('const', 'resourcestring', 'var', 'threadvar') or depth > 0 or any(a <= tokens[i].line <= b for a, b in methods):
                i += 1
                continue
            variables = keys[i] in ('var', 'threadvar')
            i += 1
            while i+1 < len(tokens) and word(tokens[i]) and keys[i+1] in ('=', ':', ','):
                stop = delphi._semicolon(keys, i)
                if variables and '=' in keys[i:stop] and 'array' not in keys[i:stop]:
                    texts = self.starts.setdefault((path, keys[i]), [])
                elif not variables and any(t.text[0] == "'" for t in tokens[i:stop]):
                    texts = self.consts[path].setdefault(keys[i], [])
                elif not variables and '=' in keys[i:stop] and keys[i:stop].count('(') == keys[i:stop].count(')'):
                    texts = self.joined.setdefault((path, keys[i]), [])
                else:
                    i = stop+1
                    continue
                versions, whole = query6.builds(tokens[i:stop+1], inside(i, stop+1), fits)
                texts += (ts[:-1] if ts[-1].key == ';' else ts for ts in versions)
                if not whole:
                    self.crowded.append((path, tokens[i]))
                i = stop+1

    def literal(self, walk, ts, env):
        """Value of `name = text` or of every element of a constant array."""
        keys = [t.key for t in ts]
        if '=' not in keys:
            return UNKNOWN
        right = ts[keys.index('=')+1:]
        if 'array' in keys[:keys.index('=')] and right and right[0].key == '(':
            return tidy(v for part in commas(right[1:-1]) for v in walk.value(part, env))
        return walk.value(right, env)

    def shared(self, walk, name):
        """A constant of this unit or an imported one. The last unit of USES hides the others."""
        path = walk.m.path
        unit, _, short = name.rpartition('.')
        if short not in self.known:
            return None
        found, busy = [], self.busy
        steps = [(self.units.get(unit, ()), True)] if unit else [((path,), True)]
        if not unit:
            steps += ((self.units.get(name, ()), sure) for name, sure in reversed(self.imports.get(path, ())))
        for places, sure in steps:
            here = [(place, ts) for place in sorted(places) for ts in self.consts.get(place, {}).get(short, ()) if (place, short) not in busy]
            found += here
            if here and sure:       # {$IFDEF X} uA {$ELSE} uB {$ENDIF}: every one of them can supply it
                break
        if not found:
            return None
        self.busy = busy | {(place, short) for place, _ in found}
        value = tidy(v for place, ts in found for v in self.literal(Walk(self, Method(place, '', 0, 0, [], None)), ts, {}))
        self.busy = busy
        return value

    def values(self, path, name, busy=(), source=None):
        """Everything that the methods of a unit give to a field. One that only adds to it continues what the others set.

        SOURCE marks the texts that were made from this field. FSQL := StringReplace(FSQL, ..) must not feed itself.
        """
        given = self.fields.get((path, name), {}) if name not in busy else {}       # empty until a method fills it
        found = tidy(v for value in given.values() for v in value if v[0] and source not in v[1])
        put = lambda group: settle(group, lambda n: field(n) if n == name else self.values(path, n, (*busy, name), source))
        mark = field(name)[0][0]
        whole, more = put(tuple(v for v in found if mark not in v[0])) or UNKNOWN, tuple(v for v in found if mark in v[0])
        return tidy((*whole, *pair(put(more), whole, lambda a, b: a.replace(mark, b)), *put(self.alone(path, name, more))))

    def blank(self, path, name):
        """Can this field be empty? Only one that gets a text before any other method runs, and that nobody clears, cannot."""
        given = self.fields.get((path, name), {})
        return not any(m is None or m.leaf in _FIRST_CALLS for m in given) or any(not text for value in given.values() for text, _ in value)

    def alone(self, path, name, value):
        """The statements that are complete without this field."""
        mark = field(name)[0][0]
        return tuple((rest, at) for text, at in value if stands(rest := text.replace(mark, ''))) if value and self.blank(path, name) else ()

    def begins(self, path, name):
        """What methods have put into a field while it was still empty: the first condition of a filter. It is no statement of its own."""
        mark = field(name)[0][0]
        found = tidy((rest, at) for value in self.fields.get((path, name), {}).values() for text, at in value
                     if mark in text and (rest := text.replace(mark, '')) and not stands(rest)) if self.blank(path, name) else ()
        return settle(found, lambda other: self.values(path, other, (name,)))

    def sort(self, u, value):
        """Tell the texts of a use from those that cannot be read, and from what is no statement at all."""
        named_ = u['kind'] in NO_NAME
        texts = [v for v in value if _GIVEN.search(v[0]) and not unread(v[0]) or readable(v[0]) or named_ and v[0] not in (HOLE, '')]
        # DROP TABLE and other statements without a query are kept beside the texts that nobody can read.
        alone = u['kind'] == 'component' or u['kind'] == 'call' and self.hands_on(u['target'], u['position'])
        other = [v for v in value if v not in texts and (unread(v[0]) or command(v[0], alone))]
        if u['kind'] != 'component':
            if not (named_ or texts or self.receives(u['via'], u['position'], u['target'])):
                other = [v for v in other if u['kind']=='call' and direct_command(u['via'],u['position'],v[0])]
        elif value and not texts and not other:
            other = [(HOLE, frozenset())]       # a component that runs nothing gets its SQL in a way not seen here
        u['texts'], u['other'] = texts, other
        return texts or other

    @staticmethod
    def hands_on(target, position):
        """Does this method run, or pass on, the whole text that it gets here?"""
        name = target.params[position-1] if target and position <= len(target.params) else ''
        return bool(name) and any((p := _PARAM.match(text.lstrip())) and p[1] == name for u in target.uses for text, _ in u['texts'])

    def receives(self, via, position, target):
        """Is SQL known to go to this argument? Then an unknown text is worth a note."""
        if target is None:
            return (receiver(via), position) in self.registered
        name = target.params[position-1] if position <= len(target.params) else ''
        return bool(name and target.info) and target.info.types.get(name) in _STRINGS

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

    def named(self, method, leaf):
        """The methods that a call can mean when several have its name: those of the same class and unit, or none."""
        found = [x for x in self.leafs.get(leaf, ()) if self.sees(method, x)]
        near = [x for x in found if x.path == method.path and x.name.rpartition('.')[0].casefold() == method.name.rpartition('.')[0].casefold()]
        found = near or (found if all(x.path == method.path for x in found) else [])
        self.seen_by[method].update(found)
        return found

    def target(self, method, name, count):
        key = method, name, count
        if key not in self.targets:
            found = self.engine.resolve(method.info, name, count)[0] if method.info else None
            self.targets[key] = self.at.get((found.path, found.start)) if found else None
            self.seen_by[method].add(self.targets[key])
        return self.targets[key]

    @staticmethod
    def sees(method, other):
        """Can this method call the other one? It has to stand in the same unit or in one of USES."""
        return method.path == other.path or not method.info or not other.info or other.info.unit.casefold() in method.info.imports

    def order(self, names):
        """A method comes after those that it calls, so that it is seldom read again."""
        uses, place = defaultdict(set), {}
        for m, used in zip(self.methods, names):
            uses[m.leaf] |= used
        calls = lambda name: iter(sorted(uses[name] & uses.keys()))
        for first in uses:
            entered, stack = {first}, [(first, calls(first))]*(first not in place)
            while stack:
                name, rest = stack[-1]
                step = next((x for x in rest if x not in place and x not in entered), None)
                if step is None:
                    place[name] = len(place)
                    stack.pop()
                else:
                    entered.add(step)
                    stack.append((step, calls(step)))
        return place

    def read(self):
        """Read every method that may hold SQL. Read a method again when a name it uses gained text."""
        texts = self.known | _MEMBERS | {'raise'} | self.forms.known
        names = [frozenset(t.key for t in m.tokens) for m in self.methods]
        todo = [m for m, used in zip(self.methods, names) if used & texts or any('sql' in k for k in used) or
                any(t.text[0] == "'" and _HINT.search(t.text) for t in m.tokens) or
                m.info and any(m.info.types.get(p) in _STRINGS for p in m.info.byref) or gives(m)]
        for (path, name), group in self.starts.items():
            walk = Walk(self, Method(path, '', 0, 0, [], None))
            self.give(path, name, None, tidy(v for ts in group for v in self.literal(walk, ts, {})))
        place, seen, clock, asked = self.order(names), {}, itertools.count(1), defaultdict(set)
        grown = Counter()           # how often in a row has a method told the others more than before?
        for self.turn in range(ROUNDS):
            news = defaultdict(dict)    # (unit, name) -> methods that tell more under this name, whether they hear it as well, and when. No unit: everybody
            for m in sorted(todo, key=lambda m: place[m.leaf]):
                seen[m] = now = next(clock)
                before, inside, size = m.summary(), m.within(), m.size()
                walk = Walk(self, m).run()
                grown[m] = grown[m]+1 if m.size() > size else 0
                if before != m.summary():
                    news['', m.leaf][m, False] = now
                if inside != m.within():
                    news[m.path, m.leaf][m, False] = now
                for name in self.asked[m.path]-asked[m.path]:       # a method that gives it a text without any SQL has not been read yet
                    news[m.path, _HEAD.match(name)[1]].setdefault((None, True), .5)
                    asked[m.path].add(name)
                for name in m.leaves:       # a method that only passes the component on, or opens it again, shows no SQL
                    if name.startswith('sql:'):
                        news[m.path, _HEAD.match(name[4:])[1]].setdefault((None, True), .5)
                for name, value in walk.fields.items():
                    if self.give(m.path, name, m, tidy((_PARAM.sub(HOLE, x), y) for x, y in value)):
                        news[m.path, _HEAD.match(name)[1]][m, True] = next(clock)       # SQL[0] is told to whoever uses SQL
            for m in self.took(seen):       # whoever calls it sends a statement, even when no word in that method tells so
                news['', m.leaf].setdefault((m, False), .5)
            heard = defaultdict(set)
            for unit, name in news:
                heard[unit].add(name)

            def tell(m, used):
                """Those that have news for a method. Who has read a name after it gained its text knows it already."""
                return (who for unit in ('', m.path) for name in used & heard[unit] for (who, too), when in news[unit, name].items()
                        if when > seen.get(m, 0) and (too or who is not m and (who in self.seen_by[m] if m in seen else self.sees(m, who))))
            todo = []
            for m, used in zip(self.methods, names):
                if m in self.called and m not in seen or any(True for _ in tell(m, used)):
                    # Methods that call each other are a loop. Their texts could grow in every round of it, and nobody would ever be done.
                    if m.heavy or m in seen and all(grown[who] >= query6.MAX_TURNS-1 and who.size() > MAX_GROWTH for who in tell(m, used)):
                        m.short = m.short or m.start
                    else:
                        todo.append(m)
            if not todo:
                break
        for m in todo:
            m.short = m.short or m.start
        self.finish()
        self.elsewhere()
        return self

    def took(self, methods):
        """The methods that turn out to receive a whole statement in a parameter, or in one more of them."""
        grown, more = set(), True
        while more:
            more = set()
            for m in methods:
                found = {p[1] for u in m.uses if not u.get('nested') and (u['kind'] == 'component' or u['kind'] == 'call' and (
                         received(u) in u['target'].takes if u['target'] else (receiver(u['via']), u['position']) in self.registered))
                         for text, _ in u['texts'] if (p := _PARAM.match(text.lstrip()))}
                if found-m.takes:
                    m.takes |= found
                    more.add(m)
            grown |= more
        return grown

    def give(self, path, name, m, value):
        """Remember what a method gives to a field. Must those that use the field be read again?"""
        if value == self.fields[path, name].get(m):
            return False
        self.fields[path, name][m] = value
        first = name not in self.held[path] and any(_HINT.search(x) for x, _ in value)
        if first:
            self.held[path].add(name)
        return first or name in self.asked[path]        # a mark stands for the values of any other field

    def finish(self):
        """Fields get their values once every method is known. A statement can also run before anybody has set one."""
        ready = {}

        def put(m, value):
            value = tuple(value)
            for name in dict.fromkeys(n for text, _ in value for n in _FIELD.findall(text)):
                if (m.path, name) not in ready:
                    ready[m.path, name] = self.values(m.path, name), self.begins(m.path, name)
                mark, (whole, parts) = field(name)[0][0], ready[m.path, name]
                there = [v for v in value if mark in v[0]]
                fill = lambda some: pair(there, some, lambda a, b: a.replace(mark, b))
                value = tidy([*(v for v in value if mark not in v[0]), *fill(whole), *self.alone(m.path, name, there), *(v for v in fill(parts) if stands(v[0]))])
            return value
        for m in self.methods:
            for u in m.uses:
                if any('\x03' in text for text, _ in u['texts']+u['other']):
                    self.sort(u, put(m, u['texts']+u['other']))
            m.uses = [u for u in m.uses if u['texts'] or u['other']]
            m.left = {k: put(m, v) for k, v in m.left.items()}
            m.handed = {k: (via, line, bare(put(m, given))) for k, (via, line, given) in m.handed.items()}
            m.lent = {k: [(bare(put(m, value)), who) for value, who in held] for k, held in m.lent.items()}
            m.leaves = {k: bare(put(m, begun(v))) for k, v in m.leaves.items()}
            m.result = bare(put(m, m.result))

    def elsewhere(self):
        """Forms often set the SQL of a component in one event and open it in another."""
        ran, held = defaultdict(dict), defaultdict(dict)
        for m in self.methods:
            place = m.path, m.name.rpartition('.')[0].casefold()
            for name in m.opens:
                ran[(*place, name)].setdefault(m.name, m)
                part = self.components(m)[name].part if name in self.components(m) else None
                self.openers.setdefault((part.form.cls, part.name) if part else (place[1], name), m.name)
            for key, value in m.leaves.items():
                if key.startswith('sql:'):
                    held[(*place, key[4:])][m] = [v for v in value if BEFORE not in v[0]]
            for key in m.saves:
                self.savers.setdefault(key, m.name)
        for m in self.methods:
            place = m.path, m.name.rpartition('.')[0].casefold()

            def goes_on(name, value):
                """What this method makes of the SQL that the others, or an earlier call, have left in a component. And what nobody can read."""
                there = held[(*place, name)]
                free = any('sql:'+name in x.free for x in there)
                texts, rest = self.continued(m, name, value, tidy(v for x, left in there.items() if x is not m for v in left), free)
                return texts+[v for v in self.continued(m, name, value, there[m], free)[0] if v not in texts] if there.get(m) else texts, rest
            for u in m.uses:
                if u.get('base') and not u['own']:
                    name, value = u['base'], u['texts']+u['other']
                    known = {text for left in held[(*place, name)].values() for text, _ in left}       # their method lists these and says where they run
                    ends = {text for text, _ in m.leaves.get('sql:'+name, ())}
                    stays = [v for v in value if BEFORE in v[0] and v[0].strip() != BEFORE and v[0] in ends]
                    if stays and (found := self.places(ran[(*place, name)], name, m)):      # it is still there when another method opens the component
                        self.again += ((m, name, v, found) for v in goes_on(name, stays)[0])
                    more, rest = goes_on(name, value)
                    u['texts'] = [v for v in u['texts'] if BEFORE not in v[0]]+[v for v in more if v[0] not in known]
                    u['other'] = [v for v in u['other'] if BEFORE not in v[0]]+[v for v in rest if v[0] not in known]
            where = {(name, v): (0, self.places(ran[(*place, name)], name, m)) for name, value in m.left.items() for v in value}
            for name, lent in m.lent.items():       # what a call has run, whether this method has replaced it afterwards or not
                for number, (value, who) in enumerate(lent, 1):
                    found = [dict(file=x.path, line=n, method=x.name) for x, n in sorted(who, key=lambda x: (x[0].name, x[1]))]
                    for v in value:
                        if v[0] in m.shown[name]:
                            self.again += ((m, name, x, found) for x in (goes_on(name, (v,))[0] if BEFORE in v[0] else (v,)))
                        else:
                            once_more(where.setdefault((name, v), (number, []))[1], found)
            for key, value in m.leaves.items():     # the same statement runs again wherever a method only opens the component
                name = key.removeprefix('sql:')
                if name != key and (found := self.places(ran[(*place, name)], name, m)):
                    self.again += ((m, name, v, found) for v in bare(begun(value)) if BEFORE not in v[0])
            groups = {}
            for (name, v), (number, found) in where.items():        # texts that one place can choose from stay together
                groups.setdefault((name, number, str(found)), (found, []))[1].append(v)
            for (name, *_), (found, value) in groups.items():
                line = m.last(value, name)
                more, rest = goes_on(name, value)
                texts = [v for v in value if not unread(v[0])]+more
                changed = () if found else self.places(ran[(*place, name)], name, m, True)
                if found or texts and changed:
                    other = [v for v in value if unread(v[0]) and BEFORE not in v[0] and v[0] not in m.told[name]]+rest
                    m.uses.append(dict(kind='component', via=name+'.SQL', position=1, count=1, line=line, texts=texts, other=other, target=None, guards=[], base=name,
                                       note='在 '+shown_at(found or changed)+('執行' if found else '接上其他文字後執行'), runs={text: found for text, _ in texts+other}))
                elif texts and name in m.handed and (given := goes_with(value, m.handed[name][2])):
                    via, line, _ = m.handed[name]
                    m.uses.append(dict(kind='component', via=via, position=1, count=1, line=line, texts=[v for v in given if not unread(v[0])]+goes_on(name, given)[0],
                                       other=[], target=None, guards=[], note='元件交給 '+via+'，沒看到開啟它的程式'))
                elif name not in m.followed:
                    self.idle.append((m, name, line, None))
            for name, gone in m.gone.items():
                self.idle += ((m, name, m.last((v,), name), v[1]) for v in gone)

    @staticmethod
    def places(ran, name, method, more=False):
        """Where methods run what this one leaves in a component. It can do so itself, the next time that it is called. MORE: after a change."""
        return [dict(file=m.path, line=n, method=m.name) for _, m in sorted(ran.items())
                for n, whose in sorted(m.opened.get(name, {}).items()) if whose & {(MORE, not more), (method.key, not more)}]

    def continued(self, m, name, value, given, free):
        """SQL.Add('AND A = 1') continues what other methods set. Without one, only a known form shows what was there."""
        value = [v for v in value if BEFORE in v[0]]
        if not value:
            return [], []
        some = [(HOLE if text == MORE else text, at) for text, at in given if text.strip()] or EMPTY[:name in self.components(m)]
        # A method that only clears it: what is added here has to be a statement of its own.
        alone = [v for v in compose(value, EMPTY, free) if stands(v[0])] if len(some) < len(given) else []
        # SQL[0] := 'SELECT ..' starts the statement, whatever the other lines are.
        value = compose(value, some, free) if some else [(_FIRST.sub(lambda m: m[2]+BEFORE+'\n', text), at) for text, at in value]
        value = tidy([v for v in value if v[0].strip()]+alone)
        texts = [v for v in value if stands(v[0])]
        return [(text.replace(BEFORE, HOLE), at) for text, at in texts], [v for v in value if v not in texts]


def once_more(places, more):
    """Another method opens the component again. Its place is kept beside the statement."""
    places += (x for x in more if x not in places)


def goes_with(value, given):
    """The texts that a helper got with a component, also when something was added afterwards. Without GIVEN all of them."""
    return tuple(v for v in value if not given or any(text.strip() in v[0] for text, _ in given))


def shown_at(places):
    return '、'.join(x['method']+' 第 '+str(x['line'])+' 行' for x in places[:3])+('等 '+str(len(places))+' 處' if len(places) > 3 else '')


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
    text = query6.repair(plain(text))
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


def changes(text):
    """The parameters that a method changes before it sends them, each with the text in front of it."""
    return {m[1]: text[:m.start()] for m in _PARAM.finditer(text) if ':' in m[0] and not query6.trimmed_only(m[0])}


def embedded(text):
    """Those that stand where a statement can begin inside another one, such as FROM (SELECT ..)."""
    return [name for name, before in changes(text).items() if _INSIDE.search(before)]


def goes_on(u, text):
    """Does this use change a statement that a parameter begins, or add something to it? The call shows what comes out."""
    return u['kind'] not in ('procedure', 'table') and (any(_BLANK.fullmatch(before) for before in changes(text).values()) or bool(_LEADS.match(text)) and (
        u.get('origin', u)['kind'] == 'component' or bool(_NAMES.search(text))))


@functools.lru_cache(4096)
def named(text):
    """Does a parameter stand where the statement expects the name of a table or routine?"""
    text = _GIVEN.sub(HOLE, _PARAM.sub(lambda m: 'CC_GIVEN_'+m[1]+'_', text))
    if 'CC_GIVEN_' not in text or not is_sql(text):
        return False
    refs, routines, functions, _ = analyse(text)
    return any('CC_GIVEN_' in n for n in [r['name'].upper() for r in refs]+routines+functions)


def received(u):
    """The parameter of a known routine that gets this text."""
    return u['target'].params[u['position']-1] if u['target'] and u['position'] <= len(u['target'].params) else ''


def alters(u):
    """Does the routine behind this call send only what it has made of the text, or nothing? The result is listed instead."""
    return u['kind'] in ('call', 'parts') and bool(u['target']) and received(u) in u['target'].changed


def direct_command(via, position, text):
    # A method name alone cannot prove database use. Restrict this fallback
    # to explicit SQL commands in the first argument of a likely execution.
    return (position == 1 and receiver(via).rpartition('.')[2] in
            {'query','execsql','execute','runsql','getresults','getvar','getcol','execquery'}
            and bool(_COMMAND.match(text) or re.match(r'\s*(?:SHOW|DESCRIBE)\s+', text, re.I)))


def display_use(via):
    name = receiver(via)
    base, _, leaf = name.rpartition('.')
    if leaf == 'writestring' and base:
        return 'export'
    if leaf in ('text', 'seltext') and re.search(r'(?:^|\.)(?:\w*memo\d*|editor\d*|richedit\d*)$', base):
        return 'editor'
    if leaf in ('exec', 'ismatch', 'match') and base.rpartition('.')[2] in ('rx','regex','regexp','tregex'):
        return 'regex'
    return ''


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
        via = receiver(u['via'])
        if (via, u['count']) in ignored:
            return 'shows'
        position = reviewed.get((via, u['count']), names.get(via))
        if position is not None:
            return 'sends' if position == u['position'] else 'shows'
        param = received(u)
        if param:
            if parts and param in u['target'].carries:
                return 'shows'          # every call sends a statement of its own
            found = u['target'].role.get(param) or ('maybe' if parts else None)
            return 'shows' if found != 'sends' and quiet(u['via']) else found
        return 'shows' if quiet(u['via']) else 'maybe'

    def whole(u):
        """Is the statement itself sent here? A value inside it that nobody knows does not make its tables unknown."""
        if u['kind'] != 'call':
            first = u.get('origin', u)
            return first is u and u['kind'] == 'component' or u.get('whole', False) and (
                not u['turned'] or first['kind'] == 'component' or (whole(first) if first['kind'] == 'call' else role(u) == 'sends'))
        if received(u) and received(u) in u['target'].carries:
            return True
        return role(u) == 'sends' and not (u['target'] and u['target'].role)

    # The uses that send a parameter. A nested routine itself shows what it does.
    given = [(m, u, params) for m in methods for u in m.uses if not u.get('nested') and (params := {p for text, _ in u['texts'] for p in _PARAM.findall(text)})]
    order = [None, 'shows', 'maybe', 'sends']
    changed = True
    while changed:
        changed = False
        for m, u, params in given:
            found = role(u)
            for p in params:
                if order.index(found) > order.index(m.role.get(p)):
                    m.role[p] = found
                    changed = True
            if not whole(u):
                continue
            first = {p[1] for text, _ in u['texts'] if (p := _PARAM.match(text.lstrip()))}
            alone = {p[1] for text, _ in u['texts'] if (p := _PARAM.fullmatch(text.strip())) and ':' not in p[0]}
            if received(u) and received(u) not in u['target'].bare:
                alone = set()       # the next helper adds something
            if first-m.carries or alone-m.bare:
                m.carries |= first
                m.bare |= alone
                changed = True
    marks = lambda values: {(p[1], not changes(p[0])) for value in values for text, _ in value for p in _PARAM.finditer(text)}
    uses, stopped = defaultdict(list), defaultdict(set)
    for m, u, _ in given:
        if role(u) != 'shows':
            uses[m].append((u, marks([u['texts']])))
    for m in methods:
        back = marks([m.built, *m.outs.values(), *m.leaves.values(), *m.passes.values(), *(value for _, value in m.fills.values())])
        m.back = {p for p, whole in back if whole}
        if back:
            uses[m].append((None, {(p, False) for p, _ in back if p not in m.back}))
    for turn in itertools.count():
        changed = False
        for m, found in uses.items():
            sends_ = {x for u, more in found if not u or not alters(u) for x in more}
            before = m.raw, m.changed
            m.raw = {p for p, whole in sends_ if whole}
            now = {p for p, _ in sends_}-m.raw
            if turn > ROUNDS:       # methods that call each other could take turns for ever. Who stops once does not start again
                stopped[m] |= m.changed-now
                now -= stopped[m]
            m.changed = now
            changed = changed or before != (m.raw, now)
        if not changed:
            break

    def check(u):
        found = role(u)
        return found == 'sends' if declared else found != 'shows'
    return check, lambda u: role(u) == 'sends', whole, declared


_LOGIN = re.compile(r'password|pwd|connectionstring|user_?name|user id', re.I)


def receiver(call):
    """Self.Q . Open and Q.Open are the same call."""
    return re.sub(r'\s', '', call).casefold().removeprefix('self.')


def unopened(reader, lines, out, consumed, record, direct, blank):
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
                    if role == 'sql' and is_sql(t.value):
                        record(holder, t.first, t.property, t.value, t.places, [], ['表單元件 '+part.type+' 的 SQL', note])
                        continue
                    found = '' if role == 'sql' else object_name(forms.routine(part, t) if role == 'procedure' else t.value)
                    if found:
                        direct(holder, t.first, role, found, t.places)
                    else:
                        blank(holder, t.first, t.property, t.value, [], NO_NAME.get(role, NO_QUERY))
                if len(out['edges']) > before:
                    out['symbols'].append(dict(path=form.path, start=first, end=last, name=holder.name, kind='component', language='Delphi'))
                    out['forms'].add(form.path)


def object_name(text):
    """A table or routine name on its own, as [LOT], "LOT", SCHEMA.LOT or ROUTINE;1. Anything unknown gives none."""
    name = re.sub(r'["\[\]]|;\s*\d+\s*$', '', text.strip()).upper()
    return name if MARK not in name and re.fullmatch(r'[^\W\d][\w$#]*(?:\.[^\W\d][\w$#]*){0,3}', name) else ''


def recover(lines, symbols, engine, flows, cfg, resolve, linked):
    """Statements, table links, routine links and raised messages that the text shows."""
    reader = Reader(lines, symbols, engine, cfg).read()
    check, sends, whole, declared = accepted(reader.methods, cfg)
    proven, near = [], defaultdict(set)     # flows by the line of their call and of every literal they carry
    for n, f in enumerate(flows):
        who = {f['src']} | {s['symbol'] for s in f['steps']} | {s['symbol'] for s in f['route']}
        at = {(s['path'], s['line']) for s in f['steps'] if s['kind'] == 'literal'}
        way = {(f['path'], f['line'])} | {(s['path'], s['line']) for s in [*f['steps'], *f['route']] if s['kind'] != 'literal'}
        proven.append((f, who, at, way))
        for place in at | {(f['path'], f['line'])}:
            near[place].add(n)
    out = dict(edges=[], queries=[], errors=[], gaps=[], recovered=set(), symbols=[], forms=set(), again=defaultdict(list))
    consumed, listed, blanks = set(), {}, {}        # literals that are explained, statements by place and text, unknown ones
    told = defaultdict(list)            # text -> the statements that show it: method, literals, and the places that run it once more
    crowd = Counter()                   # statements at one place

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

    def record(m, line, via, text, literals, guards, notes, shape=None, runs=(), stored=False):
        """List a statement at the place that runs it, and link the tables that the method had no link to."""
        gone = [*_GONE.finditer(text)]
        if gone and (len(_NAMES.findall(text)) > 1 or len({r['name'] for r in analyse(visible(text))[0]}) > 1):
            # A statement needs its only table. With several, the line that is gone may have named one of them.
            text, notes = HOLE+text[gone[-1].end():], notes+['不確定改了哪一行 SQL，前面的資料表無法確認']
            if not readable(text):
                consumed.update(literals)
                return blank(m, line, via, text, guards, notes[-1])
        text = visible(text)
        spaced = query6.spaced(text)
        alike = _VALUE.sub('?', spaced)
        close_by = sorted(set().union(*(near.get(place, ()) for place in {(m.path, line), *literals})))
        for n in close_by:
            f, who, at, way = proven[n]
            here = (f['path'], f['line']) == (m.path, line)
            same = here and receiver(f['call']) == receiver(via)
            # Another receiver on the same line runs a statement of its own.
            known = f['state'] == 'LINKED' and m.name in who and (same or literals & at and (stored or not here and (m.path, line) in way))
            if known and _VALUE.sub('?', query6.spaced(f['sql'])) == alike or f['state'] == 'EXCLUDED' and same:
                told[spaced].append((m, literals, out['again'][n]))
                once_more(out['again'][n], runs)
                return consumed.update(literals)
        held = sorted(x for x in literals if x[0].lower().endswith('.dfm'))
        # A statement is known by its place, its receiver and its text. The link to a table is made once for each method.
        where = m.path, m.name, line, receiver(via)
        place = *where, spaced, *held[:1]
        if place not in listed and crowd[where] >= MAX_LISTED:
            consumed.update(literals)
            return blank(m, line, via, HOLE, guards, query6.TOO_MANY)
        refs, routines, functions, issues = analyse(text)
        # What the helper shows without this call belongs to the helper itself.
        shape = shape if shape and is_sql(shape) else ''
        base = analyse(shape) if shape else ([], [], [], [])
        seen = {(r['kind'], r['name']) for r in base[0]} | set(base[1]+base[2])
        targets = []
        for name in dict.fromkeys(routines+functions):
            found = resolve(name)
            if name not in seen and (found or name in routines):
                targets.append((found or name, name, bool(found)))
        own_refs = [r for r in refs if (r['kind'], r['name']) not in seen]
        # A query or a change without any table was not understood. A block may have none.
        lost = not refs and not targets and not routines and not shape and 'DUAL' not in text.upper() and (
            issues or HOLE in text or not re.match(r'[\s(]*(?:BEGIN|DECLARE|CALL|EXEC)', plain(text), re.I))
        if place in listed or not (own_refs or targets or lost):
            once_more(listed.get(place, []), runs)
            return consumed.update(literals if refs else ())
        runs = listed[place] = list(runs)
        crowd[where] += 1
        consumed.update(literals)
        own = [n for p, n in literals if p == m.path and m.start <= n <= m.end]
        first = min(own+[line])
        last = max(own+[line])
        if lost:        # the tracer may have reported the same place, see build_cards
            out['gaps'].append(dict(src=m.name, path=m.path, start=line, end=last,
                                    reason=m.name+' · '+via+' · 看得出是 SQL，資料表由執行期決定或無法解析。'))
        link = dict(src=m.name, path=m.path, start=line, end=last, evidence_start=first)
        held = [x for x in held if x[0] != m.path]
        if held:
            notes = notes+['SQL 寫在表單檔 '+held[0][0]+' 第 '+str(held[0][1])+' 行']
            out['forms'].update(p for p, _ in held)
        reasons = [NOTE]+notes+list(dict.fromkeys(issues))
        if HOLE in text:
            reasons.append('含執行期參數或未解析的字串片段')
        out['queries'].append(dict(file=m.path, line=line, lines=own, form=[list(x) for x in held], method=m.name, target=via, sql=text.replace(HOLE, '⟨?⟩')[:MAX_TEXT],
                                   refs=refs, status='candidate' if refs or targets else 'unresolved', reasons=reasons, conditions=guards, runs=runs))
        told[spaced].append((m, literals, runs))
        for r in own_refs:
            if (m.path, m.name, r['kind'], r['name']) in linked:
                continue
            linked.add((m.path, m.name, r['kind'], r['name']))
            out['edges'].append(dict(link, kind=r['kind'], dst=r['name'], resolution='candidate', text=True,
                                     **proof(m, first, last, literals, r['name'])))
        for name, literal, known in targets:
            if (m.path, m.name, 'DB_CALL', name) not in linked:
                linked.add((m.path, m.name, 'DB_CALL', name))
                out['edges'].append(dict(link, kind='DB_CALL', dst=name, literal=literal, resolution='candidate' if known else 'unresolved',
                                         **proof(m, first, last, literals, literal)))
        for n in close_by:
            f, _, at, _ = proven[n]
            if not lost and f['state'] in ('PENDING', 'UNRESOLVED') and f['path'] == m.path and (at & literals or (f['path'], f['line']) in literals | {(m.path, line)}):
                out['recovered'].add(n)

    def blank(m, line, via, text, guards, note, literals=frozenset(), runs=(), more=''):
        """A path that nobody can read is listed as well. Nothing in it is guessed. RUNS and MORE: the places where other methods run it."""
        known, where = query6.spaced(visible(text)), (m.path, m.name, line, receiver(via))
        text = ' '.join(query6.single(visible(text)).replace(HOLE, '⟨?⟩').split())[:MAX_TEXT]
        if (where, text) not in blanks and crowd[where] >= MAX_LISTED:
            text, note = '⟨?⟩', note if text == '⟨?⟩' else query6.TOO_MANY
        seen = [f for f, *_ in (proven[n] for n in sorted(near.get((m.path, line), ()))) if (f['path'], f['line'], receiver(f['call'])) == (m.path, line, receiver(via))]
        row = blanks.get((where, text))
        if seen and all(f['state'] in ('LINKED', 'EXCLUDED') for f in seen) and (note != NO_QUERY or seen[0]['state'] == 'EXCLUDED'):
            return      # the original tracer has read everything that this call runs. It only leaves out what is no query
        if note == NO_QUERY and any(f['sql'] and ' '.join(f['sql'].split()) == text for f in seen):
            return      # it lists the same text
        if row is None:
            crowd[where] += 1
            row = blanks[where, text] = dict(
                file=m.path, line=line, lines=[], form=[], method=m.name, target=via, sql=text, refs=[], status='unresolved', reasons=[], conditions=guards, runs=[])
            out['queries'].append(row)
        once_more(row['runs'], runs)
        if HOLE not in known:
            told[known].append((m, literals, row['runs']))
        if note not in row['reasons']:      # two paths of one call can each be unknown for a reason of its own
            out['gaps'].append(dict(src=m.name, path=m.path, start=line, end=line, reason=m.name+' · '+via+' · '+note+'。'))
        row['reasons'] += [x for x in (note, more) if x and x not in row['reasons']]

    def unfed(m, text, base):
        """The text comes in through a parameter, and nothing in this project passes one."""
        names = dict.fromkeys(_PARAM.findall(text) or [base]*(BEFORE in text))
        return [p for p in names if p in m.params and p not in reader.fed[m]]

    evidence = set()
    late, elsewhere = [], set()         # what nested routines get, and literals that only go to a message or a log
    for m in reader.methods:
        # Text that is stored first and run later in the same method is listed where it runs.
        both = defaultdict(list)            # what a helper adds to a statement is listed together with it
        for u in m.uses:
            if u.get('whole'):
                both[u['line'], u['via']] += (text.lstrip() for text, _ in u['texts']+u['other'])
        ran = {text for u in m.uses if u['kind'] in ('component', 'supply') and not u.get('note') or u['kind'] == 'call' and sends(u) for text, _ in u['texts'] if check(u)}
        for u in m.uses:
            origin = u.get('origin', u)
            purpose = display_use(origin['via']) if origin['kind'] in ('call', 'property', 'parts') else ''
            # Explicitly configured receivers and proven helpers take priority.
            if purpose and not sends(u) and (check(u) or not declared):
                for text, places in u['texts'] + u['other']:
                    shown = visible(text).replace(HOLE, '⟨?⟩')[:MAX_TEXT]
                    key = (m.path, m.name, u['line'], u['via'], shown)
                    if key in evidence or not (readable(text) or _COMMAND.match(text) or _VERB.match(text)):
                        continue
                    evidence.add(key)
                    elsewhere.update(places)
                    out['queries'].append(dict(file=m.path, method=m.name, line=u['line'],
                        target=u['via'], sql=shown, refs=[], status='text', reasons=[],
                        conditions=u['guards'], text_role=purpose))
                continue
            changed = alters(u)
            if changed and received(u) not in u['target'].back:         # the original tracer has only seen the text that goes in
                out['recovered'].update(n for n in near.get((m.path, u['line']), ()) if proven[n][0]['state'] in ('PENDING', 'UNRESOLVED') and
                                        receiver(proven[n][0]['call']) == receiver(u['via']))
            if not check(u):
                elsewhere.update(*(literals for _, literals in u['texts']))
                continue
            if u.get('nested'):
                late.append((m, u))
                continue
            passed = changed or u['kind'] == 'call' and u['target'] and not sends(u) and u['target'].forwards(u['position'])
            stores = u['kind'] == 'property' or u['kind'] == 'call' and u['target'] and not sends(u)
            sure = whole(u)
            read = any(readable(text) for text, _ in u['texts'])
            kept = query6.complete([text for text, _ in u['texts']])
            others = [(text, places) for text, places in u.get('other', ()) if sure or (read or u['kind'] in NO_NAME) and unread(text)
                      or u['kind']=='call' and direct_command(u['via'],u['position'],text)]
            adds = both[u['line'], u['via']] if sure and received(u) and received(u) not in u['target'].bare else ()
            several = [query6.BRANCH]*(len(kept)+len(others) > 1)
            at = m.home(u['line'])
            for text, literals in u['texts']:
                if text not in kept:
                    continue
                if u['kind'] in NO_NAME:
                    name = object_name(text)
                    if name:
                        direct(at, u['line'], u['kind'], name, literals)
                    elif u['kind'] == 'table' or not _PARAM.search(text) or unfed(m, text, ''):     # else the callers show the name
                        consumed.update(literals)
                        blank(at, u['line'], u['via'], text, u['guards'], NO_NAME[u['kind']])
                elif readable(text):
                    if passed or stores and text in ran or any(x.startswith(text.lstrip()) for x in adds):
                        consumed.update(literals)
                        continue
                    note = ['元件尚未登錄，請確認用途'] if u.get('origin', u)['kind'] in ('call', 'property', 'parts') and not declared else []
                    if u['kind'] == 'parts':
                        note.append('SQL 由多次呼叫組成')
                    if u.get('note'):
                        note.append(u['note'])
                    if u['kind'] == 'supply':
                        note.append(u['helper']+(' 改寫文字後執行' if u['turned'] else ' 接上其餘文字後執行') if u['whole'] else 'SQL 寫在 '+u['helper']+'，名稱由這裡傳入')
                    record(at, u['line'], u['via'], text, literals, u['guards'], note+several, u.get('shape'), u.get('runs', {}).get(text, ()), stores or bool(u.get('note')))
                elif sure and _PARAM.match(text.lstrip()):
                    if unfed(m, text, ''):
                        blank(at, u['line'], u['via'], text, u['guards'], '由參數 '+'、'.join(unfed(m, text, ''))+' 傳入的 SQL，專案內沒看到傳入的內容')
                elif sure and command(text, True):
                    blank(at, u['line'], u['via'], text, u['guards'], NO_QUERY, literals, u.get('runs', {}).get(text, ()), u.get('note', ''))
            for text, literals in others if not passed and not adds else ():
                consumed.update(x for x in literals if x[0].lower().endswith('.dfm'))
                if BEFORE in text and _HEAD.match(u.get('base', ''))[1] in m.params and not unfed(m, text, u['base']):
                    continue        # the callers show what the component holds
                blank(at, u['line'], u['via'], text, u['guards'],
                      query6.TOO_MANY if MORE in text else NO_NAME.get(u['kind']) or NO_QUERY if not unread(text) or u['kind'] in NO_NAME else
                      '這條路徑沿用元件原有的 SQL，沒看到設定它的程式' if BEFORE in text else
                      query6.OTHER_PATH if read else 'SQL 由執行期決定，資料表未知', literals, u.get('runs', {}).get(text, ()), u.get('note', ''))
        if not m.whole and any(readable(text) for u in m.uses for text, _ in u['texts']):
            out['gaps'].append(dict(src=m.name, path=m.path, start=m.start, end=m.start, reason=m.name+' · '+query6.TOO_MANY+'。'))
        if m.short:
            out['gaps'].append(dict(src=m.name, path=m.path, start=m.short, end=m.short, reason=m.name+' · '+query6.TOO_DEEP.format(m.short)+'。'))
        for e in m.errors:
            out['errors'].append(dict(e, src=m.home(e['line']).name, path=m.path))
    for m, u in late:       # what a nested routine gets is a part of a text that nobody can read
        for text, literals in u['texts']:
            if literals and not literals <= consumed | elsewhere and readable(text):
                record(m.home(u['line']), u['line'], u['via'], text, literals, u['guards'], ['元件尚未登錄，請確認用途', 'SQL 交給巢狀程序，沒看到執行它的程式'], stored=True)
    for m, name, (text, literals), places in reader.again:
        found = [x for x in told[query6.spaced(visible(text))] if x[1] & literals or not literals]
        for _, _, runs in [x for x in found if x[0] is m] or found:
            once_more(runs, places)
    unopened(reader, lines, out, consumed, record, direct, blank)
    for path, name in reader.crowded:
        out['gaps'].append(dict(src='', path=path, start=name.line, end=name.line, reason='常數 '+name.text+' · '+query6.TOO_MANY+'。'))
    for m, name, line, gone in reader.idle:
        if gone is not None and gone <= consumed:
            continue        # what replaced it was made from it, or another path runs it
        if name == 'result' and not declared and not gone:
            for text, literals in m.left[name]:
                if readable(text):
                    record(m.home(line), line, 'Result.SQL', text, literals, [], ['SQL 放在回傳的物件裡，沒看到執行它的程式'], stored=True)
        out['gaps'].append(dict(src=m.name, path=m.path, start=line, end=line,
                                reason=m.name+' · '+name+' 設定了 SQL，但同一類別沒看到執行，未建立關聯。'))
    if not declared:
        # A routine that only builds SQL. Its caller may live in another repository.
        shown = {x for _, _, at, _ in proven for x in at}
        for m in reader.methods:
            for text, literals in m.result:
                own = sorted(n for p, n in literals if p == m.path and m.start <= n <= m.end)
                if own and readable(text) and not literals & (consumed | shown):
                    record(m, own[0], 'Result', text, literals, [], ['SQL 字串未追蹤到資料庫呼叫'], stored=True)
    return out

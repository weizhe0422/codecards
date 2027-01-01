"""Oracle statement extraction for stored routines. Values are never executed."""
import collections
import hashlib
import itertools
import operator
import os.path
import re
import threading
import oracle_sql

MAX_TEXT = 131072
MAX_VALUES = 256            # exclusive branches, such as a CASE that picks a table
MAX_PAIRS = 32              # combinations of independent choices, such as optional filters
MAX_SIZE = 8*MAX_TEXT       # characters of all alternatives together. Routines that call each other in a circle can double them in every round
HOLE = oracle_sql.UNKNOWN
MAX_ROUNDS = 256            # loops of one routine that are read again
MAX_TURNS = 4               # rounds of one loop. The second one shows what the first has replaced, more only follow a text from name to name
MAX_BUILDS = 32             # combinations of build settings, each one read as a path of its own
TOO_DEEP = '巢狀、迴圈、跳躍或互相呼叫超出讀取範圍，第 {} 行起未完整讀取，SQL 可能不完整'
MAX_WAYS = 6                # different ways to the same text
MAX_CHOICES = 24            # branches that a text remembers. Forgetting one only allows more combinations
MAX_WORK = 3000000          # what the reading of one method may take: pairs of alternatives and of branches, and 500 characters of a text count as one
MORE = '__CC_MORE__'        # stands for paths that no longer fit
LOST = '__CC_LOST__'        # takes the whole text with it
_CHOICES = itertools.count()
_TRUNCATE = re.compile(r'\s*TRUNCATE\s+TABLE\s+((?:"?[\w$#]+"?\.)?"?[\w$#]+"?)(?=\s|;|\Z)', re.I)
_BLOCK = {'BEGIN', 'DECLARE', 'CALL'}
_SAME_TEXT = {'UPPER', 'LOWER', 'TRIM', 'LTRIM', 'RTRIM', 'TO_CLOB', 'TO_CHAR'}
# Functions that only read what they get. Any other one can fill a variable that is still empty.
_READS = _SAME_TEXT | set('''NVL NVL2 COALESCE DECODE GREATEST LEAST LENGTH LENGTHB INSTR SUBSTR REPLACE REGEXP_LIKE REGEXP_REPLACE
 REGEXP_INSTR REGEXP_SUBSTR REGEXP_COUNT LPAD RPAD TRANSLATE INITCAP ASCII TO_NUMBER TO_DATE TO_TIMESTAMP IF ELSIF WHILE CASE AND OR NOT IN'''.split())
# Functions and words that raise no error.
_SURE = _SAME_TEXT | set('''CHR NCHR NVL NVL2 COALESCE DECODE LENGTH LENGTHB INSTR SUBSTR REPLACE LPAD RPAD TRANSLATE INITCAP ASCII GREATEST LEAST
 SYSDATE SYSTIMESTAMP USER SQL SQLERRM SQLCODE NULL TRUE FALSE IF ELSIF WHILE CASE FOR REVERSE WHEN THEN ELSE END AND OR NOT IN IS LIKE BETWEEN'''.split())
_STATEMENT = oracle_sql.DML | {'EXECUTE', 'OPEN', 'FETCH', 'CLOSE', 'COMMIT', 'ROLLBACK', 'SAVEPOINT', 'LOCK', 'SET'}
_NO_CALL = {'NULL', 'EXIT', 'CONTINUE', 'RETURN', 'GOTO', 'PRAGMA', 'TYPE', 'SUBTYPE', 'CURSOR', 'DBMS_LOB'}
_TEXT_TYPE = {'VARCHAR2', 'VARCHAR', 'NVARCHAR2', 'CHAR', 'NCHAR', 'CLOB', 'NCLOB', 'LONG', 'STRING'}
_COMMENT = re.compile(r"('(?:[^']|'')*')|--[^\n]*|/\*.*?(?:\*/|\Z)", re.S)
_BRINGS = re.compile(r'[\x02\x03]|__CC_|\b(?:FROM|JOIN|INTO|UPDATE|USING|TABLE)\b', re.I)
_DONE = re.compile('\x02[^\x02:]+:\\w+\x02')        # what a function of this routine makes of a parameter
_OPEN = re.compile('([\x02\x03][^\x02\x03]+[\x02\x03]|__CC_[A-Z]+__)')      # parts of a text that nobody knows yet
_SPACE = re.compile(r"('(?:[^']|'')*')|\s+")
_NAMELESS = re.compile(r"(?<!FOR )\b(?:FROM|JOIN|UPDATE|INTO|TABLE) ?(?:\Z|;|(?:WHERE|SET|ORDER|GROUP|ON|VALUES|UNION|HAVING)\b)", re.I)
_HOLES = re.compile('(?:'+HOLE+'){2,}')
_TAKES = re.compile('\x02\\w+(?::\\w+)?\x02')      # a parameter, with the functions that wait for its text
_STEPS = {}         # what these are: their sign -> the sign of those before, the function, its other arguments
BRANCH = '依分支而不同，需核對實際路徑'
OTHER_PATH = '另有路徑的 SQL 由執行期決定，資料表可能不完整'
TOO_MANY = '路徑組合過多，未全部列出'


def quoted(t):
    if t.startswith(("q'", "Q'")):
        return t[3:-2]
    if t.startswith(("n'", "N'")):
        t = t[1:]
    if t.startswith("'") and t.endswith("'"):
        return t[1:-1].replace("''", "'")
    return None


class Work(threading.local):
    """What this thread has compared so far. Whoever reads a method can see when it takes too much."""
    done, limit = 0, float('inf')


class TooMuch(Exception):
    """A single statement of a method goes far beyond the limit."""


WORK = Work()


def work(n):
    WORK.done += n
    if WORK.done > WORK.limit:
        raise TooMuch


class Path(str):
    """A text, and the branches on which a variable holds it: ({choice: arms}, ..). One of these ways leads to it."""
    __slots__ = ('ways',)


def marked(text, ways):
    result = Path(text)
    result.ways = ways
    return result


def both(a, b):
    """The branches of a path that takes two ways at once, or None when there is no such path."""
    if a is b:
        return a
    found = dict(a)
    for choice, some in b.items():
        have = found.get(choice)
        if have is None:
            found[choice] = some
        elif have is not some:
            found[choice] = have & some
            if not found[choice]:
                return None
    for choice in list(itertools.islice(found, max(0, len(found)-MAX_CHOICES))):        # the oldest ones
        del found[choice]
    return found


def fewer(ways):
    """Ways that differ in one choice are one. Beyond the limit the last ones share what they have in common."""
    found = []
    for way in ways:
        for i, other in enumerate(found):
            if way is other:
                break
            differ = [c for c, arms in other.items() if way[c] is not arms and way[c] != arms] if other.keys() <= way.keys() else None
            if differ is not None and (not differ or all(way[c] <= other[c] for c in differ)):
                break           # the other one covers it
            if differ is not None and len(differ) == 1 and len(way) == len(other):
                found[i] = {**other, differ[0]: other[differ[0]] | way[differ[0]]}
                break
        else:
            found.append(way)
    if len(ways) > MAX_WAYS:
        work(len(ways)*len(found)//4)
    if len(found) > MAX_WAYS:
        rest = found[MAX_WAYS-1:]
        found[MAX_WAYS-1:] = [{c: frozenset().union(*(way[c] for way in rest)) for c in rest[0] if all(c in way for way in rest)}]
    return tuple(found) if all(found) else ()


def along(text, *parts):
    """A text made from PARTS. It exists on the branches that all of them share."""
    ways = None
    for part in parts:
        if isinstance(part, Path) and part.ways is not ways:
            if ways is None:
                ways = part.ways
            else:
                work(len(ways)*len(part.ways))
                shared = tuple(way for a in ways for b in part.ways if (way := both(a, b)) is not None) or ways
                ways = shared if len(shared) <= MAX_WAYS else fewer(shared)
    return marked(text, ways) if ways else text


def either(a, b):
    """The same text on two paths."""
    ways = fewer(a.ways+b.ways) if isinstance(a, Path) and isinstance(b, Path) else ()
    return marked(a, ways) if ways else str(a)


def agree(a, b):
    """Can one path hold both texts? IF X THEN S := 'A'; T := 'B'; END IF never pairs A with another T."""
    return not isinstance(a, Path) or not isinstance(b, Path) or a.ways is b.ways or any(
        not any(some is not q[choice] and some.isdisjoint(q[choice]) for choice, some in p.items() if choice in q) for p in a.ways for q in b.ways)


def covers(old, new):
    """Was a text already known on every branch on which it can be now?"""
    return not isinstance(old, Path) or isinstance(new, Path) and all(
        any(all(c in way and way[c] <= arms for c, arms in other.items()) for other in old.ways) for way in new.ways)


def wording(value):
    """The text of an alternative. The Delphi reader keeps source lines beside it."""
    return value if isinstance(value, str) else value[0]


def unique(values):
    """Alternatives held by one variable. Unknown is itself an alternative."""
    found = {}
    for v in values:
        short = single(v)
        v = v if short is v else along(short, v)
        found[v] = either(found[v], v) if v in found else v
    return fit(list(found.values()))


def glued(a, b):
    """Joining the two would create one longer identifier."""
    return bool(a and b) and (a[-1].isalnum() or a[-1] in '_$#.') and (b[0].isalnum() or b[0] in '_$#')


def weight(texts):
    """The characters of all alternatives. Long ones take longer than everything else."""
    size = sum(map(len, texts))
    if size > 1000:
        work(size//500)
    return size


def fit(texts):
    """Too many paths: leave out some that a longer one repeats completely, and say so. No table gets lost by that."""
    if weight(texts) > MAX_SIZE and len(texts) > 1:
        size = itertools.accumulate(map(len, texts))
        texts = [t for t, end in zip(texts, size) if end <= MAX_SIZE and t != MORE]+[MORE]
    if len(texts) <= MAX_PAIRS:
        return texts
    out = [t for t in texts if t != MORE]
    order, inside = sorted(out), []
    for i, t in enumerate(order):       # texts that start with T follow it directly
        for longer in itertools.islice(order, i+1, None):
            if not longer.startswith(t):
                break
            if not glued(t, longer[len(t):]):
                inside.append(t)
                break
    extra = set(sorted(inside, key=len)[1:][:len(out)-MAX_PAIRS])      # the shortest one stays
    out = [t for t in out if t not in extra]
    whole = len(out) == len(texts) and len(out) <= MAX_VALUES
    return out if whole else out[:MAX_VALUES]+[MORE]


def single(text):
    """One mark for neighbouring unknown parts, and one for every path that did not fit."""
    if '__CC_' in text:
        text = MORE if MORE in text else LOST if LOST in text else _HOLES.sub(HOLE, text) if HOLE+HOLE in text else text
    return text if len(text) <= MAX_TEXT else HOLE


def turns(lists, choice, before=()):
    """Alternatives after a choice, one of each branch in turn.

    Branches that extend the same alternatives multiply them. Beyond the limit every branch and
    everything that was there before still appears, but not every combination of the two.
    """
    size, same = len(before), {}
    for arm, x in enumerate(lists):         # branches that leave the value alone share it
        same.setdefault(id(x), (x, []))[1].append(arm)
    lists, arms = zip(*same.values())
    work(sum(map(len, lists)))
    many = size > 1 and size*len(lists) > MAX_PAIRS and all(
        len(x) == size and all(wording(v).startswith(wording(b)) for v, b in zip(x, before)) for x in lists)
    marked = [[taken(v, branch(choice, *some)) for v in x] for x, some in zip(lists, arms)]
    if many:
        picked = [marked[i % len(lists)][i % size] for i in range(max(size, len(lists)))]
        return picked+[MORE if isinstance(picked[0], str) else (MORE, frozenset())]
    return [v for group in itertools.zip_longest(*marked) for v in group if v is not None]


def choose():
    return next(_CHOICES)


def branch(choice, *arms):
    return marked('', ({choice: frozenset(arms)},))


def taken(value, mark):
    """This alternative comes from one branch of a choice."""
    return along(value, value, mark) if isinstance(value, str) else (along(value[0], value[0], mark), *value[1:])


def numbered(text, number):
    """The same text with other names for its choices. Those without a number do not count."""
    ways = fewer([{number[choice]: arms for choice, arms in way.items() if choice in number} for way in text.ways]) if isinstance(text, Path) else ()
    return marked(text, ways) if ways else str(text)


def again(text, turn):
    """A text that a routine has left. Each call makes the choices of the routine once more, for everything that it changes: TURN numbers them."""
    return marked(text, tuple({turn[choice]: arms for choice, arms in way.items()} for way in text.ways)) if isinstance(text, Path) else text


def apart(values):
    """What one evaluation can give. A text that uses the result twice gets the same one twice."""
    choice = choose()
    return [taken(v, branch(choice, i)) for i, v in enumerate(values)] if len(values) > 1 else list(values)


def unchanged(a, b):
    """Has nothing been set between these two states?"""
    return a.keys() == b.keys() and all(map(operator.is_, a.values(), b.values()))


def merge(envs, before):
    """State after a choice that started from BEFORE. A variable that nobody set can hold anything."""
    if len(envs) == 1:
        return dict(envs[0])
    result, choice, unset = {}, choose(), [HOLE]
    for name in dict.fromkeys(name for env in envs for name in env):
        lists = [env.get(name, unset) for env in envs]
        result[name] = lists[0] if all(x is lists[0] for x in lists) else unique(turns(lists, choice, before.get(name, ())))
    return result


def renewed(old, new):
    """Does a loop replace a text instead of adding to it? Its next round starts with another one."""
    old = [o for o in old if o]
    return bool(old) and any(n and not any(o in n for o in old) for n in new)


class Round:
    """What one round of a loop reads and sets. It tells whether the next one can bring other texts."""
    def __init__(self, first=None, texts=list, unset=lambda name: [HOLE]):
        self.first, self.texts, self.unset = first, texts, unset    # the state in which it begins, None outside loops, and how to read it
        self.early, self.needed = set(), set()      # components whose SQL was used as the loop found it, and all names that are used
        self.same, self.grown = set(), set()        # names that held what the loop has begun with when they were read, or when something was added
        self.renewed = {}                           # what got a text of its own -> can it hold something?
        self.parts = collections.defaultdict(set)   # a text that grows, such as a list of columns -> names that were added to it
        self.failed = []                            # states in which an error can leave the loop

    def shows(self, after, again):
        """What an error can show in the next round: names with another text, and those that this round has only added to."""
        other, longer = set(), set()
        for name, value in after.items():
            first = self.first.get(name)
            if value is not first and value is not True and not name.startswith(('free:', 'asks:', 'sum:')) and any(self.left(state, name) for state in self.failed):
                old, new = self.news(name, after, again)
                if new:
                    (other if not any(old) or renewed(old, new) else longer).add(name)
        return other, longer

    def left(self, state, name):
        """Does a state still hold what the round has begun with?"""
        now, first = state.get(name), self.first.get(name)
        return now is first or bool(now and first) and len(now) > 1 and self.kept(now, first)

    def longer(self, after, names):
        """The same errors one round later, for texts that only get longer. The loop is not read again for them."""
        return [{**state, **{name: after[name] for name in names if self.left(state, name)}} for state in self.failed if any(self.left(state, name) for name in names)]

    def reads(self, name, env, into=''):
        """A name is read here, for the text INTO that it is added to, or for anything else."""
        if self.first is None:
            return
        known = self.grown if name == into else self.same
        if name not in known and self.kept(env.get(name), self.first.get(name)):
            known.add(name)
        if name != into:
            (self.parts[into] if into and into not in self.renewed else self.needed).add(name)

    def replaces(self, name, texts):
        """A name gets a text that is not made from its last one."""
        self.renewed[name] = self.renewed.get(name, False) or any(texts)

    def kept(self, now, first):
        """Is this what the round has begun with, at least on one path? An unknown text that was set here only looks like it."""
        return now is first or bool(now and first) and self.texts(now) != [HOLE] and any(v in first for v in now)

    def news(self, name, after, again):
        """Texts that a name holds at the end, but not at the beginning, or not on the same branches."""
        if after.get(name) is self.first.get(name):
            return {}, []
        old = {text: text for text in (self.texts(self.first[name]) if name in self.first else self.unset(name))}
        return old, [text for text in self.texts(after.get(name, ())) if not (text in old and (again or covers(old[text], text)))]

    def changes(self, after, again):
        """Has a text been used that is another one at the end? When the loop is read AGAIN, one that gets longer or shorter does not count."""
        if not again and any(self.renewed.get(name) and self.news(name, after, again)[1] for name in self.grown):
            return True
        found, todo = set(), list(self.needed)
        while todo:
            name = todo.pop()
            if name not in found:
                found.add(name)
                todo += self.parts.get(name, ())
        for name in self.same:
            old, new = self.news(name, after, again)
            if name not in found:       # a separator only repeats what is there. Tables and unknown parts do not
                new = [text for text in new if _BRINGS.search(text) and not again]
            if new and (not again or not any(old) or renewed(old, [text for text in new if not _DONE.search(text)])):
                return True
        return False

    def take(self, inner, env):
        """A loop inside this one has ended. It began with ENV."""
        self.early |= inner.early
        self.needed |= inner.needed
        for name, filled in inner.renewed.items():
            self.renewed[name] = self.renewed.get(name, False) or filled
        for name, more in inner.parts.items():
            self.parts[name] |= more
        if self.first is not None:
            self.failed += inner.failed
            for mine, theirs in ((self.same, inner.same), (self.grown, inner.grown)):
                mine |= {name for name in theirs if self.kept(env.get(name), self.first.get(name))}


class Reads:
    """The variables that an expression can use. A loop notes the ones that are read."""
    def __init__(self, env, turn, into=''):
        self.env, self.turn, self.into = env, turn, into

    def get(self, name, default=None):
        self.turn.reads(name, self.env, self.into)
        return self.env.get(name, default)


def product(left, right):
    """Pairs of alternatives that one path can hold, and whether these are all.

    Beyond the limit each alternative still appears at least once.
    """
    if len(left) == len(right) == 1:
        return [(left[0], right[0])], True
    work(len(left)*len(right))
    pairs = [(a, b) for a in left for b in right if agree(wording(a), wording(b))]
    if not pairs:       # nothing fits together, so the branches were not understood
        pairs = [(a, b) for a in left for b in right]
    if len(pairs) <= MAX_PAIRS or min(len(left), len(right)) < 2:
        return pairs, True
    chosen, met = {}, [set(), set()]
    for turn in (0, 1):
        groups = {}
        for n, pair in enumerate(pairs):
            groups.setdefault(id(pair[turn]), []).append(n)
        for i, (key, group) in enumerate(groups.items()):
            if key not in met[turn]:
                n = group[i % len(group)]
                chosen[n] = pairs[n]
                met[0].add(id(pairs[n][0]))
                met[1].add(id(pairs[n][1]))
    return [chosen[n] for n in sorted(chosen)], len(chosen) == len(pairs)


def spaced(text):
    """Two texts that differ only in the space between words are the same statement."""
    return text if '--' in text else _SPACE.sub(lambda m: m[1] or ' ', text).strip()


def complete(texts):
    """Leave out paths on which no branch has chosen a table, such as SELECT * FROM followed by nothing. They cannot run."""
    kept = [t for t in texts if not _NAMELESS.search(spaced(t))]
    return kept or list(texts)


def character(code):
    """The text of CHR(39) or #39. A control character separates words like a line break."""
    return '\t' if code == 9 else '\n' if code < 32 else chr(code) if code < 0x110000 and not 0xD800 <= code < 0xE000 else HOLE


def later(mark, function, *args):
    """A function of a parameter. It is applied as soon as a call supplies the text. Nothing else can be put off."""
    if not _TAKES.fullmatch(mark):
        return mark
    name, _, before = mark[1:-1].partition(':')
    sign = hashlib.sha256(repr((before, function.__name__, args)).encode('utf-8', 'surrogatepass')).hexdigest()[:16]
    _STEPS[sign] = before, function, args
    return f'\x02{name}:{sign}\x02'


def applied(mark, text):
    """The text of a parameter after the functions that its mark remembers."""
    sign = mark[1:-1].partition(':')[2]
    if not sign:
        return text
    before, function, args = _STEPS[sign]
    return function(applied(f'\x02x:{before}\x02', text) if before else text, *args)


def trimmed_only(mark):
    """Blanks at both ends of a statement make no difference."""
    sign = mark[1:-1].partition(':')[2]
    while sign:
        sign, function, args = _STEPS[sign]
        if function is not changed or 'TRIM' not in args[0]:
            return False
    return True


def unsure(text):
    """A text after a change that nobody can follow. The marks of parameters stay: what a call passes in is not what runs."""
    marks = _OPEN.split(text)[1::2]
    return next((mark for mark in (MORE, LOST) if mark in marks), '') or ''.join(later(mark, unsure) for mark in marks if _TAKES.fullmatch(mark)) or HOLE


def changed(text, name, chars=' ', beside=False):
    """UPPER, LOWER and TRIM on the known parts of a text. An unknown part stops a TRIM.

    BESIDE: other blanks, or another unknown part, stand beside a parameter. When it holds nothing itself, the TRIM goes on there.
    """
    parts = _OPEN.split(text)       # every second part is unknown
    several = len(parts) > 3
    if name in ('UPPER', 'LOWER'):
        parts[::2] = [p.upper() if name == 'UPPER' else p.lower() for p in parts[::2]]
        parts[1::2] = [later(p, changed, name) for p in parts[1::2]]
    if name in ('TRIM', 'LTRIM'):
        parts[0] = parts[0].lstrip(chars)
        if not parts[0] and len(parts) > 1:
            parts[1] = later(parts[1], changed, 'LTRIM', chars, parts[2][:1] in (tuple(chars) if parts[2] else ('',)*several))
    if name in ('TRIM', 'RTRIM'):
        parts[-1] = parts[-1].rstrip(chars)
        if not parts[-1] and len(parts) > 1:
            parts[-2] = later(parts[-2], changed, 'RTRIM', chars, parts[-3][-1:] in (tuple(chars) if parts[-3] else ('',)*several))
    return ''.join(parts) or LOST*beside


def exchanged(text, old, new, once=False, fold=False):
    """StringReplace on the known parts of a text. A part that nobody knows can hold a match as well, or a piece of one."""
    lines = not old.strip('\n')     # #13#10 is one line break, and so is the end of a line in a list
    new = new or '\n'*lines         # without #10 there is still #13, and SQL that works has a blank there anyway
    find, size = re.compile('\n+' if lines else re.escape(old), re.I if fold else 0), 1 if lines else len(old)
    same = (lambda a, b: a.casefold() == b.casefold()) if fold else str.__eq__
    parts = _OPEN.split(text)
    if len(parts) == 1 or once and find.search(parts[0]):
        return find.sub(lambda m: new, parts[0], count=int(once))+''.join(parts[1:])

    def known(part, left, right):
        """What stays certain of a part between unknown ones, and whether a match can reach into it from there."""
        if left and right and size > 1 and any(same(part, old[i:i+len(part)]) for i in range(1, size-len(part))):
            return '', True, True       # it can stand in the middle of a match
        found = []
        for n in [n for n in range(min(size-1, len(part))*left, 0, -1) if same(part[:n], old[-n:])]+[0]:
            end = max((m.end() for m in find.finditer(part, n)), default=n)
            cut = next((k for k in range(min(size-1, len(part)-end)*right, 0, -1) if same(part[-k:], old[:k])), 0)
            found.append((find.sub(lambda m: new, part[n:len(part)-cut]), cut))
        ends = os.path.commonprefix([x[::-1] for x, _ in found])[::-1] if len({cut for _, cut in found}) == 1 else ''
        return ends, len(found) > 1, max(cut for _, cut in found) > 0
    if once and any(find.search(part) for part in parts[2::2]):     # the first match can also stand in front of it
        return known(parts[0], False, True)[0]+unsure(text)
    sure = [known(part, i > 0, 2*i+2 < len(parts)) for i, part in enumerate(parts[::2])]
    out = sure[0][0]
    for i, mark in enumerate(parts[1::2]):
        whole = not (sure[i][2] or sure[i+1][1] or once and len(parts) > 3)
        done = later(mark, exchanged, old, _OPEN.sub(HOLE, new), once, fold) if whole else mark
        out += (done if done != mark else unsure(mark))+sure[i+1][0]
    return out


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


def setting(kind, test):
    """The name of a build setting and the value that a part needs. Any other condition stands for itself."""
    if kind in ('ifdef', 'ifndef'):
        return test.partition(' ')[0], kind == 'ifdef'
    found = re.fullmatch(r'(not)?\s*\(?\s*defined\s*\(?\s*(\w+)\s*\)*', test)
    return (found[2], not found[1]) if found else (kind+' '+test if kind == 'ifopt' else test, True)


def regions(marks, size):
    """Parts that only some builds have: (first token, token after the last one, the settings that they need)."""
    found, opened = [], []
    for at, kind, test in [*marks, *[(size, 'endif', '')]*len(marks)]:      # what is still open ends with the text
        if kind in ('ifdef', 'ifndef', 'if', 'ifopt'):
            opened.append((at, (), setting(kind, test)))
        elif opened:
            first, before, own = opened.pop()
            found.append((first, at, (*before, own) if own else before))
            if kind in ('else', 'elseif'):
                before = (*before, (own[0], not own[1])) if own else before
                opened.append((at, before, setting(kind, test) if kind == 'elseif' else None))
    return found


def fits(a, b):
    """Can B follow A? Two texts side by side, or an operator without a value, are no program."""
    return not (a[0] == b[0] == "'" or a in (':=', '=', '+', '||', ',', '(') and b in (';', ')', ',') and a+b != '()')


def builds(tokens, marks, fits=fits):
    """What the compiler sees for every combination of build settings that it accepts, and whether these are all."""
    parts = regions(marks, len(tokens))
    names = list(dict.fromkeys(name for *_, needs in parts for name, _ in needs))
    n = len(names)
    if not n:
        return [tokens], True
    whole = n < 4       # beyond that: all of them, none, and each one alone, such as one setting for each site
    choices = itertools.product((True, False), repeat=n) if whole else [[True]*n, [False]*n, *([i == j for j in range(n)] for i in range(min(n, MAX_BUILDS-2)))]
    found, edges = {}, {at for at, *_ in marks}
    for values in choices:
        given = dict(zip(names, values))
        out = [(a, b) for a, b, needs in parts if any(given[name] != value for name, value in needs)]
        kept = tuple(i for i in range(len(tokens)) if not any(a <= i < b for a, b in out))
        # One setting for each site: none of them, or two at once, often leaves something that nobody can build.
        found[kept] = all(fits(tokens[i].key, tokens[j].key) for i, j in zip(kept, kept[1:]) if j > i+1 or j in edges)
    return [[tokens[i] for i in kept] for kept, good in found.items() if good or not any(found.values())], whole


def span(keys):
    """The number of tokens inside the bracket that opens KEYS."""
    depth = 0
    for i, k in enumerate(keys):
        depth += (k == '(') - (k == ')')
        if not depth:
            return i-1
    return len(keys)


def pieces(ts, stop):
    """Split at a separator outside brackets."""
    depth = start = 0
    for i, t in enumerate(ts):
        depth += (t.key == '(') - (t.key == ')')
        if not depth and t.key == stop:
            yield ts[start:i]
            start = i+1
    yield ts[start:]


def dynamic(ts, env):
    """Every text an expression may hold. Unknown parts stay visible as holes."""
    depth = 0
    for i, t in enumerate(ts):
        depth += (t.key == '(') - (t.key == ')')
        if not depth and t.key in ('USING', 'INTO', 'RETURNING', 'BULK'):
            ts = ts[:i]
            break
    results = ['']
    for part in pieces(ts, '||'):
        keys = [t.key for t in part]
        literal = quoted(part[0].raw) if len(part) == 1 else None
        if literal is not None:
            values = [literal]
        elif len(part) == 1 and keys[0].isdigit():
            values = keys
        elif keys == ['NULL']:
            values = ['']
        elif keys[1:2] == ['('] and keys[-1] == ')' and keys[0] in {'CHR', 'NCHR'} | _SAME_TEXT:
            values = evaluate(keys[0], list(pieces(part[2:-1], ',')), env)
        elif keys[:1] == ['('] and keys[-1] == ')':
            values = dynamic(part[1:-1], env)
        else:
            values = env.get(''.join(keys), [HOLE])
        pairs, whole = product(results, values)
        results = unique([along(a+b, a, b) for a, b in pairs]+[MORE]*(not whole))
    return results


def evaluate(name, args, env):
    """A function with a certain result. Everything else is unknown, never a guess."""
    if name in ('CHR', 'NCHR'):
        keys = [t.key for t in args[0]] or ['']
        code = int(keys[0]) if keys[0].isdigit() and keys[1:2] in ([], ['USING']) else -1
        # What a code above 127 stands for depends on the character set of the database.
        return [character(code) if 0 <= code < 128 or name == 'NCHR' and code >= 0 else HOLE]
    chars = dynamic(args[1], env) if len(args) == 2 and name in ('LTRIM', 'RTRIM') else [' '] if len(args) == 1 else [HOLE]
    if len(chars) != 1 or HOLE in chars[0]:
        return [HOLE]
    return [along(changed(text, name, chars[0]), text) for text in dynamic(args[0], env)]


def held(name):
    """What a variable held when a routine started."""
    return '\x02'+name+'\x02'


def made(old, new, name, turn):
    """A text after a routine has changed it. Its other parameters stay unknown. Without NEW nobody knows what it does."""
    if new is None:
        return unique(old+[HOLE])
    pairs, whole = product(apart([again(text, turn) for text in new]), old)
    fill = lambda mark, text: applied(mark, text) if mark[0] == '\x02' and mark[1:-1].partition(':')[0] == name else mark if mark == MORE else HOLE
    found = [along(_OPEN.sub(lambda m: fill(m[0], b), a), a, b) for a, b in pairs]
    return unique([along(HOLE, x) if LOST in x else x for x in found]+[MORE]*(not whole))


def find(keys, i, stops):
    """First stop word outside brackets and CASE expressions, or the end of the statement."""
    depth = case = 0
    while i < len(keys):
        k = keys[i]
        if k == '(':
            depth += 1
        elif k == ')':
            depth -= 1
        elif depth <= 0 and (k == ';' or not case and k in stops):
            return i
        elif k == 'CASE':
            case += 1
        elif k == 'END' and case:
            case -= 1
        i += 1
    return i


# A timestamp type qualifier cannot introduce a common table expression.
def _timestamp_zone(keys, i):
    return (keys[i] == 'WITH' and
            (keys[i+1:i+3] == ['TIME', 'ZONE'] or keys[i+1:i+4] == ['LOCAL', 'TIME', 'ZONE']) and
            (keys[i-1:i] == ['TIMESTAMP'] or
             i >= 4 and keys[i-4:i-2] == ['TIMESTAMP', '('] and keys[i-1] == ')'))


def split(tokens):
    """Yield (marker, tokens). A compound header never swallows the statement after it."""
    keys = [t.key for t in tokens]
    i = 0
    while i < len(tokens):
        k = keys[i]
        if k in (';', 'IS', 'AS', 'THEN') or k == 'EXCEPTION' and keys[i+1:i+2] != ['WHEN']:
            i += 1
        elif k in ('LOOP', 'ELSE', 'BEGIN', 'EXCEPTION', 'DECLARE'):
            yield k, []
            i += 1
        elif k == 'END':
            yield 'END '+''.join(keys[i+1:i+2]), []
            i = find(keys, i+1, ()) + 1
        elif keys[i:i+2] == ['<', '<']:
            yield '<<', tokens[i+2:i+3]
            i = next((j for j in range(i+2, len(keys)) if keys[j-1:j+1] == ['>', '>']), len(keys)) + 1
        elif k in ('IF', 'ELSIF', 'WHEN', 'WHILE', 'FOR', 'CASE'):
            j = find(keys, i+1, {'WHILE': ('LOOP',), 'FOR': ('LOOP',), 'CASE': ('WHEN',)}.get(k, ('THEN',)))
            yield k, tokens[i:j]
            i = j
        elif k == 'FORALL':
            i = max(i+1, find(keys, i+1, oracle_sql.DML | {'EXECUTE'}))
        elif k in ('PROCEDURE', 'FUNCTION'):
            i = find(keys, i+1, ('IS', 'AS'))
        else:
            j = i
            while j < len(keys) and keys[j] != ';':
                j += 1
            yield '', tokens[i:j]
            i = j


def text_of(ts):
    chunks, line = [], ts[0].line
    for t in ts:
        chunks.extend(['\n'*(t.line-line) if t.line > line else ' ', t.raw])
        line = t.last
    return ''.join(chunks).strip()


def parse_argument(args):
    """Resolve DBMS_SQL.PARSE's STATEMENT formal, even in a mixed call.

    A missing or duplicate binding never makes the cursor or language flag SQL.
    """
    found = []
    named = False
    for i, arg in enumerate(args):
        if len(arg) >= 2 and arg[1].key == '=>':
            named = True
            if arg[0].key in ('STATEMENT', '"STATEMENT"'):
                found.append(arg[2:])
        elif named:
            return None
        elif i == 1:
            found.append(arg)
    return found[0] if len(found) == 1 else None


def may_overflow(bound, values, catch_value):
    """A bounded local can reject an input before overwriting its old value."""
    if not bound:
        return False
    size, chars = bound
    for value in values:
        # Unknown holes have no intrinsic width. Only infer a failure from
        # them in the presence of an explicit VALUE_ERROR handler. Otherwise
        # only the known part of a value can prove that the bound is exceeded.
        if catch_value and _OPEN.search(value):
            return True
        literal = _OPEN.sub('', value)
        if (len(literal) if chars else len(literal.encode('utf8', 'surrogatepass'))) > size:
            return True
    return False


def statements(tokens, src, path, out, calls=None, cursors=None, writers=None, given=None, known=frozenset()):
    """Record table access. Return the aliases and table names seen in static SQL.

    WRITERS names the routines of this file that can change a text: {routine: (parameters, other variables, what they make of them)}.
    With GIVEN, the texts at the beginning, only return what the variables hold in the end. KNOWN: the names that the whole file declares.
    """
    import plsql
    env, frames, names, rows = dict(given or {}), [], set(), []
    ends = []       # states in which the routine returns
    local, opened = set(), {}       # cursors of this routine, and the statement that each one runs
    out.setdefault('queries', [])
    kept = [x for x in (out['queries'], out['gaps'], out['edges'], calls, rows) if x is not None]

    def block(sql, line):
        """An anonymous block held in a string. Its calls and tables are candidates."""
        try:
            body = list(plsql._tokens(sql))
        except ValueError:
            return []
        found, made = dict(edges=[], gaps=[], rules=[], queries=[]), []
        plsql._effects(body[body[0].key == 'CALL':], src, path, found, made)
        calls.extend(dict(c, start=line, end=line, weak=True) for c in made if HOLE.strip('_') not in c['dst'])
        return [ref for q in found['queries'] for ref in q['refs']]

    def site(sql, line, target='SQL', runtime=False, notes=()):
        """target SQL keeps source lines. Anything else is located at its use."""
        row = dict(file=path, line=line, method=src, target=target, sql=sql[:MAX_TEXT], refs=[], reasons=[])
        if given is not None:
            rows.append(row)
            return
        first = sql.split(None, 1)[0].upper() if sql.strip() else ''
        truncate = _TRUNCATE.match(sql)
        if runtime and truncate:
            if HOLE.strip('_') in truncate[1]:
                row['reasons'].append('未能解析資料表、Schema 或 DB Link')
            else:
                row['refs'] = [dict(kind='TRUNCATES', name=truncate[1].replace('"', '').upper(), alias='', line=1)]
        elif runtime and first in _BLOCK and calls is not None:
            row['refs'] = block(sql, line)
        else:
            try:
                _, row['refs'], row['reasons'] = oracle_sql.analyze(sql)
            except (ValueError, RecursionError):
                row['reasons'].append('SQL 語法不完整或巢狀過深')
                if runtime and HOLE in sql:         # CHR(39)||P: the closing quote is in the unknown part
                    try:
                        row['refs'] = oracle_sql.analyze(repair(sql))[1]
                    except (ValueError, RecursionError):
                        pass
        if runtime:
            row['reasons'].append('動態 SQL，需核對執行期參數')
        row['reasons'].extend(notes)
        if not row['refs'] and not row['reasons']:
            row['reasons'].append('未找到來源物件')
        row['status'] = 'unresolved' if not row['refs'] else 'candidate' if row['reasons'] else 'parsed'
        out['queries'].append(row)
        rows.append(row)
        for note in row['reasons']:
            out['gaps'].append(dict(path=path, src=src, start=line, end=line, reason=note))
        for ref in row['refs']:
            where = line+ref['line']-1 if target == 'SQL' else line
            names.update(filter(None, (ref['alias'], ref['name'].rsplit('.', 1)[-1])))
            out['edges'].append(dict(src=src, path=path, start=where, end=where, kind=ref['kind'],
                dst=ref['name'], resolution='candidate' if row['reasons'] else 'static'))

    def paths(values, line):
        """One statement for every path of an execution. A path without readable text stays visible as well."""
        values = [v for v in values if v.strip()] or [HOLE]     # EXECUTE IMMEDIATE NULL runs nothing
        known = {spaced(v): v for v in reversed(complete([v for v in values if v not in (HOLE, MORE)]))}
        for sql in reversed(known.values()):
            open_ = sql.lstrip().startswith(HOLE)
            site(sql, line, 'DYNAMIC', True, [OTHER_PATH if open_ else BRANCH]*(len(values) > 1))
        if HOLE in values:
            site(HOLE, line, 'DYNAMIC', True, [OTHER_PATH]*(len(values) > 1))
        if MORE in values:
            site(HOLE, line, 'DYNAMIC', True, [TOO_MANY])

    def text(ts, into=''):
        """What an expression can hold here. INTO is the variable that it is added to."""
        return dynamic(ts, Reads(env, turn, into) if turn.first is not None else env)

    def written(keys):
        """SELECT .. INTO S, FETCH .. INTO S and BUILD(S) give a variable a text that the source does not show."""
        for i in (i for i, k in enumerate(keys) if k == 'INTO'):
            stop = next((j for j in range(i, len(keys)) if keys[j] in ('FROM', 'USING', 'VALUES', '(', 'LIMIT')), len(keys))
            for name in ''.join(keys[i+1:stop]).split(','):
                if name in env:
                    env[name] = [HOLE]
        for i, name in enumerate(keys):
            if i and keys[i-1] == 'OUT' and name in env:        # EXECUTE IMMEDIATE .. USING OUT S
                env[name] = [HOLE]
        if keys[0] in oracle_sql.DML | {'EXECUTE', 'OPEN', 'FETCH', 'CLOSE', 'RETURN', 'RAISE', 'DBMS_LOB'}:
            return
        calls_ = []
        for i, k in enumerate(keys):
            if k == '(':
                calls_.append(keys[i-1] if i else '')
            elif k == ')' and calls_:
                calls_.pop()
            elif env.get(k) == [''] and calls_ and calls_[-1] not in _READS and re.fullmatch(r'\w[\w$#]*', calls_[-1]) and \
                    keys[i-1] in ('(', ',', '=>') and keys[i+1:i+2] in ([')'], [',']):
                env[k] = [HOLE]

    def affected(ts, keys):
        """What DBMS_LOB and other routines of this file do to a text of this one."""
        for i, k in enumerate(keys):
            inside = keys[i+1:i+2] == ['(']
            if k == 'DBMS_LOB' and keys[i+3:i+4] == ['(']:
                args = list(pieces(ts[i+4:i+4+span(keys[i+3:])], ','))
                name = ''.join(t.key for t in args[0])
                if keys[i+2] in ('APPEND', 'WRITEAPPEND') and len(args) > 1:
                    turn.reads(name, env, name)
                    pairs, whole = product(env.get(name, [HOLE]), text(args[-1], name))
                    env[name] = unique([along(a+b, a, b) for a, b in pairs]+[MORE]*(not whole))
                elif keys[i+2] == 'CREATETEMPORARY':
                    env[name] = ['']
                elif keys[i+2] in ('WRITE', 'COPY', 'TRIM', 'ERASE', 'LOADFROMFILE', 'LOADCLOBFROMFILE', 'READ', 'CONVERTTOCLOB'):
                    env.update((x, [HOLE]) for x in {name, ''.join(t.key for t in args[-1])} if x in env)
            elif k in (writers or {}) and (inside or i == len(keys)-1):
                takes, others, makes = writers[k]
                changes = {name: name for name in others}       # a variable here -> its name in that routine
                for n, arg in enumerate(pieces(ts[i+2:i+2+span(keys[i+1:])], ',') if inside else ()):
                    words = [t.key for t in arg]
                    named = words[1:2] == ['=>']
                    if (words[0] if named else n) in takes:
                        changes[''.join(words[2:] if named else words)] = takes[words[0] if named else n]
                same, changes = collections.defaultdict(choose), {name: its for name, its in changes.items() if name in env}
                for name, its in changes.items():
                    turn.reads(name, env, name)
                    anew = [text for text in makes.get(its) or [HOLE] if not re.search('\x02'+re.escape(its)+'(?::\\w+)?\x02', text)]
                    if anew:
                        turn.replaces(name, anew)
                env.update((name, made(env[name], makes.get(its), its, same)) for name, its in changes.items())

    def leaving(env, inner):
        """A state that leaves these blocks. The names that they declare end there."""
        env = dict(env)
        for name, value in ((name, value) for frame in reversed(inner) for name, value in frame['own'].items()):
            env.pop(name, None) if value is None else env.update({name: value})
        return env

    def raises(env):
        """An error can end the block here, with these values."""
        at = next((n for n in reversed(range(len(frames))) if frames[n]['kind'] == 'BEGIN'), None)
        if handled and at is not None and not dead:
            found, state = frames[at]['raised'], leaving(env, frames[at+1:]+[dict(own=own or {})])
            fresh = not found or not unchanged(found[-1], state)
            found += [state]*fresh
            if turn.first is not None and (fresh or not turn.failed):
                turn.failed.append(dict(env))

    def fails(keys):
        """Can this expression raise an error? A call can, and so can a name that is no variable of this routine."""
        if '/' in keys and any(k=='/' and (i+1==len(keys) or not re.fullmatch(r'0*[1-9][0-9]*',keys[i+1]))
                               for i,k in enumerate(keys)):
            return True
        return any(re.fullmatch(r'"?[^\W\d][\w$#]*"?', k) and k not in _SURE and (not i or keys[i-1] not in ('.', '%', ':')) and (
            keys[i+1:i+2] == ['('] or k not in declared and k not in env) for i, k in enumerate(keys))

    def adds(name, keys):
        """Does this expression go on with the text itself? MAKE(S) only gets it. When that call fails, S stays as it was."""
        calls = []
        for i, k in enumerate(keys):
            if k == '(':
                calls.append(i > 0 and keys[i-1] not in _SURE and re.fullmatch(r'"?[^\W\d][\w$#]*"?', keys[i-1]))
            elif k == ')':
                del calls[-1:]
            elif k == name and not any(calls):
                return True
        return False

    steps, i, dead = list(split(tokens)), 0, False      # DEAD: this path has ended with RETURN or RAISE
    handled = any(mark == 'EXCEPTION' for mark, _ in steps)
    catch_value = handled and any(mark == 'WHEN' and any(t.key == 'VALUE_ERROR' for t in ts)
                                  for mark, ts in steps)
    declared = known or plsql._declared([t.key for t in tokens])
    own, labels, passed, jumps = None, set(), {}, collections.defaultdict(list)     # names that a nested block declares, labels in front of a loop, those that were met, and GOTO
    limits, enclosing_limits = {}, None
    rounds = short = 0
    risky = False       # the loop that comes next has a condition that can fail
    limit = WORK.done+MAX_WORK
    turn = Round()      # what this round of the loop has read and set
    while i < len(steps):
        mark, ts = steps[i]
        i += 1
        keys = [t.key for t in ts]
        frame = frames[-1] if frames else None
        if keys and WORK.done > limit:
            short = short or ts[0].line
            break
        if keys and mark in ('IF', 'CASE', 'WHILE', 'FOR'):     # IF BUILD(S) THEN
            if fails(keys) or keys[2:3] == ['IN'] and len(keys) == 4:       # FOR R IN CURSOR
                raises(env)
                risky = mark in ('WHILE', 'FOR')
            affected(ts, keys)
            written(keys)
        # Each branch starts from the state before the choice. They join at its end.
        if mark in ('IF', 'CASE', 'LOOP', 'BEGIN'):
            endless = mark == 'LOOP' and (i < 2 or steps[i-2][0] not in ('FOR', 'WHILE'))       # only EXIT leaves it
            starts = mark in ('LOOP', 'BEGIN')
            frames.append(dict(kind=mark, base=env, arms=[], exits=[], closed=mark == 'BEGIN' or endless, fresh=mark == 'CASE',
                               ended=dead, start=i, sizes=[len(x) for x in kept], opened=dict(opened), turns=1, around=turn, done=[],
                               labels=labels if starts else set(), own=own or {} if mark == 'BEGIN' else {}, raised=[], others=False, fails=risky and mark == 'LOOP',
                               outer_limits=enclosing_limits if mark == 'BEGIN' else None))
            if mark == 'BEGIN':
                enclosing_limits = None
            own, labels, risky = None if mark == 'BEGIN' else own, set() if starts else labels, False
            turn = Round(env) if mark == 'LOOP' else turn
            env = dict(env)
        elif mark == 'DECLARE':
            enclosing_limits, limits = limits, dict(limits)
            own = {}
        elif mark == '<<':      # GOTO can lead here
            labels.add(keys[0])
            if keys[0] in jumps:
                env, dead = merge([env]*(not dead)+[leaving(x, inner[len(frames):]) for x, inner in jumps.pop(keys[0])], env), False
            passed[keys[0]] = i, dict(env)
        elif frame and (mark in ('ELSIF', 'ELSE') or mark == 'WHEN' and frame['kind'] in ('CASE', 'EXCEPTION')):
            if not frame['fresh'] and not dead:
                frame['arms'].append(env)
            frame.update(fresh=False, closed=frame['closed'] or mark == 'ELSE')
            env, dead = dict(frame['base']), frame['ended']
            frame['others'] = frame['others'] or frame['kind'] == 'EXCEPTION' and 'OTHERS' in keys
            if keys:        # the arms below come after this condition as well
                if frame['kind'] != 'EXCEPTION' and fails(keys):
                    raises(env)
                affected(ts, keys)
                written(keys)
                frame['base'] = dict(env)
        elif frame and mark == 'EXCEPTION' and frame['kind'] == 'BEGIN':
            # An error leaves the block with the values that it had at a statement that can fail.
            before = merge(frame['raised'] or [frame['base'], env], frame['base'])
            frame.update(kind=mark, base=before, arms=[] if dead else [env], fresh=True)
            env, dead = dict(before), frame['ended']
        elif frame and mark[:4] == 'END ':
            kind = mark[4:] if mark[4:] in ('IF', 'CASE', 'LOOP') else 'BEGIN'
            if kind != 'BEGIN' and any(f['kind'] == kind for f in frames):
                while frames[-1]['kind'] in ('BEGIN', 'EXCEPTION'):     # a block whose end was not recognised
                    frames.pop()
            frame = frames[-1]
            if frame['kind'] == kind or kind == 'BEGIN' and frame['kind'] == 'EXCEPTION':
                if frame['outer_limits'] is not None:
                    limits = frame['outer_limits']
                base, left = frame['base'], frame['arms']+[env]*(not dead)
                if kind == 'LOOP':
                    frame['done'].append(turn)
                    if left and frame['fails']:         # the condition, or the next row of a cursor
                        dead = False
                        raises(merge(left, base))
                    if left:
                        again = frame['turns'] > 1
                        after = merge([turn.first, *left], base)
                        other, longer = turn.shows(after, again) if turn.failed else ((), ())
                        more = turn.changes(after, again) or other or not again and any(
                            after[n] is not old and renewed(old, [v for x in left for v in x.get(n, [HOLE])]) for n, old in base.items())
                        last = rounds >= MAX_ROUNDS or frame['turns'] >= MAX_TURNS
                        short = short or more and last and tokens[0].line
                        if more and not last:
                            rounds += 1
                            # This round replaces a text. The next one starts with what it has left.
                            for x, size in zip(kept, frame['sizes']):
                                del x[size:]
                            opened, passed = dict(frame['opened']), {name: at for name, at in passed.items() if at[0] <= frame['start']}
                            env, dead, i, turn = dict(after), frame['ended'], frame['start'], Round(after)
                            frame.update(arms=[], exits=[], turns=frame['turns']+1)
                            continue
                        for x in turn.longer(after, longer) if longer else ():
                            dead = False
                            raises(x)
                    turn = frame['around']
                    for x in frame['done']:
                        turn.take(x, base)
                if kind == 'CASE' and not frame['closed']:      # CASE_NOT_FOUND
                    dead, frame['closed'] = frame['ended'], True
                    raises(base)
                frames.pop()
                left = frame['exits']+left*(not frame['exits'] or not frame['closed'])+[base]*(not frame['closed'] and not frame['ended'])
                if not frame['others']:         # an error that nobody handles here goes on
                    dead = False
                    for x in frame['raised']:
                        raises(leaving(x, [frame]))
                env, dead = (leaving(merge(left, base), [frame]), False) if left else (env, True)
        if not keys:
            continue
        if mark == 'FOR' and keys[2:4] == ['IN', '(']:
            inner = ts[4:-1]
            if inner and inner[0].key in ('SELECT', 'WITH', '('):
                site(text_of(inner), inner[0].line)
            continue
        cursor = keys[3] if mark == 'FOR' and keys[2:3] == ['IN'] and len(keys) > 3 else \
            keys[1] if keys[0] in ('OPEN', 'FETCH') and len(keys) > 1 else ''
        if cursor in opened:
            if keys[0] != 'FETCH':      # the same statement runs again here
                run, runs = dict(file=path, line=ts[0].line, method=src), opened[cursor].setdefault('runs', [])
                runs += [run]*(run not in runs)
        elif cursor in (cursors or {}) and cursor not in local:
            site(text_of(cursors[cursor]), ts[0].line, 'CURSOR '+cursor)
            opened[cursor] = rows[-1]
        if mark:
            continue
        if keys[0] == 'CURSOR':
            local.update(keys[1:2])
        # DEFAULT is also valid inside SQL (XMLNAMESPACES, INSERT and UPDATE).
        assign = 0 if keys[0] in oracle_sql.DML else next(
            (i for i, k in enumerate(keys) if i and k in (':=', 'DEFAULT')), 0)
        if own is not None and keys[0] not in _NO_CALL:
            own.setdefault(keys[0], env.get(keys[0]))
        if len(keys) > 1 and (own is not None or not frames):
            # Record declarations outside executable statements. Shadowed locals
            # use their own bounds, which are discarded at the end of the block.
            if keys[1] in _TEXT_TYPE or own is not None and not assign:
                limits.pop(keys[0], None)
            if (len(keys) >= 5 and keys[1] in _TEXT_TYPE and keys[2] == '(' and
                    re.fullmatch(r'[0-9]{1,6}', keys[3]) and keys[4] in (')','BYTE','CHAR')):
                limits[keys[0]] = int(keys[3]), keys[4] == 'CHAR' or keys[1].startswith('N')
        if assign:
            name = ''.join(keys[:assign]) if keys[1] in ('.', '(') else keys[0]
            grows = keys[0] in keys[assign+1:]      # S := S || ', ' || X
            value = text(ts[assign+1:], name if grows else '')
            overflow = handled and may_overflow(limits.get(name), value, catch_value)
            unsure = fails(keys[assign+1:]) or overflow
            late = unsure and not overflow and adds(keys[0], keys[assign+1:])        # a text that is still being put together is no statement
            if unsure and not late:
                raises(env)
            env[name] = value
            if not grows:
                turn.replaces(name, env[name])
            affected(ts[assign+1:], keys[assign+1:])
            if late:
                raises(env)
            continue
        if keys[1:2] and (keys[1] in _TEXT_TYPE or keys[-2:] == ['%', 'TYPE']):
            env[keys[0]] = ['']         # declared without a value
            continue
        if keys[0] not in _NO_CALL or fails(keys[1:] if keys[0] == 'RETURN' else keys[keys.index('WHEN'):] if 'WHEN' in keys else []):
            raises(env)
        values = None
        if 'EXECUTE' in keys and keys[keys.index('EXECUTE')+1:][:1] == ['IMMEDIATE']:
            pos = keys.index('EXECUTE')
            values = text(ts[pos+2:])
        elif 'DBMS_SQL' in keys and 'PARSE' in keys:
            pos = keys.index('DBMS_SQL')
            args = list(pieces(ts[keys.index('PARSE')+2:-1], ','))
            sql_arg = parse_argument(args)
            values = text(sql_arg) if sql_arg else [HOLE]
        elif 'OPEN' in keys and 'FOR' in keys and not set(keys) & {'SELECT', 'WITH'}:
            pos = keys.index('OPEN')
            values = text(ts[keys.index('FOR')+1:])
        if values is not None:
            paths(values, ts[pos].line)
            written(keys)
            continue
        if keys[0] in ('RETURN', 'RAISE', 'RAISE_APPLICATION_ERROR'):
            ends += [leaving(env, frames)]*(keys[0] == 'RETURN' and not dead)
            dead = True
        elif keys[0] in ('EXIT', 'CONTINUE'):       # the loop ends, or starts again, with what is set here
            loops = [n for n, f in enumerate(frames) if f['kind'] == 'LOOP']
            loops = [n for n in loops if frames[n]['labels'].intersection(keys[1:2])] or loops
            if loops and not dead:
                frames[loops[-1]]['exits' if keys[0] == 'EXIT' else 'arms'].append(leaving(env, frames[loops[-1]+1:]))
                env, dead = dict(env), 'WHEN' not in keys
        elif keys[0] == 'GOTO' and len(keys) > 1:
            if keys[1] in passed:       # a loop without LOOP. The next round is only read there when this one has set something
                short = short or not unchanged(env, passed[keys[1]][1]) and ts[0].line
            elif not dead:
                jumps[keys[1]].append((dict(env), list(frames)))
            dead = True
        affected(ts, keys)
        written(keys)
        if keys[0] not in _NO_CALL | _STATEMENT:        # a routine can fail after it has set something
            raises(env)
        pos = next((i for i, k in enumerate(keys) if k in oracle_sql.DML and not _timestamp_zone(keys, i) and not (
            i and (keys[i-1] in ('.', '%', ':') or k == 'UPDATE' and keys[i-1] == 'FOR'))), None)
        if pos is not None:
            site(text_of(ts[pos:]), ts[pos].line)
            if keys[0] == 'CURSOR':
                opened[keys[1]] = rows[-1]
    short = short or jumps and tokens[0].line       # a label that nobody has found
    if short:
        out['gaps'].append(dict(path=path, src=src, start=short, end=short, reason=TOO_DEEP.format(short)))
    if given is not None:
        ends += [env]*(not dead)
        return merge(ends, {}) if ends else {}
    return names

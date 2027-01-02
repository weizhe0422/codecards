"""Components of text form files (.dfm): the SQL, table and routine names a designer set.

Delphi stores these values beside the unit and loads them when the form is created.
A method then only says qryLot.Open. This module reads the values, follows parent
forms, frames, data modules and provider chains, and finds the component that a
name in a method means. It never reads connection settings and executes nothing.
"""
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache

MAX_LINKS = 8       # parent forms, frames and component references followed for one name

_OPEN = re.compile(r'\s*(object|inherited|inline)\s+(?:(\w+)\s*:\s*)?(\w+)', re.I)
_PROPERTY = re.compile(r'\s*([^\W\d][\w.]*)\s*=\s*(.*)', re.S)
_PIECE = re.compile(r"'((?:[^']|'')*)'|#(\$[0-9A-Fa-f]+|\d+)")
_IDENT = re.compile(r'[^\W\d][\w.]*')
# Properties that show a text. A program can still read SQL back from a memo.
_SHOWN = set('''caption hint text lines items strings tabs title titles picklist keylist displaylabel displayname filter
 editmask displayformat simpletext name category helpkeyword imename filename initialdir defaultext'''.split())
_REFS = {'dataset', 'datasource', 'updateobject', 'providername', 'active', 'commandtype'}
_NAMES = {'tablename', 'storedprocname', 'procedurename', 'packagename'}
_WANTED = re.compile(r'\b(?:select|insert|update|delete|merge|truncate|begin|declare|call|exec|execute|with)\b', re.I)
_NESTED = re.compile(r'sql|command|query|script|statement', re.I)
# Statements a dataset runs when a row is saved, not when it is opened.
_SAVES = re.compile(r'(?:sql)?(?:(insert)|(modify|update|edit)|(delete))(?:sql)?')
SAVES = {'insert', 'modify', 'delete'}
# Kept without a value too. A method may set the SQL of a query that a provider reads.
_DATA = re.compile(r't\w*(?:query|dataset|table|proc|sql|command|provider)', re.I)
_MEMORY = re.compile('mem|virtual|client', re.I)
_ITEM = re.compile(r'item(?:\s*\[\d+\])?', re.I)
_CAPTION = re.compile(r'Caption\s*=\s*(.*)', re.I)
_HAN = '[\u3400-\u9fff]'       # the characters that a search reads as Chinese words, see retrieve.py
# Shortcuts. && is an ampersand, and a single & underlines the letter behind it.
_SHORTCUT = re.compile(r'[(（\[［【<]\s*&[^\W\d_]\s*[)）\]］】>]')      # 查詢(&Q). A digit there can be a number: 價格(&1)
_LETTER = re.compile(rf'^\s*&[A-Za-z]\s*(?={_HAN})|(?<={_HAN})\s*&[A-Za-z]\s*$')        # &S保存 and 確定&R
_ASIDE = re.compile(r'(?:\([^()]*\)|\[[^\[\]]*\])$')      # 查詢(F3) and 機台(1)


class Text:
    """One value and where the form file holds it."""
    __slots__ = ('property', 'value', 'path', 'first', 'last', 'group')

    def __init__(self, name, value, path, first, last):
        self.property, self.value, self.path, self.first, self.last = name, value, path, first, last
        plain = (name[:-8] if name.lower().endswith('.strings') else name).rpartition('.')[2].lower()
        m = _SAVES.fullmatch(plain) if 'sql' in plain else None
        self.group = 'shown' if plain in _SHOWN else 'insert' if m and m[1] else 'modify' if m and m[2] else 'delete' if m else 'open'

    @property
    def places(self):
        return frozenset((self.path, n) for n in range(self.first, self.last+1))


class Part:
    """A component. Names inside a frame start with the name of the frame."""
    __slots__ = ('name', 'shown', 'type', 'cls', 'kind', 'form', 'texts', 'refs', 'names')

    def __init__(self, name, cls, kind, form):
        self.name, self.shown, self.type, self.cls, self.kind, self.form = name.casefold(), name, cls, cls.casefold(), kind, form
        self.texts, self.refs, self.names = {}, {}, {}

    def over(self, base):
        """The same component after the values of a parent form or of the frame class."""
        if base is None:
            return self
        both = Part(self.shown, self.type, self.kind, self.form)
        both.texts, both.refs, both.names = {**base.texts, **self.texts}, {**base.refs, **self.refs}, {**base.names, **self.names}
        return both

    def seen_from(self, form):
        """An inherited component. Components it refers to may be changed in the child form."""
        part = Part(self.shown, self.type, self.kind, form)
        part.texts, part.refs, part.names = self.texts, self.refs, self.names
        return part


class Form:
    def __init__(self, path, name, cls, kind):
        self.path, self.name, self.shown, self.cls, self.kind = path, name.casefold(), cls, cls.casefold(), kind
        self.stem = path[:-4].casefold()
        self.parts = {}
        self.base = None


def _decode(row):
    """Quoted parts and character codes such as #13#10 or #25209 of one row."""
    text, found = '', False
    for m in _PIECE.finditer(row):
        found = True
        if m[2]:
            code = int(m[2][1:], 16) if m[2][0] == '$' else int(m[2])
            text += chr(code) if 5 < code < 0x110000 else '\ufffd'       # \x01 to \x05 are marks of the analysis itself
        else:
            text += m[1].replace("''", "'")
    return text, found


def _joined(text):
    """One item, when all its rows are there. Delphi breaks a long text anywhere, also between #13 and #10."""
    if any('\ud800' <= c <= '\udfff' for c in text):
        text = text.encode('utf-16', 'surrogatepass').decode('utf-16', 'replace')
    return text.replace('\r\n', '\n').replace('\r', '\n')        # #13 alone ends a line as well


def _strings(lines, i, rest):
    """Items of the value that starts in lines[i], and the index of its last row. A final + continues an item."""
    listed = rest.startswith('(')
    items, glued, row = [], False, rest[1:] if listed else rest
    while True:
        text, found = _decode(row)
        if glued and items:
            items[-1] += text
        elif found:
            items.append(text)
        glued = row.rstrip().endswith('+')
        if listed and ')' in _PIECE.sub('', row):
            break
        # A long value starts below its name.
        if not listed and not glued and (found or row.strip()):
            break
        if i+1 >= len(lines) or _OPEN.match(lines[i+1]):
            break
        i += 1
        row = lines[i]
    return [_joined(x) for x in items], i


def read(path, lines, is_sql):
    """The form in one text file. None for a binary or unfinished file."""
    form, stack, i = None, [], -1
    while i+1 < len(lines):
        i += 1
        row = lines[i]
        s = row.strip()
        if not s:
            continue
        low = s[:9].lower()
        if low in ('end', 'end>'):
            if not stack:
                return None
            stack.pop()
            continue
        if low == 'item':
            stack.append(None)
            continue
        if low.startswith(('object ', 'inherited', 'inline ')):
            m = _OPEN.match(row)
            if m:
                kind, name, cls = m[1].lower(), m[2] or '', m[3]
                if form is None:
                    form = Form(path, name, cls, kind)
                    stack.append(Part('', cls, kind, form))
                    continue
                around = next((p for p in reversed(stack) if p is not None and p.kind == 'inline'), None)
                part = Part(around.shown+'.'+name if around else name, cls, kind, form)
                stack.append(part)
                if name and (kind == 'inline' or _DATA.fullmatch(cls)):
                    form.parts[part.name] = part
                continue
        m = _PROPERTY.match(row)
        if not m or not stack:
            continue
        name, rest, first = m[1], m[2].strip(), i
        if rest.startswith('{'):        # pictures and other binary values
            while '}' not in lines[i] and i+1 < len(lines):
                i += 1
            continue
        plain = name[:-8] if name.lower().endswith('.strings') else name
        leaf = plain.rpartition('.')[2].lower()
        owner = next((p for p in reversed(stack) if p is not None), None)
        if rest[:1] in ("'", '#', '(', ''):
            items, i = _strings(lines, i, rest)
            if not items or owner is None or not owner.name:
                continue
            value = '\n'.join(items)
            if stack[-1] is None:
                if _NESTED.search(plain) and _WANTED.search(value) and is_sql(value):
                    plain += '#'+str(first+1)       # one of several statements in a collection
                    owner.texts[plain.lower()] = Text(name, value+'\n', path, first+1, i+1)
                    form.parts[owner.name] = owner
            elif leaf in _NAMES:
                if value.strip() and plain.lower() == leaf:     # LogTable.TableName belongs to a part of the component
                    owner.names[leaf] = Text(name, value.strip(), path, first+1, i+1)
                    form.parts[owner.name] = owner
            elif leaf in _REFS and '\n' not in value:
                owner.refs[leaf] = value
                form.parts[owner.name] = owner
            elif leaf == 'commandtext' or _WANTED.search(value) and is_sql(value):
                owner.texts[plain.lower()] = Text(name, value+'\n', path, first+1, i+1)
                form.parts[owner.name] = owner
        elif leaf in _REFS and owner and stack[-1] is owner and owner.name and _IDENT.fullmatch(rest):
            owner.refs[leaf] = rest
            form.parts[owner.name] = owner
    return form if form and not stack else None


def _title(lines, i, rest):
    """A caption as people read it, and the index of its last row. Only rows that hold text belong to it, never the next property.
    Designers stretch a short Chinese word with blanks, or set it upright with one character in each line."""
    rows = [rest]
    while (rows == [''] or rows[-1].rstrip().endswith('+')) and i+len(rows) < len(lines) and lines[i+len(rows)].lstrip()[:1] in ("'", '#'):
        rows.append(lines[i+len(rows)])
    text = re.sub(rf'(?<={_HAN})\s+(?={_HAN})', '', '\n'.join(_strings(rows, 0, rest)[0]))
    return re.sub(r'\s*\n\s*', ' ', text), i+len(rows)-1


def captions(lines):
    """Every component with a caption: the text, its first and last row, and the rows of the other properties. Rows count from 1.
    A caption says nothing about the parent, a child or a neighbour. Neither does the caption of a column or another item."""
    stack, n = [], 0
    while n < len(lines):
        n += 1
        row = lines[n-1].strip()
        if row.lower() in ('end', 'end>'):
            own = stack.pop() if stack else None
            if own and own[0]:
                yield (*own[0], own[1])
        elif _OPEN.match(row):
            stack.append([None, []])
        elif _ITEM.fullmatch(row):
            stack.append(None)
        elif stack and stack[-1]:
            found = _CAPTION.match(row)
            if found:
                text, last = _title(lines, n-1, found[1])
                stack[-1][0] = (text, n, last+1) if text else None
                n = last+1
            else:
                stack[-1][1].append(n)


def _words(text):
    """Blanks between two Chinese characters, at the ends and behind another one do not count."""
    return re.sub(r'\s+', ' ', re.sub(rf'(?<={_HAN})\s+(?={_HAN})', '', text)).strip()


def _screen(text):
    return _words(re.sub('&(&?)', r'\1', text))


def _loose(text):
    """Without case, width, blanks, and dots or a colon at the end. Two numbers stay apart."""
    text = unicodedata.normalize('NFKC', text).casefold()
    return re.sub(r'(?<!\d)\s+|\s+(?!\d)', '', text).rstrip('.: ')


def asks(question):
    """A function that tells how well a caption answers: 2 says exactly this, 1 says it with other details, 0 something else.

    Exactly this is the text in the form or on the screen, with or without a shortcut letter in brackets: 查詢(&Q).
    Every detail of the question counts. Who asks for 機台(1), 版本1.0 or R&D does not mean 機台(2), 版本10 or R.
    A caption may say more: 查詢(F3) and 刪除... are other buttons than 查詢 and 刪除, but worth a look."""
    typed, key = _words(question), _loose(question)

    @lru_cache(None)
    def answer(caption):
        plain = _SHORTCUT.sub('', caption)
        if typed and typed in (_words(caption), _screen(caption), _screen(plain)):
            return 2
        near = {_loose(x) for x in (caption, _screen(plain), _screen(_LETTER.sub('', caption)))}
        return int(bool(key) and (key in near or key in {_loose(_ASIDE.sub('', x)) for x in near}))
    return answer


class Forms:
    """All forms of a snapshot, by class, by variable and beside their units."""
    def __init__(self, lines, engine, is_sql):
        self.engine = engine
        self.classes, self.names = defaultdict(list), defaultdict(list)
        self.units = {p[:-4].casefold(): p for p in lines if p.lower().endswith('.pas')}
        self.lines = lines
        self.all = []
        self.known = set()          # component names worth a lookup
        for path in sorted(lines):
            if path.lower().endswith('.dfm') and lines[path]:
                form = read(path, lines[path], is_sql)
                if form:
                    self.all.append(form)
                    self.classes[form.cls].append(form)
                    self.names[form.name].append(form)
                    self.known.update(n.rpartition('.')[2] for n in form.parts)

    @staticmethod
    def nearest(found, path):
        """The file beside the unit, else the one that shares most folders with it. Two equal ones give none."""
        if len(found) > 1:
            stem = path[:-4].casefold()
            parts = stem.split('/')[:-1]

            def shared(form):
                n, there = 0, form.stem.split('/')[:-1]
                for a, b in zip(parts, there):
                    if a != b:
                        break
                    n += 1
                return n, parts == there
            best = max(shared(f) for f in found)
            found = [f for f in found if f.stem == stem] or [f for f in found if shared(f) == best]
        return found[0] if len(found) == 1 else None

    def of(self, path, cls):
        return self.nearest(self.classes.get(cls, ()), path)

    def parent(self, form):
        """TfrmLot = class(TfrmBase): the form that an inherited form starts from."""
        if form.base is None:
            form.base = False
            unit = self.units.get(form.stem)
            if form.kind == 'inherited' and unit:
                m = re.search(r'(?i)\b'+re.escape(form.cls)+r'\s*=\s*class\s*\(\s*(\w+)', '\n'.join(self.lines[unit]))
                found = self.of(form.path, m[1].casefold()) if m else None
                form.base = found if found is not form and found else False
        return form.base or None

    def part(self, form, name, depth=0):
        """A component with the values it inherits."""
        if depth > MAX_LINKS:
            return None
        own, up, base = form.parts.get(name), self.parent(form), None
        if up:
            base = self.part(up, name, depth+1)
            base = base.seen_from(form) if base else None
        head, _, rest = name.partition('.')
        if base is None and rest:
            frame = form.parts.get(head)
            inner = self.of(form.path, frame.cls) if frame and frame.kind == 'inline' else None
            base = self.part(inner, rest, depth+1) if inner and inner is not form else None
        return own.over(base) if own else base

    def variable(self, method, name, local):
        """The form behind a variable such as DM. Its type decides, then the name of the form itself."""
        info = method.info
        if info:
            exports = self.engine.exports
            cls = info.types.get(name) or next((exports[u][name] for u in sorted(info.imports) if name in exports.get(u, ())), None)
            if cls and cls in self.classes:
                return self.of(method.path, cls)
        return None if local else self.nearest(self.names.get(name, ()), method.path)

    def inside(self, form, names, depth=0):
        """The component that a path below a form means. DataSet and DataSource lead to another one."""
        for n in range(min(len(names), 3), 0, -1):
            part = self.part(form, '.'.join(names[:n]))
            if part is None:
                continue
            if n == len(names):
                return part
            if names[n] in ('dataset', 'datasource') and names[n] in part.refs and depth < MAX_LINKS:
                target = self.refer(form, part.refs[names[n]])
                return self.inside(target[0], target[1]+names[n+1:], depth+1) if target else None
        return None

    def refer(self, form, value):
        """A component named by a property: qryLot or dmLot.qryLot."""
        names = value.casefold().split('.')
        if len(names) > 1 and names[0] not in form.parts:
            other = self.nearest(self.names.get(names[0], ()), form.path)
            return (other, names[1:]) if other else None
        return form, names

    def find(self, method, name, locals_):
        """The component that a dotted name in a method means, or None."""
        names = name.split('.')
        local = names[0] in locals_
        if not local:
            own = self.of(method.path, method.name.rpartition('.')[0].casefold())
            part = self.inside(own, names) if own else None
            if part:
                return part
        for skip in (0, 1):         # DM.qryLot, uDM.DM.qryLot
            if len(names) > skip+1:
                form = self.variable(method, names[skip], local and not skip)
                part = self.inside(form, names[skip+1:]) if form else None
                if part:
                    return part
        return None

    def source(self, part, depth=0):
        """The component whose SQL is sent. A client dataset asks its provider, and that asks a query."""
        if part is None or depth > MAX_LINKS:
            return None
        if any(t.group == 'open' for t in part.texts.values()) or part.names:
            return part
        for name in ('providername', 'dataset'):
            if name in part.refs:
                target = self.refer(part.form, part.refs[name])
                found = self.inside(*target) if target else None
                if found is not None and found.name != part.name:
                    return self.source(found, depth+1) or part
        return part

    def saves(self, part):
        """Statements that run when a row is saved, also those of an update component."""
        found = [t for t in part.texts.values() if t.group in SAVES]
        if 'updateobject' in part.refs:
            target = self.refer(part.form, part.refs['updateobject'])
            other = self.inside(*target) if target else None
            found += [t for t in other.texts.values() if t.group != 'shown'] if other else []
        return found

    @staticmethod
    def opens(part):
        """(kind, text) for what opening the component sends: 'sql', 'table' or 'procedure'."""
        kind = part.refs.get('commandtype', '').lower()
        found = []
        for t in part.texts.values():
            if t.group == 'open':
                role = 'sql'
                if t.property.lower() == 'commandtext' and 'table' in kind:
                    role = 'table'
                elif t.property.lower() == 'commandtext' and 'proc' in kind:
                    role = 'procedure'
                found.append((role, t))
        names = part.names
        if 'tablename' in names and not found and not _MEMORY.search(part.cls):
            found.append(('table', names['tablename']))
        for name in ('storedprocname', 'procedurename'):
            if name in names:
                found.append(('procedure', names[name]))
        return found

    @staticmethod
    def routine(part, text):
        """The name of a stored routine. Its package can stand in a property of its own."""
        package = part.names.get('packagename')
        return package.value+'.'+text.value.strip() if package and '.' not in text.value else text.value

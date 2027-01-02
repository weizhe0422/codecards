"""Conservative PL/SQL source extraction. No database, SQL execution or imports outside stdlib.

This is a token scanner for packages, type bodies, stored routines, triggers and
views, not a compiler. A lexical reference does not establish a runtime call or write.
A routine that cannot be read is reported and skipped. It never hides its neighbours.
"""
from collections import Counter, defaultdict
from pathlib import Path
import re
from typing import NamedTuple

_EXT = {'.sql', '.pls', '.plb', '.pck', '.pkb', '.pks', '.prc', '.fnc',
        '.trg', '.spc', '.bdy', '.ddl', '.plsql'}
# Table and column names may be Chinese, also with user-defined characters, see source_bytes.py.
FIRST, LATER = r'(?:[^\W\d_]|[\ue000-\uf848])', r'[\w$#\ue000-\uf848]'
_ID = re.compile(FIRST+LATER+r'*\Z')
# No part of a name and no blank either: U+FFFD, controls, and what nobody sees, such as a zero-width space from a web page.
# A word with one of them stays one word, and is no name. What is left of it would be another table.
# \x01 to \x05 are marks of the analysis itself.
ODD = r'\ufffd\x06-\x08\x0e-\x1f\x7f-\x84\x86-\x9f\xad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff'
_REST = r'[\w$#\ue000-\uf848\ufffd]'
_LEX = re.compile(
    r"""\s+|--[^\r\n]*|/\*.*?(?:\*/|\Z)|N?Q'[^\s]|N?'(?:''|[^'])*'|"""
    rf'''"(?:""|[^"])*"|(?:[^\W\d_]|[\ue000-\uf848\ufffd]){_REST}*(?:[{ODD}]+(?=[ \t\r\n]*[.@]|{_REST}){_REST}*)*|[0-9]+|:=|=>|<>|!=|>=|<=|\|\||.''',
    re.I | re.S)
_ROUTINE = {'PROCEDURE', 'FUNCTION'}
_ROUTINE_KINDS = ('procedure', 'function')
MAX_CALLS = 4               # routines of one file that change a text for each other, one after the other


class Token(NamedTuple):
    raw: str
    key: str
    line: int
    last: int


def _tokens(source):
    i, line = 0, 1
    while i < len(source):
        m = _LEX.match(source, i)
        raw, j = m.group(), m.end()
        if re.fullmatch(r"N?Q'[^\s]", raw, re.I):
            close = {'[': ']', '(': ')', '<': '>', '{': '}'}.get(raw[-1], raw[-1])
            stop = source.find(close + "'", j)
            if stop < 0:
                raise ValueError(line)
            j = stop + 2
            raw = source[i:j]
        if raw in ("'", '"') or (raw.startswith('/*') and not raw.endswith('*/')):
            raise ValueError(line)
        last = line + raw.count('\n')
        if not (raw.isspace() or raw.startswith(('--', '/*'))):
            yield Token(raw, raw.upper(), line, last)
        i, line = j, last


_PLUS = re.compile(r'(?im)^[ \t]*(?:PROMPT|REM(?:ARK)?)\b[^\n]*')
# A name before "(" that is never a call to a stored routine.
_NOT_CALL = set("""ACCESSIBLE ALL AND ANY AS BEGIN BETWEEN BY CASE CLOSE COLLECT COMMIT CONTINUE CURSOR DECLARE DEFAULT
 DELETE DISTINCT ELSE ELSIF END EXECUTE EXISTS EXIT FETCH FOR FORALL FROM GOTO GROUP HAVING IF IMMEDIATE IN INSERT INTO
 IS JOIN LIKE LOCK LOOP MERGE NOT NULL OF ON OPEN OR ORDER OVER PARTITION PIPE PRAGMA PRIOR PROCEDURE FUNCTION RAISE
 RAISE_APPLICATION_ERROR RECORD RETURN RETURNING ROLLBACK SAVEPOINT SELECT SET SOME TABLE THEN TYPE UNION UPDATE USING VALUES WHEN WHERE WHILE WITH
""".split())
_VENDOR = re.compile(r'(?:DBMS_|UTL_|OWA|HTP\Z|HTF\Z|SYS\Z|STANDARD\Z|CTX_|SDO_|APEX_|XMLTYPE\Z|XMLDOM\Z)')
_MEMBER = {'COUNT', 'EXISTS', 'FIRST', 'LAST', 'NEXT', 'PRIOR', 'DELETE', 'EXTEND', 'TRIM', 'LIMIT'}


def _part(key):
    """One identifier. Quoted names keep their quotes only when they need them."""
    if _ID.fullmatch(key):
        return key
    if len(key) > 2 and key[0] == key[-1] == '"' and '"' not in key[1:-1] and not re.search(rf'[\s{ODD}]', key):
        return key[1:-1] if _ID.fullmatch(key[1:-1]) else key
    return ''


def _name(keys, i):
    """Read a dotted identifier. Return (name, first unconsumed index)."""
    first = _part(keys[i]) if i < len(keys) else ''
    if not first:
        return '', i
    parts, j = [first], i + 1
    while j + 1 < len(keys) and keys[j] == '.' and _part(keys[j + 1]):
        parts.append(_part(keys[j + 1]))
        j += 2
    return '.'.join(parts), j


def _plain(tokens):
    """Take out $IF .. $THEN, $ELSE and $END. The marks tell which tokens they stand in front of."""
    out, marks, waiting, i = [], {}, [], 0
    while i < len(tokens):
        after = tokens[i+1].key if tokens[i].raw == '$' and i + 1 < len(tokens) else ''
        if after in ('IF', 'ELSIF', 'ERROR'):
            stop = 'END' if after == 'ERROR' else 'THEN'
            j = i + 2
            while j < len(tokens) and not (tokens[j-1].raw == '$' and tokens[j].key == stop):
                j += 1
            if j == len(tokens):        # without $THEN there is no telling where the condition ends
                i += 2
                continue
            if after != 'ERROR':
                waiting.append(('if' if after == 'IF' else 'elseif', ''.join(t.key for t in tokens[i+2:j-1])))
            i = j + 1
        elif after in ('ELSE', 'END'):
            waiting.append(('else' if after == 'ELSE' else 'endif', ''))
            i += 2
        else:
            if waiting:
                marks[id(tokens[i])], waiting = waiting, []
            out.append(tokens[i])
            i += 1
    return out, marks


def _versions(own, marks, read):
    """Read a routine once for every combination of $IF. What several of them show is reported once."""
    import query6
    versions, whole = query6.builds(own, marks)
    parts, texts, merged = [read(tokens) for tokens in versions], defaultdict(dict), {}
    for row in (row for part in parts for row in part['queries'] if row['target'] == 'DYNAMIC'):
        texts[row['line']][row['sql']] = None
    kept = {(line, sql) for line, found in texts.items() for sql in query6.complete(list(found))}
    for part in parts:
        # The build in which no $IF has chosen a table cannot run.
        lost = [row for row in part['queries'] if row['target'] == 'DYNAMIC' and (row['line'], row['sql']) not in kept]
        notes = {(row['line'], reason) for row in lost for reason in row['reasons']}
        part['queries'] = [row for row in part['queries'] if row not in lost]
        part['gaps'] = [x for x in part['gaps'] if (x['start'], x['reason']) not in notes]
        for row in part['queries']:
            if row['target'] == 'DYNAMIC' and len(texts[row['line']]) > 1 and not {query6.BRANCH, query6.OTHER_PATH, query6.TOO_MANY} & set(row['reasons']):
                row['reasons'].append(query6.BRANCH)
                part['gaps'].append(dict(path=row['file'], src=row['method'], start=row['line'], end=row['line'], reason=query6.BRANCH))
    for key in parts[0]:
        have, merged[key] = Counter(), []
        for part in parts:
            mine = Counter()
            for row in part[key]:
                text = repr(row)
                mine[text] += 1
                if mine[text] > have[text]:
                    have[text] += 1
                    merged[key].append(row)
    if not whole and texts:
        first = merged['queries'][0]
        merged['gaps'].append(dict(path=first['file'], src=first['method'], start=own[0].line, end=own[0].line, reason=query6.TOO_MANY))
    return merged


def _header(k, i):
    """Index of the IS or AS that opens an implementation. None for a declaration."""
    depth = 0
    while i < len(k):
        if k[i] == '(':
            depth += 1
        elif k[i] == ')':
            depth -= 1
        elif not depth and k[i] == ';':
            return None, i
        elif not depth and (k[i] == 'IS' or k[i] == 'AS' and not (
                k[i-2:i+2] == ['RETURN', 'SELF', 'AS', 'RESULT'])):
            return i, i
        i += 1
    return None, i


def _nested(k, i):
    return (k[i] in _ROUTINE and k[i-1] in (';', 'IS', 'AS', 'DECLARE') and
            bool(_name(k, i+1)[0]))


def _body(k, pos, routine):
    """Match one declaration part and its BEGIN .. END. Nested routines go to routine()."""
    while pos < len(k) and k[pos] != 'BEGIN':
        if _nested(k, pos):
            pos = routine(pos)
            continue
        if k[pos] == 'END' and k[pos-1] == ';':
            break
        pos += 1
    stack = []
    while pos < len(k):
        key = k[pos]
        if k[pos-1] in ('.', '%', ':'):
            pass
        elif key in ('BEGIN', 'CASE', 'IF', 'LOOP'):
            stack.append(key)
        elif key == 'END' and stack:
            top = stack.pop()
            if k[pos+1:pos+2] and k[pos+1] in ('IF', 'LOOP', 'CASE'):
                pos += 1
                if top != k[pos]:
                    break
            elif top in ('IF', 'LOOP'):
                break
            if not stack:
                pos = _name(k, pos+1)[1]
                if k[pos:pos+1] == [';']:
                    return pos
                break
        elif _nested(k, pos):
            pos = routine(pos)
            continue
        pos += 1
    raise ValueError('無法確認 BEGIN / END 邊界，未擷取此程序。')


def _bounds(k, pos):
    """Body and last index of a routine that has no nested routine."""
    def nested(_):
        raise ValueError('含巢狀子程序，請以完整語法分析器核對。')
    body, pos = _header(k, pos)
    return (None, pos) if body is None else (body, _body(k, body+1, nested))


def _declared(k):
    """Variables, parameters, cursors and loop records. They are not packages."""
    names = set()
    for i, key in enumerate(k):
        if _ID.fullmatch(key) and (k[i-1:i] and k[i-1] in ('(', ',', ';', 'IS', 'AS', 'DECLARE', 'FOR', 'CURSOR', 'TYPE')):
            after = k[i+1] if i + 1 < len(k) else ''
            if k[i-1] in ('FOR', 'CURSOR', 'TYPE') or _part(after) and after not in ('IS', 'AS', 'AND', 'OR'):
                names.add(key)
    return names


def _writers(bodies):
    """Routines of one file that can change a text of their caller: {name: (OUT parameters, variables that are not their own, what becomes of them)}."""
    found, uses = {}, {}
    for tokens, src in bodies:
        k = [t.key for t in tokens]
        name, i = src.rpartition('.')[2], _name(k, 1)[1]
        takes, others, _ = found.setdefault(name, ({}, set(), {}))
        own, position, depth = _declared(k), 0, 0
        while i < len(k) and k[i:i+1] != [';'] and (depth or k[i] in ('(', ',')):       # (A VARCHAR2, B IN OUT CLOB)
            depth += (k[i] == '(') - (k[i] == ')')
            position += depth == 1 and k[i] == ','
            if depth == 1 and k[i] in ('(', ',') and 'OUT' in k[i+2:i+4]:
                takes.update({position: k[i+1], k[i+1]: k[i+1]})
            i += 1
        others.update(k[j-1] for j in range(2, len(k)) if k[j] == ':=' and _part(k[j-1]) and k[j-2] != '.' and k[j-1] not in own)
        others.update(k[j+1] for j in range(len(k)-1) if k[j] == 'INTO' and _part(k[j+1]) and k[j+2:j+3] != ['('] and k[j+1] not in own)
        uses.setdefault(name, []).append((set(k), own))
    changed = True
    while changed:      # a routine also changes what the routines that it calls change
        changed = False
        for name, parts in uses.items():
            more = {v for used, own in parts for x in used & found.keys() if x != name for v in found[x][1]-own}-found[name][1]
            found[name][1].update(more)
            changed = changed or bool(more)
    return {name: value for name, value in found.items() if value[0] or value[1]}


def _makes(bodies, writers, cursors, known):
    """Read what these routines leave in the variables of their caller. Those that call another one are read again after it."""
    import query6
    keys = [{t.key for t in tokens} for tokens, _ in bodies]
    if not any(k & {'IMMEDIATE', 'DBMS_SQL', 'OPEN'} for k in keys):
        return writers          # no text of this file is ever run
    ends, news = {}, set(writers)
    for turn in range(MAX_CALLS):
        for n, (tokens, src) in enumerate(bodies):
            name = src.rpartition('.')[2]
            if name in writers and (not turn or keys[n] & news-{name}):
                takes, others, _ = writers[name]
                k = [t.key for t in tokens]
                fresh = {k[i] for i in range(1, len(k)-1) if k[i+1] == 'OUT' and k[i-1] in ('(', ',')}      # OUT starts without a value, IN OUT with one
                given = {x: [''] if x in fresh and x in takes else [query6.held(x)] for x in {*others, *takes.values()}}
                left = query6.statements(tokens, src, '', dict(edges=[], gaps=[], queries=[]), None, cursors, writers, given, known)
                ends[n] = {x: left[x] for x in given if x in left}
        made = {name: {} for name in writers}
        for n, found in ends.items():       # several routines can share a name
            mine = made[bodies[n][1].rpartition('.')[2]]
            mine.update((x, query6.unique(mine.get(x, [])+value)) for x, value in found.items())
        news = {name for name in writers if made[name] != writers[name][2]}
        if not news:
            break
        writers = {name: (takes, others, made[name]) for name, (takes, others, _) in writers.items()}
    return writers


def _effects(tokens, src, path, out, calls, cursors=None, writers=None, known=frozenset()):
    k = [t.key for t in tokens]

    def at(a, b):
        return dict(src=src, path=path, start=tokens[a].line, end=tokens[b].last)

    def gap(a, b, reason):
        out['gaps'].append(dict(**at(a, b), reason=reason))

    import query6
    aliases = query6.statements(tokens,src,path,out,calls,cursors,writers,known=known) | _declared(k)
    first=guards=0
    handled_errors=set()
    seen=set()
    for i,key in enumerate(k):
        prev=k[i-1] if i else ''
        if key==';':
            first=i+1
            continue
        if key == 'IF' and prev == 'END':
            guards -= 1
        if key == 'RAISE_APPLICATION_ERROR' and i not in handled_errors:
            if k[i+1:i+3]==['(','-'] and i+3<len(k) and k[i+3].isdigit() and k[i+4:i+5]==[','] and i+5<len(k) and query6.quoted(tokens[i+5].raw)!=None:
                out['rules'].append(dict(**at(i,i+5),condition=None,code='-'+k[i+3],message=query6.quoted(tokens[i+5].raw)))
            else:gap(i,i,'例外參數待確認')
        if key == 'IF' and prev != 'END':
            guards += 1
            then = i+1
            while then < len(k) and k[then] not in ('THEN', ';'):
                then += 1
            j = then+1
            if k[j:j+2] == ['RAISE_APPLICATION_ERROR','('] and then > i+1:
                handled_errors.add(j)
                if guards > 1:
                    gap(i, j, '巢狀 IF 的外層條件需另行核對，未將內層判斷當作完整條件。')
                elif (j + 7 < len(k) and k[j+2] == '-' and k[j+3].isdigit() and k[j+4] == ',' and
                        re.fullmatch(r"'(?:''|[^'])*'", k[j+5]) and k[j+6:j+8] == [')',';']):
                    condition = _format(tokens[i+1:then])
                    out['rules'].append(dict(**at(i, j+7), condition=condition,
                        code='-'+k[j+3], message=tokens[j+5].raw[1:-1].replace("''", "'")))
                else:
                    gap(i, j, '例外代碼或訊息不是簡單常值，請核對。')
        if not _part(key) or prev in ('.', '%', ':', 'PROCEDURE', 'FUNCTION', 'CURSOR', 'TYPE', 'INTO', 'END', 'GOTO', 'SAVEPOINT'):
            continue
        dst, end = _name(k, i)
        after = k[end] if end < len(k) else ''
        if dst == 'DBMS_SQL.PARSE' or key in _NOT_CALL:
            continue
        if (i == first or prev in ('BEGIN','THEN','ELSE','LOOP')) and after in ('(', ';'):
            calls.append(dict(**at(i, end-1), kind='CALLS', dst=dst))
        elif after == '(' and k[end+1:end+3] != ['+', ')'] or '.' in dst and after not in (':', '%', '('):
            # Inside an expression. Kept only when the target is known, or when
            # the prefix cannot be a variable, a table alias or a collection.
            owner, _, member = dst.rpartition('.')
            foreign = bool(after == '(' and owner and member not in _MEMBER and
                           dst.split('.')[0] not in aliases and not _VENDOR.match(dst))
            if (dst, tokens[i].line) not in seen:
                seen.add((dst, tokens[i].line))
                calls.append(dict(**at(i, end-1), kind='CALLS', dst=dst, inline=True, foreign=foreign))


def _format(tokens):
    result = ''
    prev = ''
    for token in tokens:
        if result and prev not in ('.', '(') and token.key not in ('.', ')', ','):
            result += ' '
        result += token.raw
        prev = token.key
    return result


def _unit(tokens, path, out, calls):
    plain, marks = _plain(tokens)
    tokens = plain or tokens
    k = [t.key for t in tokens]
    package = owner = ''
    cursors, bodies = {}, []        # every routine, read as soon as all of them are known

    def gap(a, b, reason, src=''):
        out['gaps'].append(dict(src=src, path=path, start=tokens[a].line,
                                end=tokens[b].last, reason=reason))

    def symbol(name, kind, a, b):
        # A schema prefix belongs to the definition. Callers usually omit it.
        alias = {'alias': name[len(owner)+1:]} if owner else {}
        out['symbols'].append(dict(name=name, kind=kind, path=path, start=tokens[a].line,
                                   end=tokens[b].last, **alias))

    def routine(start, scope):
        """Record one implementation and its nested ones. Return the next index."""
        name, pos = _name(k, start+1)
        src = scope + '.' + name if scope else name
        body, pos = _header(k, pos)
        if body is None:
            return pos + 1
        inner = []

        def child(i):
            stop = routine(i, src)
            inner.append((i, stop))
            return stop

        if k[body+1:body+2] and k[body+1] in ('LANGUAGE', 'EXTERNAL'):
            end = k.index(';', body) if ';' in k[body:] else len(k)-1
        else:
            end = _body(k, body+1, child)
        symbol(src, k[start].lower(), start, end)
        own, last = [], start
        for a, b in inner:
            own += tokens[last:a]
            last = b
        bodies.append((own + tokens[last:end+1], src))
        return end + 1

    def read():
        known = frozenset(_declared(k))
        writers = _makes(bodies, _writers(bodies), cursors, known)
        for own, src in bodies:
            inside = [(i, *mark) for i, t in enumerate(own) for mark in marks.get(id(t), ()) if i] if marks else ()
            if not inside:
                _effects(own, src, path, out, calls, cursors, writers, known)
                continue

            def once(version):
                found = dict(edges=[], gaps=[], rules=[], queries=[], calls=[])
                _effects(version, src, path, found, found['calls'], cursors, writers, known)
                return found
            for key, rows in _versions(own, inside, once).items():
                (calls if key == 'calls' else out[key]).extend(rows)

    i = 0
    while i < len(k) and k[i] not in _ROUTINE | {'PACKAGE', 'TRIGGER', 'TYPE', 'VIEW'}:
        i += 1
    kind = k[i] if i < len(k) else ''
    if kind == 'PACKAGE' and k[i+1:i+2] != ['BODY']:
        # The implementation may follow its specification in the same script.
        i = next((j for j in range(i+1, len(k)-1) if k[j:j+2] == ['PACKAGE', 'BODY']), -1)
        if i < 0:
            return
    if kind == 'VIEW':
        name, pos = _name(k, i+1)
        start = next((j for j in range(pos, len(k)-1) if k[j] == 'AS' and k[j+1] in ('SELECT', 'WITH', '(')), 0)
        end = next((j for j in range(start, len(k)) if k[j] == ';'), len(k)-1)
        if not name or not start:
            gap(0, -1, '檢視表的查詢無法辨識。')
            return
        symbol(name, 'view', 0, end)
        _effects(tokens[start+1:end+1], name, path, out, calls)
        return
    if kind == 'TRIGGER':
        name, pos = _name(k, i+1)
        start = next((j for j in range(pos, len(k)) if k[j] in ('DECLARE', 'BEGIN', 'CALL', 'COMPOUND')), 0)
        on = next((j for j in range(pos, start) if k[j] == 'ON'), 0)
        if not name or not start or not on:
            gap(0, -1, '觸發器的觸發條件或本體無法辨識。')
            return
        inner = []

        def child(j):
            stop = routine(j, name)
            inner.append((j, stop))
            return stop

        try:
            end = len(k)-1 if k[start] in ('CALL', 'COMPOUND') else _body(k, start, child)
        except ValueError as exc:
            gap(i, -1, str(exc), name)
            return read()
        symbol(name, 'trigger', i, end)
        table = _name(k, on+1)[0]
        if table not in ('', 'SCHEMA', 'DATABASE', 'NESTED', 'PLUGGABLE'):
            # The body receives :NEW and :OLD from this table.
            out['edges'].append(dict(src=name, path=path, start=tokens[on].line, end=tokens[on+1].last,
                                     kind='READS', dst=table, resolution='candidate'))
        own, last = [], start + (k[start] == 'CALL')
        for a, b in inner:
            own += tokens[last:a]
            last = b
        bodies.append((own + tokens[last:end+1], name))
        return read()
    if not kind or kind == 'TYPE' and k[i+1:i+2] != ['BODY']:
        gap(0, -1, '此檔段未辨識為獨立程序、函式或套件本體。')
        return
    if kind in ('PACKAGE', 'TYPE'):
        package, i = _name(k, i+2)
        if not package:
            gap(0, -1, '套件名稱無法辨識。')
            return
        if k[i:i+1] == ['WRAPPED']:
            gap(0, -1, '原始碼已加密（wrapped），無法解析。', package)
            return
        owner = package.rpartition('.')[0]
    last, failed = i, False
    while i < len(k):
        if k[i] not in _ROUTINE or i and k[i-1] in ('.', '%', ':'):
            i += 1
            continue
        if not _name(k, i+1)[0]:
            gap(i, i, '名稱無法辨識，略過此程序。')
            i += 1
            continue
        if package:
            cursors.update(_cursors(tokens[last:i]))
        else:
            owner = _name(k, i+1)[0].rpartition('.')[0]
        mark = {key: len(value) for key, value in out.items()}, len(bodies)
        try:
            i = last = routine(i, package)
            failed = False
        except ValueError as exc:
            # Discard partial facts, report this routine and carry on with the next one.
            for key, size in mark[0].items():
                del out[key][size:]
            del bodies[mark[1]:]
            name = _name(k, i+1)[0]
            gap(i, i, str(exc), package + '.' + name if package else name)
            i += 1
            last, failed = i, True
    if package and not failed:
        # Statements that run once when the package is loaded.
        rest = tokens[last:]
        begin = next((j for j, t in enumerate(rest) if t.key == 'BEGIN'), -1)
        stop = next((j for j in range(len(rest)-1, begin, -1) if rest[j].key == 'END'), -1)
        if begin >= 0 and stop > begin:
            symbol(package + '.$init', 'procedure', len(tokens)-len(rest)+begin, len(tokens)-len(rest)+stop)
            bodies.append((rest[begin:stop], package + '.$init'))
    read()


def _cursors(tokens):
    """Queries declared outside a routine. Each user of the cursor reads its tables."""
    found = {}
    for i, t in enumerate(tokens):
        if t.key == 'CURSOR' and i + 1 < len(tokens) and _ID.fullmatch(tokens[i+1].key):
            end = next((j for j in range(i, len(tokens)) if tokens[j].key == ';'), len(tokens))
            start = next((j for j in range(i+2, end) if tokens[j].key in ('SELECT', 'WITH')), end)
            if start < end:
                found[tokens[i+1].key] = tokens[start:end]
    return found


def _read(content, path, out):
    """Tokens of one file. A string that never ends costs only its own block."""
    # An apostrophe in a SQL*Plus PROMPT or REM line is not a string.
    for text in (content, _PLUS.sub('', content)):
        try:
            return list(_tokens(text))
        except ValueError:
            pass
    tokens, line = [], 0
    for block in re.split(r'(?m)^(?=[ \t]*/[ \t]*$)', text):
        try:
            tokens += [t._replace(line=t.line+line, last=t.last+line) for t in list(_tokens(block))]
        except ValueError as exc:
            out['gaps'].append(dict(src='', path=path, start=exc.args[0]+line, end=exc.args[0]+line,
                                    reason='字串或註解未結束，略過這一段。'))
        line += block.count('\n')
    return tokens


def extract(files: dict[str, str]) -> dict:
    out = dict(symbols=[], edges=[], gaps=[], rules=[], queries=[])
    calls = []
    for path, content in sorted(files.items()):
        if Path(path).suffix.lower() not in _EXT:
            continue
        content = content.replace('\r\n', '\n').replace('\r','\n')
        lines = content.split('\n')
        tokens = _read(content, path, out)
        unit = []
        for tok in tokens:
            delim = tok.key == '/' and lines[tok.line-1].strip() == '/'
            if (delim or tok.key == 'CREATE') and unit:
                _unit(unit, path, out, calls)
                unit = []
            if not delim:
                unit.append(tok)
        if unit:
            _unit(unit, path, out, calls)
    routines = [s for s in out['symbols'] if s['kind'] in _ROUTINE_KINDS]
    names = Counter(s['name'] for s in routines)
    short = Counter(s['alias'] for s in routines if s.get('alias'))
    full = {s['alias']: s['name'] for s in routines if s.get('alias')}

    def resolve(call):
        """Nearest enclosing scope first, then the schema. Return (name, certain)."""
        scope, dst = call['src'], call['dst']
        while scope:
            if names[scope + '.' + dst]:
                return scope + '.' + dst, True
            scope = scope.rpartition('.')[0]
        if names[dst]:
            return dst, True
        if short[dst] == 1:
            return full[dst], True
        tail = dst.partition('.')[2]    # the caller names a schema, the definition does not
        if names[tail]:
            return tail, False
        return '', False

    for call in calls:
        inline, foreign, weak = (call.pop(key, False) for key in ('inline', 'foreign', 'weak'))
        target, certain = resolve(call)
        if inline and target == call['src']:
            continue
        if target and names[target] == 1:
            out['edges'].append(dict(call, dst=target, **({} if certain and not weak else {'weak': True})))
        elif not inline or foreign or target:
            out.setdefault('external',[]).append(call)
            gap = {k: call[k] for k in ('src','path','start','end')}
            gap['reason'] = '找不到唯一的呼叫目標 ' + call['dst'] + '，請核對多載及外部相依。'
            out['gaps'].append(gap)
    return out

"""Conservative PL/SQL source extraction. No database, SQL execution or imports outside stdlib.

This is a small token scanner for ordinary unquoted packages and stored routines,
not a compiler. A lexical reference does not establish a runtime call or write.
"""
from collections import Counter
from pathlib import Path
import re
from typing import NamedTuple

_EXT = {'.sql', '.pls', '.plb', '.pck', '.pkb', '.pks', '.prc', '.fnc',
        '.trg', '.spc', '.bdy', '.ddl', '.plsql'}
_ID = re.compile(r'[A-Z][A-Z0-9_$#]*\Z')
_LEX = re.compile(
    r"""\s+|--[^\r\n]*|/\*.*?(?:\*/|\Z)|N?Q'[^\s]|N?'(?:''|[^'])*'|"""
    r'''"(?:""|[^"])*"|[A-Z][A-Z0-9_$#]*|[0-9]+|:=|=>|<>|!=|>=|<=|\|\||.''',
    re.I | re.S | re.ASCII)
_ROUTINE = {'PROCEDURE', 'FUNCTION'}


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


def _name(keys, i):
    """Read an unquoted dotted identifier. Return (name, first unconsumed index)."""
    if i >= len(keys) or not _ID.fullmatch(keys[i]):
        return '', i
    j = i + 1
    while j + 1 < len(keys) and keys[j] == '.' and _ID.fullmatch(keys[j + 1]):
        j += 2
    return ''.join(keys[i:j]), j


def _bounds(k, pos):
    """Find routine BEGIN and terminating semicolon, respecting IF/LOOP/CASE."""
    while pos < len(k) and k[pos] not in ('IS', 'AS', ';'):
        pos += 1
    if pos >= len(k) or k[pos] == ';':  # forward declaration
        return None, pos
    while pos < len(k) and k[pos] != 'BEGIN':
        if k[pos] in _ROUTINE:
            raise ValueError('含巢狀子程序，請以完整語法分析器核對。')
        pos += 1
    start = pos
    stack = []
    while pos < len(k):
        key = k[pos]
        if key in ('BEGIN', 'CASE', 'IF', 'LOOP'):
            stack.append(key)
        elif key == 'END':
            top = stack.pop()
            if pos + 1 < len(k) and k[pos + 1] in ('IF', 'LOOP', 'CASE'):
                pos += 1
                if top != k[pos]:
                    break
            if not stack:
                pos += 1
                if pos < len(k) and _ID.fullmatch(k[pos]):
                    pos += 1
                if pos < len(k) and k[pos] == ';':
                    return start, pos
                break
        elif key in _ROUTINE:
            break
        pos += 1
    raise ValueError('無法確認 BEGIN / END 邊界，未擷取此程序。')


def _effects(tokens, src, path, out, calls):
    k = [t.key for t in tokens]

    def at(a, b):
        return dict(src=src, path=path, start=tokens[a].line, end=tokens[b].last)

    def gap(a, b, reason):
        out['gaps'].append(dict(**at(a, b), reason=reason))

    def target(a, i, action):
        name, end = _name(k, i)
        if not name or k[end:end+1] in (['@'], ['.']) or (
                action == 'READS' and k[end:end+1] == ['(']):
            gap(a, max(a, end - 1), '無法確認資料來源，請核對子查詢、表函式或遠端連線。')
        else:
            out['edges'].append(dict(**at(a, end - 1), kind=action, dst=name))

    first = 0
    queries = set()
    table_lists = set()
    handled_errors = set()
    depth = 0
    guards = 0
    with_clause = False
    for i, key in enumerate(k):
        prev = k[i-1] if i else ''
        nxt = k[i+1] if i+1 < len(k) else ''
        if key == ';':
            first, depth, with_clause = i+1, 0, False
            queries.clear()
            table_lists.clear()
            continue
        if key == '(':
            depth += 1
        elif key == ')':
            queries.discard(depth)
            table_lists.discard(depth)
            depth -= 1
        if key == 'WITH' and not queries and nxt not in ('TIME', 'LOCAL'):
            with_clause = True
            gap(i, i, 'WITH 查詢的別名與來源需人工核對。')
        if key == 'SELECT':
            queries.add(depth)
        if key in {'WHERE', 'GROUP', 'ORDER', 'HAVING', 'CONNECT', 'UNION', 'MINUS', 'INTERSECT'}:
            table_lists.discard(depth)
        if key == 'IF' and prev == 'END':
            guards -= 1
        if key == 'RAISE_APPLICATION_ERROR' and i not in handled_errors:
            gap(i, i, '此例外不符合簡單 IF 規則，請人工核對完整條件。')
        if (key == 'EXECUTE' and nxt == 'IMMEDIATE') or k[i:i+3] == ['DBMS_SQL', '.', 'PARSE']:
            gap(i, i + 1, '動態 SQL 的實際語句未知，請核對同版本 TEST 執行紀錄。')
        elif key == 'OPEN' and k[i+2:i+3] == ['FOR'] and k[i+3:i+4] not in (['SELECT'], ['WITH']):
            gap(i, i+2, '游標動態 SQL 目標未知。')
        elif key == 'MERGE':
            gap(i, i, 'MERGE 的來源與各分支寫入需額外核對。')
        elif key == 'INSERT' and nxt == 'INTO':
            target(i, i+2, 'INSERTS')
        elif key == 'DELETE' and nxt == 'FROM':
            target(i, i+2, 'DELETES')
        elif key == 'UPDATE' and prev != 'FOR' and nxt not in ('OF', 'SET', ';'):
            target(i, i+1, 'UPDATES')
        elif key in ('FROM', 'JOIN') and depth in queries and not with_clause and prev != 'DELETE':
            # Match FROM at SELECT's own parenthesis depth, not TRIM(x FROM y).
            table_lists.add(depth)
            target(i, i+1, 'READS')
        elif key == ',' and depth in table_lists:
            target(i, i+1, 'READS')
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
        if (i == first or prev in ('BEGIN','THEN','ELSE','LOOP')) and _ID.fullmatch(key):
            dst, end = _name(k, i)
            if dst != 'DBMS_SQL.PARSE' and k[end:end+1] in (['('], [';']) and key not in {
                    'END','RETURN','RAISE','ROLLBACK','COMMIT','RAISE_APPLICATION_ERROR',
                    'IF','NULL','ELSE','LOOP','CASE','EXIT','CONTINUE','WHILE','BEGIN'}:
                calls.append(dict(**at(i, end-1), kind='CALLS', dst=dst))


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
    k = [t.key for t in tokens]
    package = ''
    i = 0

    def gap(a, b, reason, src=''):
        out['gaps'].append(dict(src=src, path=path, start=tokens[a].line,
                                end=tokens[b].last, reason=reason))
    while i < len(k) and k[i] not in _ROUTINE | {'PACKAGE', 'TRIGGER', 'TYPE'}:
        i += 1
    if i >= len(k) or k[i] in ('TRIGGER', 'TYPE'):
        gap(0, -1, '此檔段未辨識為獨立程序、函式或套件本體。')
        return
    if k[i] == 'PACKAGE':
        if k[i+1:i+2] != ['BODY']:  # package specification
            return
        package, i = _name(k, i+2)
        if not package:
            gap(0, -1, '套件名稱無法辨識。')
            return
    while i < len(k):
        if k[i] not in _ROUTINE:
            i += 1
            continue
        name, pos = _name(k, i+1)
        if not name:
            gap(i, -1, '名稱無法辨識，略過後續內容。')
            return
        src = package + '.' + name if package else name
        try:
            begin, end = _bounds(k, pos)
        except ValueError as exc:
            gap(i, -1, str(exc), src)
            return
        if begin is not None:
            out['symbols'].append(dict(name=src, kind=k[i].lower(), path=path,
                                       start=tokens[i].line, end=tokens[end].last))
            _effects(tokens[i:end+1], src, path, out, calls)
        i = end + 1


def extract(files: dict[str, str]) -> dict:
    out = dict(symbols=[], edges=[], gaps=[], rules=[])
    calls = []
    for path, content in sorted(files.items()):
        if Path(path).suffix.lower() not in _EXT:
            continue
        content = content.replace('\r\n', '\n').replace('\r','\n')
        lines = content.split('\n')
        try:
            tokens = list(_tokens(content))
        except ValueError as exc:
            out['gaps'].append(dict(src='', path=path, start=exc.args[0], end=exc.args[0],
                                    reason='字串或註解未結束，略過此檔。'))
            continue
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
    names = Counter(s['name'] for s in out['symbols'])
    for call in calls:
        prefix = call['src'].rpartition('.')[0]
        candidates = {call['dst']}
        if prefix and '.' not in call['dst']:
            candidates.add(prefix + '.' + call['dst'])
        hits = sorted(n for n in candidates if names[n])
        if len(hits) == 1 and names[hits[0]] == 1:
            out['edges'].append(dict(call, dst=hits[0]))
        else:
            out.setdefault('external',[]).append(call)
            gap = {k: call[k] for k in ('src','path','start','end')}
            gap['reason'] = '找不到唯一的呼叫目標 ' + call['dst'] + '，請核對多載及外部相依。'
            out['gaps'].append(gap)
    return out

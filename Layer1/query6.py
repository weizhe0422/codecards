"""Oracle statement extraction for stored routines. Values are never executed."""
import re
import oracle_sql

MAX_TEXT = 131072
MAX_VALUES = 8
HOLE = oracle_sql.UNKNOWN
_TRUNCATE = re.compile(r'\s*TRUNCATE\s+TABLE\s+((?:"?[\w$#]+"?\.)?"?[\w$#]+"?)(?=\s|;|\Z)', re.I)
_BLOCK = {'BEGIN', 'DECLARE', 'CALL'}
_SAME_TEXT = {'UPPER', 'LOWER', 'TRIM', 'LTRIM', 'RTRIM', 'TO_CLOB', 'TO_CHAR'}


def quoted(t):
    if t.startswith(("q'", "Q'")):
        return t[3:-2]
    if t.startswith(("n'", "N'")):
        t = t[1:]
    if t.startswith("'") and t.endswith("'"):
        return t[1:-1].replace("''", "'")
    return None


def unique(values):
    """Alternatives held by one variable. Unknown is itself an alternative."""
    out = list(dict.fromkeys(v if len(v) <= MAX_TEXT else HOLE for v in values))
    return out if len(out) <= MAX_VALUES else out[:MAX_VALUES-1] + [HOLE]


def merge(*envs):
    names = dict.fromkeys(name for env in envs for name in env)
    return {name: unique(v for env in envs for v in env.get(name, [HOLE])) for name in names}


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
        elif keys[:2] == ['CHR', '(']:
            values = ['\n']
        elif keys[1:2] == ['('] and keys[-1] == ')' and keys[0] in _SAME_TEXT:
            values = dynamic(next(pieces(part[2:-1], ',')), env)
        elif keys[:1] == ['('] and keys[-1] == ')':
            values = dynamic(part[1:-1], env)
        else:
            values = env.get(''.join(keys), [HOLE])
        results = unique(a+b for a in results for b in values)
    return results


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


def split(tokens):
    """Yield (marker, tokens). A compound header never swallows the statement after it."""
    keys = [t.key for t in tokens]
    i = 0
    while i < len(tokens):
        k = keys[i]
        if k in (';', 'IS', 'AS', 'BEGIN', 'DECLARE', 'EXCEPTION', 'THEN'):
            i += 1
        elif k in ('LOOP', 'ELSE'):
            yield k, []
            i += 1
        elif k == 'END':
            yield 'END '+''.join(keys[i+1:i+2]), []
            i = find(keys, i+1, ()) + 1
        elif keys[i:i+2] == ['<', '<']:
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


def statements(tokens, src, path, out, calls=None, cursors=None):
    """Record table access. Return the aliases and table names seen in static SQL."""
    env, frames, names, local, opened = {}, [], set(), set(), set()

    def block(sql, line):
        """An anonymous block held in a string. Its calls and tables are candidates."""
        import plsql
        try:
            body = list(plsql._tokens(sql))
        except ValueError:
            return []
        found, made = dict(edges=[], gaps=[], rules=[], queries=[]), []
        plsql._effects(body[body[0].key == 'CALL':], src, path, found, made)
        calls.extend(dict(c, start=line, end=line, weak=True) for c in made if HOLE.strip('_') not in c['dst'])
        return [ref for q in found['queries'] for ref in q['refs']]

    def site(sql, line, target='SQL', runtime=False, branch=False):
        """target SQL keeps source lines. Anything else is located at its use."""
        row = dict(file=path, line=line, method=src, target=target, sql=sql[:MAX_TEXT], refs=[], reasons=[])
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
        if runtime:
            row['reasons'].append('動態 SQL，需核對執行期參數')
        if branch:
            row['reasons'].append('依分支而不同，需核對實際路徑')
        if not row['refs'] and not row['reasons']:
            row['reasons'].append('未找到來源物件')
        row['status'] = 'unresolved' if not row['refs'] else 'candidate' if row['reasons'] else 'parsed'
        out.setdefault('queries', []).append(row)
        for note in row['reasons']:
            out['gaps'].append(dict(path=path, src=src, start=line, end=line, reason=note))
        for ref in row['refs']:
            where = line+ref['line']-1 if target == 'SQL' else line
            names.update(filter(None, (ref['alias'], ref['name'].rsplit('.', 1)[-1])))
            out['edges'].append(dict(src=src, path=path, start=where, end=where, kind=ref['kind'],
                dst=ref['name'], resolution='candidate' if row['reasons'] else 'static'))

    for mark, ts in split(tokens):
        keys = [t.key for t in ts]
        frame = frames[-1] if frames else None
        # Each branch starts from the state before the choice. They join at its end.
        if mark in ('IF', 'CASE', 'LOOP'):
            frames.append(dict(kind=mark, base=env, arms=[], closed=mark == 'LOOP', fresh=mark == 'CASE'))
            env = dict(env)
        elif frame and (mark in ('ELSIF', 'ELSE') or mark == 'WHEN' and frame['kind'] == 'CASE'):
            if not frame['fresh']:
                frame['arms'].append(env)
            frame.update(fresh=False, closed=frame['closed'] or mark == 'ELSE')
            env = dict(frame['base'])
        elif frame and mark == 'END '+frame['kind']:
            frames.pop()
            env = merge(*frame['arms'], env, *([frame['base']] if frame['kind'] == 'LOOP' or not frame['closed'] else []))
        if not keys:
            continue
        if mark == 'FOR' and keys[2:4] == ['IN', '(']:
            inner = ts[4:-1]
            if inner and inner[0].key in ('SELECT', 'WITH', '('):
                site(text_of(inner), inner[0].line)
            continue
        cursor = keys[3] if mark == 'FOR' and keys[2:3] == ['IN'] and len(keys) > 3 else \
            keys[1] if keys[0] in ('OPEN', 'FETCH') and len(keys) > 1 else ''
        if cursor in (cursors or {}) and cursor not in local | opened:
            opened.add(cursor)
            site(text_of(cursors[cursor]), ts[0].line, 'CURSOR '+cursor)
        if mark:
            continue
        if keys[0] == 'CURSOR':
            local.update(keys[1:2])
        assign = next((i for i, k in enumerate(keys) if i and k in (':=', 'DEFAULT')), 0)
        if assign:
            name = ''.join(keys[:assign]) if keys[1] in ('.', '(') else keys[0]
            env[name] = dynamic(ts[assign+1:], env)
            continue
        values = None
        if 'EXECUTE' in keys and keys[keys.index('EXECUTE')+1:][:1] == ['IMMEDIATE']:
            pos = keys.index('EXECUTE')
            values = dynamic(ts[pos+2:], env)
        elif 'DBMS_SQL' in keys and 'PARSE' in keys:
            pos = keys.index('DBMS_SQL')
            args = list(pieces(ts[keys.index('PARSE')+2:-1], ','))
            values = dynamic(args[1], env) if len(args) > 1 else [HOLE]
        elif 'OPEN' in keys and 'FOR' in keys and not set(keys) & {'SELECT', 'WITH'}:
            pos = keys.index('OPEN')
            values = dynamic(ts[keys.index('FOR')+1:], env)
        if values is not None:
            # An unknown alternative adds nothing once another one is readable.
            for sql in [v for v in values if v != HOLE] or values:
                site(sql, ts[pos].line, 'DYNAMIC', True, len(values) > 1)
            continue
        pos = next((i for i, k in enumerate(keys) if k in oracle_sql.DML and not (
            i and (keys[i-1] in ('.', '%', ':') or k == 'UPDATE' and keys[i-1] == 'FOR'))), None)
        if pos is not None:
            site(text_of(ts[pos:]), ts[pos].line)
    return names

"""Independent SQL purpose and resolution dimensions for offline and team views."""
from collections import Counter
import plsql

def classify(row):
    if row.get('text_role'):
        return row['text_role']
    try:
        keys = [t.key for t in plsql._tokens(row['sql'])]
    except ValueError:
        keys = []
    first = next((x for x in keys if x != '('), '')
    if first in ('GRANT','REVOKE'):
        return 'privilege'
    if first in ('CREATE','ALTER','DROP','TRUNCATE','RENAME','COMMENT'):
        return 'ddl'
    if first in ('BEGIN','DECLARE','CALL','EXEC','EXECUTE'):
        return 'block'
    if first in ('SHOW','DESCRIBE','EXPLAIN','SET','USE','COMMIT','ROLLBACK','SAVEPOINT'):
        return 'command'
    if any(r['name'].startswith('&') for r in row['refs']):
        return 'substitution'
    if any('表函式' in n for n in row['reasons']):
        return 'table_function'
    if first in ('SELECT','WITH') and not row['refs']:
        # Only classify self-contained DUAL sources. A mixed unresolved
        # relation, a qualified identifier or a string literal is insufficient.
        sources = [i+1 for i,k in enumerate(keys) if k in ('FROM','JOIN')]
        if (sources and all(keys[i:i+1]==['DUAL'] and keys[i+1:i+2] not in (['.'],['@'],[',']) for i in sources)
                and not any('未能解析' in n for n in row['reasons'])):
            return 'dual'
    if row['status']=='unresolved':
        return 'dynamic' if any(s in row['sql'] for s in ('⟨?⟩','__CC_HOLE__')) else 'other'
    return 'dml' if first in ('SELECT','WITH','INSERT','DELETE','MERGE','UPDATE') else 'other'

def summary(items):
    queries=[n for n in items if n['kind']=='QUERY']
    evidence=[n for n in items if n['kind']=='SQL_TEXT']
    missing=[n for n in queries if n['status']=='unresolved']
    loc=lambda row:(row['file'],row['line'])
    counts=Counter(map(loc,missing))
    return dict(queries=len(queries), locations=len(set(map(loc,queries))),
                unresolved=len(missing),unresolvedLocations=len(counts),
                extraPaths=len(missing)-len(counts),textOnly=len(evidence),
                status=dict(Counter(n['status'] for n in queries)),
                purposes=dict(Counter(n['purpose'] for n in queries+evidence)),
                unresolvedByPurpose=dict(Counter(n['purpose'] for n in missing)))

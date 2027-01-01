"""Compare one CodeCards checkout to the fixed Delphi/PLSQL fixtures of 9012601.

Example: python3 -EsB count_fixed.py new_checkout older_checkout > comparison.json
Imports only the new test data/helpers and the old compiler. No checkouts are changed.
The 765 inputs are reconstructed independently from the PR test definitions.
"""
import argparse
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('fixtures', type=Path)
p.add_argument('engine', type=Path)
p.add_argument('--gate',action='store_true',help='Require all 765 cases and 758 distinct inputs to match')
args = p.parse_args()
engine = args.engine.resolve()/'Layer1'
sys.path.insert(0, str(engine))
import build_cards
assert Path(build_cards.__file__).resolve().parent == engine
for name in ('test_legacy_sql','test_form_sql','test_sql_paths'):
    spec = importlib.util.spec_from_file_location(name, args.fixtures.resolve()/'Layer1'/(name+'.py'))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)

import test_sql_paths as t

def cases():
    for label, fmt in [('direct',t.DIRECT), ('with',t.WITH)]:
        for name, (src, sql, tables) in t.DELPHI.items():
            body = re.sub(r'<(?!>)([^<>]+)>', lambda m: fmt.format(m[1]), src)
            yield label, name, t.delphi('  '+body), sql, tables
    for label, group in [('forms',t.FORMS),('plsql',t.PLSQL),('calls',t.CALLS)]:
        for name, (files, sql, tables) in group.items():
            yield label, name, files, sql, tables
    for name, (expr, given, sql, tables) in t.CHANGES.items():
        for label, files in zip(('helper','function','var'),[t.helper(expr,given),*t.rebuilt(expr,given)]):
            yield label, name, files, sql, tables
    for name, (files, places, idle) in t.OPENED.items():
        yield 'opened', name, files, places, None
    for name, (_, pas, pls, sql) in t.LANGUAGES.items():
        yield 'language_pas', name, t.delphi('  '+pas+' '+t.WITH.format('s')), sql, None
        yield 'language_pls', name, t.package('  '+pls+'\n'+t.EXEC), sql, None

seen = set()
out = []
for group, name, files, expected, tables in cases():
    digest = hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()
    result = t.build(files)
    missing = sorted(tables - t.tables(result)) if tables is not None else []
    extra = sorted(t.tables(result) - tables) if tables is not None else []
    # The original form tests also check idle and explanatory notes separately.
    # This comparison measures method assignments, not the wording of the gaps.
    if group=='opened':
        same = (t.runs(result) == expected)
    else:
        same = (expected is None or t.listed(result)==sorted(expected))
    row = dict(group=group,case=name,source=digest,duplicate_input=digest in seen,
               table_expectation=tables is not None,missing=missing,extra=extra,
               sql_or_method_matches=same,matched=bool(same and not missing and not extra))
    out.append(row)
    seen.add(digest)

def summary(rows):
    return dict(n=len(rows), different=sum(not row['matched'] for row in rows),
                table_checks=sum(row['table_expectation'] for row in rows),
                miss=sum(bool(row['missing']) for row in rows),
                extra=sum(bool(row['extra']) for row in rows))
groups = {row['group'] for row in out}
print(json.dumps(dict(totals=summary(out),distinct=summary([r for r in out if not r['duplicate_input']]),
                      groups={g:summary([r for r in out if r['group']==g]) for g in sorted(groups)},
                      cases=out), ensure_ascii=False, indent=2))

if args.gate and (len(out)!=765 or len(seen)!=758 or summary(out)['table_checks']!=676 or summary(out)['different']):
    raise SystemExit('Fixed SQL comparison failed. Review the JSON before updating the baseline.')

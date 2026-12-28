"""Replay historical cases on primary Tree-sitter snapshots imported into Team."""
import json
from pathlib import Path
from validate_neural import suites, rebuild
from team import frozen, rank

def measure(case):
    d=rebuild(case)
    if d['scope']['revision']!=case['revision']:raise ValueError('revision')
    cards,edges,_=frozen(d)
    hits=rank(cards,edges,[],case['title'],d)
    evidence={v['id']:v for v in d['evidence']}
    target=None
    for c in d['cards']:
        if c['type']!='CODE' or c['name'].casefold()!=case['method'].casefold():continue
        e=evidence[c['evidence_id']]
        lines=e['snippet'].split('\n')
        n=case['line']-e['start_line']
        if e['path']==case['path'] and 0<=n<len(lines) and '-'+lines[n] in case['patch'].splitlines():
            target=c['match_key'][:24]
            break
    return dict(id=case['id'],indexed=bool(target),rank=hits.index(target)+1 if target in hits else None)

if __name__=='__main__':
    rows=[]
    for case in suites():
        result=measure(case)
        rows.append(result)
        print(json.dumps(result),flush=True)
    print('Imported snapshot Top 5',sum((r['rank'] or 21)<=5 for r in rows),'/',len(rows))

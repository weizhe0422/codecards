"""Measure pinned local Delphi/PLSQL Git objects with one process per project.

python3 -IB tools/sql_corpus.py examples/sql-corpus.json /path/to/mirrors --engine .
Mirrors use owner/repo under the given root. No checkout, network or project code execution.
"""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import platform
import re
import resource
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]

def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',',':')).encode()).hexdigest()

def measure(entry, mirrors, engine):
    layer=engine.resolve()/'Layer1'
    sys.path.insert(0,str(layer))
    import build_cards, intelligence, parser_port, polyglot
    if Path(build_cards.__file__).resolve().parent!=layer:
        raise ValueError('Unexpected engine path')
    lang=entry['language']
    repo=mirrors/entry['repo']
    cfg=dict(system=entry['repo'].split('/')[1],fab='F1',environment='TEST',revision=entry['sha'],
             languages=[lang],parser='builtin',parser_version=parser_port.BUILD['builtin'],
             fallback_encoding='cp950',preprocess=False,defines=[],patterns=[],wrappers=[],reviewed=[])
    with tempfile.TemporaryDirectory() as temp:
        folder=Path(temp)
        f=folder/'config.json'
        f.write_text(json.dumps(cfg),encoding='utf8')
        out=folder/'out'
        start=time.perf_counter()
        result=build_cards.compile_cards(repo,f,out,ref=entry['sha'],cards_only=True)
        elapsed=round(time.perf_counter()-start,3)
        peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        with closing(intelligence.connect(out/'index')) as db:
            files=db.execute('SELECT path,sha256,content IS NOT NULL FROM files ORDER BY path').fetchall()
        graph=json.loads((out/'Knowledge.json').read_bytes())
        queries=[q for q in graph['nodes'] if q['kind']=='QUERY']
        sites=Counter((q['file'],q['line']) for q in queries)
        states=Counter(q['status'] for q in queries)
        edges=result['edge']
        cards={c['id']:c['type'] for c in result['cards']}
        links={(e['src'],e['kind'],e['dst']) for e in edges if cards[e['dst']]=='DATA'}
        by_site=Counter('1' if n==1 else '2-5' if n<=5 else '6-33' if n<=33 else '>33' for n in sites.values())
        return dict(**entry,files=len(files),unreadable=sum(not r[2] for r in files),inputs=digest([tuple(row) for row in files]),
                    extensions=sorted(polyglot.LANG[lang]),locations=len(sites),histogram=by_site,
                    max_per_location=max(sites.values(),default=0),queries=len(queries),status=states,
                    sqlQuality=graph.get('summary',{}).get('sqlQuality'),
                    edges=len(edges),ops=Counter(e['kind'] for e in edges),distinct_data_links=len(links),
                    gaps=len(result['gap']),seconds=elapsed,peak_mib=round(peak/(1048576 if sys.platform=='darwin' else 1024),2),
                    output_bytes=sum(p.stat().st_size for p in out.rglob('*') if p.is_file()))

def entries(path):
    seen=set()
    rows=json.loads(path.read_bytes())
    if not isinstance(rows,list) or not rows:
        raise ValueError('Expected a nonempty manifest')
    for row in rows:
        if (set(row)!={'repo','sha','language'} or not re.fullmatch(r'[\w-]+/[\w-][\w.-]*',row['repo']) or
                not re.fullmatch('[0-9a-f]{40}',row['sha']) or row['language'] not in ('pas','sql')):
            raise ValueError('Use owner/repo, a 40-character SHA and pas or sql')
        key=(row['repo'],row['sha'],row['language'])
        if key in seen:
            raise ValueError('Duplicate project')
        seen.add(key)
    return rows

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('mirrors',type=Path)
    parser.add_argument('--engine',type=Path,default=ROOT)
    parser.add_argument('--worker',type=int,help=argparse.SUPPRESS)
    args=parser.parse_args()
    projects=entries(args.manifest)
    if args.worker is not None:
        print(json.dumps(measure(projects[args.worker],args.mirrors,args.engine),sort_keys=True))
        return
    layer=args.engine/'Layer1'
    compiler=digest({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in layer.glob('*.py')
                     if not p.name.startswith('test_')})
    rows=[]
    for index,entry in enumerate(projects):
        run=subprocess.run([sys.executable,'-IB',__file__,args.manifest,args.mirrors,'--engine',args.engine,
                            '--worker',str(index)],check=True,stdout=subprocess.PIPE)
        rows.append(json.loads(run.stdout))
    totals={k:sum(row[k] for row in rows) for k in ('files','unreadable','queries','locations','edges','distinct_data_links','gaps')}
    totals.update(unresolved=sum(row['status'].get('unresolved',0) for row in rows),
                  seconds=round(sum(row['seconds'] for row in rows),3),max_peak_mib=max(row['peak_mib'] for row in rows))
    print(json.dumps(dict(python=platform.python_version(),machine=platform.machine(),system=platform.system(),
                    compiler=compiler,manifest=digest(projects),projects=rows,totals=totals),sort_keys=True,indent=2))

if __name__=='__main__':
    main()

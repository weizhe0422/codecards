"""Rebuild 2.4 cross-project fixtures and evaluate under Linux network isolation."""
from pathlib import Path
import hashlib,tempfile,json,sys,zipfile,argparse
import issue_bench as b
from verify24 import check,score
from offline_worker import boot
HOME=b.HOME
ROOT=HOME/'validation'
def materialize(c,dest):
    with zipfile.ZipFile(ROOT/'fixtures.zip') as z:
        for path,sha in c['manifest'].items():
            if '..' in Path(path).parts or Path(path).is_absolute() or '\\' in path or not path.lower().endswith(('.pas','.inc')):raise ValueError('Invalid source path')
            data=z.read(sha)
            if hashlib.sha256(data).hexdigest()!=sha:raise ValueError(path)
            out=dest/path;out.parent.mkdir(exist_ok=True,parents=True);out.write_bytes(data)
def rebuild(c):
    if 'project' not in c:
        root=b.ROOT
        try:
            b.ROOT=HOME/('benchmark' if c['id'] in {'1557','1537','1516','1583','1673','1753'} else 'retrieval')
            return b.scan(c,'tree')
        finally:b.ROOT=root
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);src=root/'repo';src.mkdir()
        materialize(c,src)
        b.write(root/'cfg.json',dict(system=c['project'].split('/')[-1],fab='BENCH',environment='TEST',revision=c['revision'],wrappers=[],parser='tree',preprocess=False,defines=[],fallback_encoding='cp1252'))
        b.compile_cards(src,root/'cfg.json',root/'out',cards_only=True)
        d=b.read(root/'out/layer1.json');b.validate(d);return d
def suites():
    return b.read(ROOT/'blind.json')+b.read(HOME/'benchmark/cases.json')+b.read(HOME/'retrieval/holdout.json')
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--suite',choices=['all','blind','regression'],default='all')
    p.add_argument('--out',type=Path,default=Path('neural-report'))
    a=p.parse_args();check()
    print('Offline CPU',boot(),flush=True)
    rows=[]
    for c in suites():
        if a.suite!='all' and (a.suite=='blind')!=('project' in c):continue
        r=score(rebuild(c),c)
        print(c['id'],r['count'],r['ranks'],flush=True)
        rows.append(dict(id=c['id'],**r))
        b.write(a.out/'results.json',rows)
    baseline=b.read(ROOT/'results.json')
    old={x['id']:x['ranks'] for x in baseline}
    if any(old[r['id']]!=r['ranks'] for r in rows):raise SystemExit('名次與封存結果不同，請核對。')
    print('PASS',len(rows),flush=True)
if __name__=='__main__':main()

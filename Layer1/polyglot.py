"""Language routing and candidate edges for one committed source snapshot."""
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
import re
import subprocess
import code_index
import plsql
import csharp_sql

ROSLYN = Path(os.environ.get('CODECARDS_ROSLYN') or Path(__file__).resolve().parent/'.runtime/roslyn/CodeCards.Roslyn')
LANG = {'cs': {'.cs'}, 'pas': code_index.DELPHI | {'.dfm'}, 'sql': code_index.SQL}
LABEL = {'cs': 'C#', 'pas': 'Delphi', 'sql': 'PL/SQL'}
def language(path):
    ext = Path(path).suffix.lower()
    return next((k for k, extensions in LANG.items() if ext in extensions), None)

def select(choice):
    if choice == 'auto':
        return list(LANG)
    if not isinstance(choice, list) or not choice or any(not isinstance(k,str) or k not in LANG for k in choice) or len(set(choice)) != len(choice):
        raise ValueError('請選擇自動偵測或至少一種支援的語言。')
    return [k for k in LANG if k in choice]

def analyze(src):
    p = subprocess.run([str(ROSLYN)],input=src.encode(),timeout=45,capture_output=True,check=True)
    result = json.loads(p.stdout)
    if result.get('format')!=60 or not isinstance(result.get('rows'),list) or any('sites' not in row for row in result['rows']):
        raise ValueError('Incompatible Roslyn')
    return result

def analyze_project(files):
    sources={k:v for k,v in files.items() if language(k)=='cs'}
    if not sources:return {}
    if len(sources)==1:
        path,src=next(iter(sources.items()))
        return {path:analyze(src)}
    raw=json.dumps(sources,ensure_ascii=False).encode()
    out=subprocess.run([str(ROSLYN),'--project'],input=raw,capture_output=True,check=True,timeout=150)
    result=json.loads(out.stdout)
    if result.keys()!=sources.keys() or any(r.get('format')!=60 for r in result.values()):
        raise ValueError('Incompatible Roslyn')
    return result

def ready():
    try:
        return analyze('class C { void Probe() {} }')['rows'][0]['name']=='C.Probe'
    except (OSError,ValueError,IndexError,KeyError,AttributeError,TypeError,subprocess.SubprocessError):
        return False

# Only literal arguments on recognized command sinks provide database evidence.
def database(site, wrappers):
    target=site['target'].casefold()
    if target not in wrappers and target.split('.')[-1] not in {
            'commandtext','executestoredprocedure','execproc','query','execute','executenonquery','executescalar','executereader'}:
        return
    value=site['value']
    if value is None:
        if target in wrappers or target=='commandtext':
            yield 'gap','動態命令或程序名稱，請核對執行期目標'
        return
    try:
        tokens=list(plsql._tokens(value))
    except ValueError:
        yield 'gap','SQL 字串不完整'
        return
    keys=[t.key for t in tokens]
    if not keys:return
    if keys[0] in ('SELECT','WITH','INSERT','UPDATE','DELETE','MERGE'):
        out=dict(edges=[],gaps=[],rules=[])
        plsql._effects(tokens,'','',out,[])
        for edge in out['edges']:yield edge['kind'],edge['dst']
        for gap in out['gaps']:yield 'gap',gap['reason']
        return
    start=int(keys[0] in ('BEGIN','CALL','EXEC','EXECUTE'))
    name,end=plsql._name(keys,start)
    if name and (end==len(keys) or keys[end] in ('(',';')):
        yield 'DB_CALL',name
    else:
        yield 'gap','無法確認程序名稱'

def attach(facts, files, cfg):
    """Keep C# out of the Pascal and PL/SQL symbol resolvers. Resolve uniquely by source site."""
    db=defaultdict(list)
    for s in facts['symbols']:
        if s['kind'] in ('procedure','function'):
            for name in {s['name'].casefold(),s.get('alias',s['name']).casefold()}:db[name].append(s)
    methods=defaultdict(list)
    pending=[]
    try:units=analyze_project(files)
    except (OSError,ValueError,subprocess.SubprocessError) as exc:raise ValueError('ROSLYN_FAILED') from exc
    facts['throws']=[]
    wrappers={v.casefold() for v in cfg['wrappers']}
    for path,text in files.items():
        if language(path)!='cs':continue
        try:
            output=units[path]
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            raise ValueError('ROSLYN_FAILED') from exc
        units[path]=output
        if output['diagnostics'] or not output['rows']:
            facts['gaps'].append(dict(path=path,start=1,end=1,reason='Roslyn 語法診斷 '+str(output['diagnostics'])+' · 請核對可辨識的方法'))
        for m in output['rows']:
            symbol=dict(path=path,name=m['name'],kind='method',language='C#',start=m['start'],end=m['end'],offset=m.get('offset'))
            methods[m['name']].append(symbol)
            facts['symbols'].append(symbol)
            for g in m.get('guards',[]):
                facts['throws'].append(dict(path=path,start=g['line'],end=g['line'],src=m['name'],
                    message=g['message'],guard=' && '.join(g['conditions']) or None))
            pending.append((symbol,m['sites']))
    for path,out in units.items():
        for ev in out['events']:
            handlers=[s for name,group in methods.items() if name.split('.')[-1]==ev['handler'] for s in group]
            if len(handlers)==1:
                dest=handlers[0]
                facts['edges'].append(dict(src=ev['source'],path=path,start=ev['line'],end=ev['line'],kind='BINDS',
                    dst=dest['name'],dest_path=dest['path'],dest_start=dest['start'],resolution='candidate'))
    by_offset={(s['path'],s['offset']):s for group in methods.values() for s in group}
    project=csharp_sql.Project(units,wrappers)
    facts['sql_sites']=[r for group in project.results.values() for r in group if not r.get('proc')]
    for s,sites in pending:
        def candidate(kind,name,options):
            if len(options)!=1:
                facts['gaps'].append(dict(**pos,reason=kind+' 找不到唯一目標 '+name))
            else:
                dest=options[0]
                facts['edges'].append(dict(**pos,kind=kind,dst=dest['name'],resolution='candidate',
                    dest_path=dest['path'],dest_start=dest['start'],literal=name))
        for rec in project.results[s['path']]:
            if rec['method']!=s['name'] or not s['start']<=rec['line']<=s['end']:continue
            pos=dict(path=s['path'],src=s['name'],start=rec['line'],end=rec['line'])
            for note in rec['reasons']:
                facts['gaps'].append(dict(**pos,reason=note))
            if rec.get('audit_only'):continue
            if rec.get('proc'):
                name=rec['proc']
                key=name.casefold()
                candidate('DB_CALL',name,db.get(key) or db.get(key.partition('.')[2],[]))
            for ref in rec['refs']:
                facts['edges'].append(dict(**pos,kind=ref['kind'],dst=ref['name'],
                    resolution='candidate' if rec['status']!='parsed' else 'static'))
        for site in sites:
            pos=dict(path=s['path'],src=s['name'],start=site['start'],end=site['end'])
            target=site['target']
            local=s['name'].rpartition('.')[0]
            fullname=target if '.' in target and not target.startswith('this.') else local+'.'+target.split('.')[-1]
            resolved=site.get('resolved')
            dest=by_offset.get((resolved['path'] or s['path'],resolved['offset'])) if resolved else None
            if dest:
                facts['edges'].append(dict(**pos,kind='CALLS',dst=dest['name'],resolution='candidate' if resolved['dispatch'] else 'static',
                    dest_path=dest['path'],dest_start=dest['start'],dest_offset=dest['offset'],literal=resolved['signature']))
            elif fullname in methods:
                candidate('CALLS',target,methods[fullname])

"""Local immutable rule specs and atomic switching for future Git scans."""
from pathlib import Path
from urllib.parse import urlsplit
from discovery import digest
import json,threading
from pp_engine import VERSION
LOCK=threading.RLock()

def repo_id(repo):
    if repo.startswith(('https://','ssh://')):
        u=urlsplit(repo)
        repo=(u.hostname or '')+(':'+str(u.port) if u.port not in (None,22,443) else '')+'/'+u.path.strip('/')
    elif '@' in repo and not Path(repo).is_absolute() and ':' in repo:
        repo=repo.split('@',1)[1].replace(':','/',1)
    return digest(repo.rstrip('/').removesuffix('.git'))

def read(root):
    f=root/'parser-library.json'
    if not f.exists():return {'rules':[],'history':[]}
    return json.loads(f.read_text(encoding='utf8'))

def write(root,db):
    f=root/'parser-library.json'
    tmp=f.with_suffix('.pending')
    tmp.write_text(json.dumps(db,ensure_ascii=False,indent=1),encoding='utf8')
    tmp.replace(f)

def scope(s):
    return dict(repo=s['repo_key'],parsers=s['parsers'],defines=s['defines'],preprocess=s['preprocess'])

def applies(rule,s):
    return any(x['repo']==s.get('repo_key') and x['defines']==s['defines'] and
               x['preprocess']==s['preprocess'] and set(s['parsers'])<=set(x['parsers']) for x in rule['scope'])

def extension(r):
    return dict(id=r['id'],spec=r['spec'])

def selected(db,s):
    return [extension(r) for r in db['rules'] if r['state']=='active' and r['spec']['engine']==VERSION and applies(r,s)]

def active(root,s):
    with LOCK:return selected(read(root),s)

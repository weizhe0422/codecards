"""One set of preferences for the local console and Studio."""
import os, json, tempfile
from pathlib import Path
from jobs import InputError,field,git
from parser_port import options

DEFAULT=dict(name='我的工作區',branch='main',parsers=['builtin'],auto=True,port=8867,mode='demo')
def home():
    return Path(os.getenv('CODECARDS_HOME','~/.codecards-layer1')).expanduser().resolve()

def validate(obj):
    if not isinstance(obj,dict) or set(obj)!=set(DEFAULT):raise InputError('工作區設定欄位不完整')
    name=field(obj,'name',60)
    branch=field(obj,'branch',255)
    if not name or not branch or branch.startswith(('-','refs/')) or branch=='HEAD':raise InputError('請填寫工作區和短分支名稱')
    if obj['mode'] not in ('demo','git') or type(obj['auto'])!=bool:raise InputError('請確認建卡方式')
    if type(obj['port'])!=int or not (obj['port']==0 or 1024<=obj['port']<=65535):raise InputError('連接埠須為 1024 到 65535，或填 0 自動分配')
    try:options(obj)
    except ValueError as exc:raise InputError(str(exc)) from exc
    git(Path(__file__).parent,'check-ref-format','refs/heads/'+branch)
    return dict(obj,name=name,branch=branch)

def read(root):
    path=root/'workspace.json'
    if not path.exists():return DEFAULT.copy()
    obj=json.loads(path.read_text(encoding='utf8'))
    if not isinstance(obj,dict) or set(obj)!=set(DEFAULT):raise InputError('工作區設定格式錯誤')
    return obj

def write(root,values):
    obj=validate(values)
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.NamedTemporaryFile('w',dir=root,delete=False,encoding='utf8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2)
    os.replace(f.name,root/'workspace.json')
    return obj

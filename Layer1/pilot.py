"""Local neural worker client and query-free, snapshot-bound engineer feedback."""
import json,threading,sqlite3,sys,os,subprocess,secrets,time,collections
from pathlib import Path
from jobs import InputError
HOME=Path(__file__).resolve().parent
ARMS=('dense','cross','both')
def supported():
    return sys.platform.startswith('linux') and sys.version_info[:2]==(3,12) and (HOME/'models/runtime/onnxruntime').is_dir() and all((HOME/'models'/k/'model_quantized.onnx').is_file() for k in ('rank','embed'))

def infer(doc,text,extra,modes):
    if not supported():return {},'需要 Linux x86-64、CPython 3.12 及完整的離線模型包。'
    try:
        env={'PATH':os.defpath,'LANG':'C.UTF-8'}
        if (HOME/'.runtime/extra').is_dir():
            env['LD_LIBRARY_PATH']=str(HOME/'.runtime/extra')
        p=subprocess.run([sys.executable,'-EsSB','-X','utf8',str(HOME/'offline_worker.py')],input=json.dumps(dict(doc=doc,text=text,extra=extra,modes=modes),ensure_ascii=False).encode(),cwd=HOME,env=env,timeout=300,close_fds=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        if p.returncode:raise ValueError()
        groups=json.loads(p.stdout)
        if set(groups)!=set(modes):raise ValueError()
        return groups,''
    except subprocess.TimeoutExpired:return {},'模型處理超過 300 秒，停止推論。'
    except (OSError,ValueError,TypeError):return {},'無法啟動隔離推論或模型失敗。請執行 --neural-check。'

class Review:
    def __init__(self,root):
        self.lock=threading.Lock()
        self.pending=collections.OrderedDict()
        self.db=Path(root)/'search-reviews.sqlite'
    def issue(self,d):
        uid=secrets.token_hex(16)
        lists={m:[x['id'] for x in d[m]] for m in ('old','offline','semantic',*ARMS) if m in d}
        if d['model']:lists['local']=[x['id'] for x in d['top']]
        with self.lock:
            self.pending[uid]=dict(job=d['job'],revision=d['revision'],engine=d['engine'],llm=bool(d['model']),lists=lists)
            while len(self.pending)>100:self.pending.popitem(last=False)
        return uid
    def action(self,o):
        with self.lock:
            db=sqlite3.connect(self.db)
            try:
                db.execute('create table if not exists review(id text primary key, stamp integer, payload text)')
                if o.get('action')=='export':
                    return dict(reviews=[dict(id=i,stamp=t,**json.loads(p)) for i,t,p in db.execute('select * from review order by stamp desc')])
                uid=o.get('uid');mode=o.get('mode');card=o.get('card')
                d=self.pending.get(uid) if isinstance(uid,str) else None
                if not d or not isinstance(mode,str) or mode not in d['lists']:raise InputError('查詢已過期，請重新搜尋。')
                if card!='miss' and card not in d['lists'][mode]:raise InputError('請選取本次結果中的卡片。')
                ranks={k:(ls.index(card)+1 if card in ls else None) for k,ls in d['lists'].items()} if card!='miss' else {mode:None}
                row={k:v for k,v in d.items() if k!='lists'}
                row.update(mode=mode,card=card,ranks=ranks)
                db.execute('insert or replace into review values (?,?,?)',(uid,int(time.time()),json.dumps(row)))
                db.commit()
                return dict(ok=True,ranks=ranks)
            finally:db.close()

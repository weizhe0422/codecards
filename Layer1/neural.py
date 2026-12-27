"""Optional CPU-only neural ranking. No networking or label inputs."""
import re,os,hashlib,threading,collections
from pathlib import Path
import retrieve

MODES=('offline','dense','cross','both')
HOME=Path(__file__).resolve().parent
PACK=Path(os.environ.get('CODECARDS_NEURAL',HOME/'models')).resolve()
LOCK=threading.Lock()
SESSION=None
def installed():
    return all((PACK/k/f).is_file() for k in ('embed','rank') for f in ('model_quantized.onnx','tokenizer.json'))

def split(s):
    s=re.sub('([a-z])([A-Z])',r'\1 \2',s)
    return ' '.join(re.findall(r'[\w]+',re.sub('([A-Z])([A-Z][a-z])',r'\1 \2',s).replace('_',' '))).lower()

def describe(card):
    name=split(card['name'])
    text=card['v']['snippet']
    comments=' '.join(re.findall(r'//([^\n]{3,120})',text)[:3])
    words=collections.Counter(w for w in split(text).split() if len(w)>2 and w not in IGNORE and w not in name.split())
    return name+' . '+comments[:175]+' . '+' '.join(w for w,_ in words.most_common(23))
IGNORE=set('var function procedure begin end then else result integer string true false not and try finally except raise exit const self nil for while case'.split())

def passage(card,desc,q):
    lines=card['v']['snippet'].split('\n')
    ranks=sorted(range(len(lines)),key=lambda j:(-len(q.intersection(retrieve.terms(lines[j]))),j))
    idx=sorted(i for i in ranks[:4] if q.intersection(retrieve.terms(lines[i])))
    return desc+' . '+split(' '.join(lines[i][:180] for i in idx)),(ranks[0] if ranks else 0)
class Engine:
    def __init__(self):
        import onnxruntime as ort,numpy as np
        from tokenizers import Tokenizer
        self.np=np
        self.run={};self.token={};self.cached=None
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=3;opts.inter_op_num_threads=1
        for k,n in [('embed',64),('rank',156)]:
            path=PACK/k
            t=Tokenizer.from_file(str(path/'tokenizer.json'))
            t.enable_truncation(max_length=n);t.enable_padding()
            self.token[k]=t
            self.run[k]=ort.InferenceSession(str(path/'model_quantized.onnx'),opts,providers=['CPUExecutionProvider'])
    def predict(self,k,texts):
        np=self.np;out=[]
        for start in range(0,len(texts),32):
            enc=self.token[k].encode_batch(texts[start:start+32])
            args={n:np.asarray([getattr(e,field) for e in enc],dtype=np.int64) for n,field in [('input_ids','ids'),('attention_mask','attention_mask'),('token_type_ids','type_ids')]}
            value=self.run[k].run(None,args)[0]
            if k=='embed':
                mask=args['attention_mask'][:,:,None].astype('float32')
                value=(value*mask).sum(axis=1)/mask.sum(axis=1)
                value/=np.maximum(np.linalg.norm(value,axis=1,keepdims=True),1e-9)
            else:value=value[:,0]
            if not np.isfinite(value).all():raise ValueError('模型輸出異常')
            out.append(value)
        return np.concatenate(out)
    def matrix(self,descs):
        h=hashlib.sha256('\0'.join(descs).encode()).digest()
        if self.cached is None or self.cached[0]!=h:self.cached=h,self.predict('embed',descs)
        return self.cached[1]

def key(i,base,cards):
    v=cards[i]['v']
    return (-base.get(i,0),v['path'],v['start_line'],i)
def pipeline(ix,text,extra=(),modes=('both',)):
    with LOCK:
        global SESSION
        if SESSION is None:SESSION=Engine()
        return compare(SESSION,ix,text,extra,modes)

def compare(model,ix,text,extra,modes):
    cards=ix[0]
    if not cards:return {k:[] for k in modes}
    current=retrieve.retrieve(ix,text,extra)
    byid={x['id']:x for x in current}
    scores={i:x['score'] for i,x in byid.items()}
    peak=max(scores.values(),default=1) or 1
    query=(' '.join(extra)+' '+text).strip()[:2000]
    q=set(retrieve.terms(query))
    ids=sorted(cards)
    desc={i:describe(cards[i]) for i in ids}
    dense={}
    if any(k in modes for k in ('dense','both')):
        v=model.predict('embed',[query])[0]
        dots=model.matrix([desc[i] for i in ids])@v
        dense=dict(zip(ids,map(float,dots)))
    shortlist=set(sorted(dense,key=lambda i:(-dense[i],i))[:100])
    hi=max(.01,max(dense.values(),default=0))
    fusion={i:.72*scores.get(i,0)/peak+.28*max(0,dense.get(i,0))/hi for i in (shortlist|set(scores))}
    full=sorted(fusion,key=lambda i:key(i,fusion,cards))
    output={};passages={}
    for mode in modes:
        if mode=='offline':output[mode]=current;continue
        has_dense=mode in ('dense','both')
        order=full[:] if has_dense else list(byid)
        prior=fusion if has_dense else {i:s/peak for i,s in scores.items()}
        logits={};final=prior.copy()
        if mode in ('both','cross') and order:
            cut=order[:50]
            for i in cut:
                if i not in passages:passages[i]=passage(cards[i],desc[i],q)
            vals=model.predict('rank',[(query,passages[i][0]) for i in cut])
            logits=dict(zip(cut,map(float,vals)))
            low=min(logits.values());span=max(max(logits.values())-low,.01)
            for i in cut:final[i]=.70*prior[i]+.30*(logits[i]-low)/span
            order[:len(cut)]=sorted(cut,key=lambda i:key(i,final,cards))
        results=[]
        for j,i in enumerate(order):
            c=cards[i];v=c['v']
            x=dict(byid.get(i,dict(id=i,name=c['name'],path=v['path'],start=v['start_line'],end=v['end_line'],terms=[],reasons=[],states=[],trail=[])))
            x.update(dense=round(dense[i],5) if has_dense else None,logit=round(logits[i],5) if i in logits else None,base=x.get('score',0),score=round(final[i],6))
            if j<10 and 'snippet' not in x:
                idx=passage(c,desc[i],q)[1];lo=max(0,idx-2)
                x.update(first=x['start']+lo,focus=x['start']+idx,snippet='\n'.join(v['snippet'].split('\n')[lo:lo+5])[:1200])
            results.append(x)
        output[mode]=results
    return output

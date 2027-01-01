"""Bounded symbolic Delphi SQL analysis. Reads tokens only, never evaluates source."""
import re
from collections import defaultdict
from dataclasses import dataclass,field
from pathlib import Path
import delphi
import controlflow as cf

MAX_DEPTH=12
MAX_TEXT=128000
MAX_CONTEXTS=128
MAX_TRACE=96
BAD={'for','while','repeat','try','with','goto','asm','raise','except','finally','inherited'}
METHOD={'function','procedure','constructor','destructor'}
LISTS={'add','append','insert','delete','clear','assign','addstrings','loadfromfile','loadfromstream'}
LIST_TYPE=re.compile(r't\w*string(?:s|list)')
SQL_START=re.compile(r'^\s*(?:select|update|delete|insert|merge|with)\b',re.I)
HOLE='\x01'
def word(t):return bool(delphi._IDENT.fullmatch(t.text))
def flat(tt):return ''.join(t.text for t in tt)
def keys(tt):return [t.key for t in tt]
def split(tt,delimiter):
    a=level=0
    for i,t in enumerate(tt):
        if t.key in ('(','['):level+=1
        if t.key in (')',']'):level-=1
        if not level and t.key==delimiter:
            yield tt[a:i]
            a=i+1
    if a<len(tt):yield tt[a:]
def statement(k,start):
    """The end of the statement that begins at START, with everything that BEGIN, CASE, TRY and REPEAT keep together."""
    depth=0
    for i in range(start,len(k)):
        if k[i] in ('end','until') or k[i]==';' and not depth:
            if not depth:return i
            depth-=1
        elif k[i] in ('begin','case','try','asm','repeat'):depth+=1
    return len(k)
def close(tt,start):
    depth=0
    for i in range(start,len(tt)):
        if tt[i].key=='(':depth+=1
        if tt[i].key==')':
            depth-=1
            if depth==0:return i
    return None

@dataclass(eq=False)
class Routine:
    path:str
    unit:str
    imports:set
    owner:str
    name:str
    symbol:str
    start:int
    end:int
    args:list
    body:list
    types:dict
    blocked:str
    public:bool
    conditional:bool
    byref:set=field(default_factory=set)
    program:list=field(default_factory=list)
    defaults:dict=field(default_factory=dict)
    own:set=field(default_factory=set)      # parameters and local variables
    inner:list=field(default_factory=list)  # nested routines

def conditional_lines(raw):
    """Line ranges that a build setting or an include file may change."""
    found=[];opened=[]
    for m in re.finditer(r'(?:\{|\(\*)\s*\$\s*(if\w*|endif|include|i)\b',raw,re.I):
        line=raw.count('\n',0,m.start())+1
        word=m[1].lower()
        if word in ('endif','ifend'):
            if opened:found.append((opened.pop(),line))
        elif word in ('i','include'):found.append((line,line))
        else:opened.append(line)
    return found+[(line,raw.count('\n')+1) for line in opened]

def parse(path,src,gaps,exports=None):
    raw='\n'.join(src)
    def warn(_,a,b,msg):gaps.append(dict(path=path,start=a,end=b,src='',reason=msg))
    tt=delphi._lex(raw,warn)
    k=keys(tt)
    unit=tt[1].text if k[:1]==['unit'] and len(tt)>1 else Path(path).stem
    start=k.index('implementation')+1 if 'implementation' in k else 0
    if 'unit' in k and not start:return
    imports=set()
    exported=set()
    guarded=conditional_lines(raw)
    for i,s in enumerate(k[:-1]):
        if s=='uses':
            j=i+1
            while j<len(tt) and k[j]!=';':
                # {$IFDEF X} uA {$ELSE} uB {$ENDIF} leaves two names without a comma.
                if word(tt[j]) and k[j]!='in' and k[j-1]!='.':imports.add(k[j])
                j+=1
        if i<start and s in METHOD:exported.add(k[i+1])
    def vartypes(toks):
        out={}
        for seg in split(toks,';'):
            t=keys(seg)
            if ':' not in t:continue
            sep=t.index(':')
            if len(t)<=sep+1:continue
            left=t[:sep]
            if any(x in METHOD for x in left):continue
            if 'var' in left:left=left[left.index('var')+1:]
            if 'published' in left or 'private' in left or 'public' in left:left=left[1:]
            if all(x==',' or delphi._IDENT.fullmatch(x) for x in left):
                for name in left:
                    if name!=',':out[name]=t[sep+1]
        return out
    global_types=vartypes(tt[:start])
    if exports is not None:
        # Forms and data modules are usually reached through a variable of their own unit.
        for i in range(start-2):
            if k[i]=='var':
                j=i+1
                while j+2<start and word(tt[j]) and k[j+1]==':':
                    exports[unit.casefold()][k[j]]=k[j+2]
                    j=delphi._semicolon(k,j)+1
        # Every name of a VAR section, for the calls that can change one. VAR in a parameter list is something else.
        depth=0
        for i in range(start-2):
            depth+=(k[i]=='(')-(k[i]==')')
            j=i+1
            while k[i]=='var' and not depth and j+2<start and word(tt[j]) and k[j+1] in (':',','):
                stop=delphi._semicolon(k,j)
                exports[''].update(dict.fromkeys(x for x in k[j:k.index(':',j)] if x!=','))
                j=stop+1
    # Class fields in form declarations and typed module-level variables.
    for i in range(1,start-2):
        if k[i+1]==':' and k[i-1] in (';','private','public','published','protected','var',')') and word(tt[i]):
            global_types[k[i]]=k[i+2]
    first_impl=next((j for j in range(start,len(k)) if k[j] in METHOD),len(k))
    global_types.update(vartypes(tt[start:first_impl]))
    i=start
    while i+1<len(k):
        if k[i] not in METHOD or not word(tt[i+1]):i+=1;continue
        first=i
        i+=1
        owner=''
        if k[i+1:i+2]==['.'] and i+2<len(tt):
            owner=tt[i].text;i+=2
        name=tt[i].text
        symbol=(owner or unit)+'.'+name
        i+=1
        args=[];ref=set();types=global_types.copy();unsupported=False;defaults={}
        if k[i:i+1]==['(']:
            last=close(tt,i)
            if last is None:break
            for param in split(tt[i+1:last],';'):
                p=keys(param)
                # An untyped parameter still takes a position in the call.
                if ':' not in p:unsupported=True
                colon=p.index(':') if ':' in p else len(p)
                for arg in p[:colon]:
                    if arg in ('const','var','out',','):continue
                    if p[0] in ('out','var'):ref.add(arg)
                    args.append(arg)
                    if len(p)>colon+1:types[arg]=p[colon+1]
                    if '=' in p:defaults[arg]=param[p.index('=')+1:]
            i=last+1
        while i<len(k) and k[i]!=';':i+=1
        i+=1
        local=i
        begin,nested=delphi._own_body(k,i)
        if begin is None:continue
        locals_=vartypes(tt[local:begin if nested is None else nested])
        types.update(locals_)
        i=delphi._block_end(k,begin)
        if i is None:
            warn('',tt[first].line,tt[begin].line,'無法確認方法結尾，此段略過。')
            i=begin+1
            continue
        body=tt[begin+1:i]
        conditional=any(a<=tt[i].last and tt[first].line<=b for a,b in guarded)
        # Accept a straight-line try block ending in object cleanup only.
        # Nothing after finally can use the pre-cleanup values.
        bk=keys(body)
        if bk.count('try')==1 and bk.count('finally')==1 and bk.index('try')<bk.index('finally'):
            a,b=bk.index('try'),bk.index('finally')
            if bk[-1:]==[';']:bk=bk[:-1]
            cleanup=bk[b+1:-1]
            if cleanup[-1:]==[';']:cleanup=cleanup[:-1]
            if (bk[-1:]==['end'] and len(cleanup)==3 and cleanup[1:]==['.','free']
                and (a==0 or bk[a-1]==';')):
                body=body[:a]+body[a+1:b]
        reasons=[]
        if unsupported:reasons.append('未支援的參數宣告')
        if conditional:reasons.append('條件編譯或 include')
        if ref:reasons.append('var/out 參數可能改寫來源')
        if nested is not None:reasons.append('含巢狀程序')
        if k[begin]=='asm' or any(x in BAD for x in keys(body)):reasons.append('分支、迴圈或例外路徑未合併')
        program=[]
        if not reasons:
            try:program=cf.Parser(body).parse()
            except cf.Unsupported as err:reasons.append('未解析分支：'+str(err))
        yield Routine(path,unit,imports,owner,name,symbol,tt[first].line,tt[i].last,args,
                      body,types,'、'.join(reasons),bool(owner or not start or name.casefold() in exported),conditional,ref,program,defaults,{*args,*locals_},
                      [] if nested is None else tt[nested:begin])
        i+=1

@dataclass
class Value:
    text:str=''
    steps:tuple=()
    reason:str=''
    shape:str='literal'
    hint:bool=False
    binding:object=field(default_factory=object,compare=False,repr=False)
    def push(self,step,shape=None):
        if len(self.steps)>=MAX_TRACE:
            return Value('',self.steps[:MAX_TRACE-1]+(step,),'超過資料流步驟上限','dynamic',True)
        return Value(self.text,self.steps+(step,),self.reason,shape or self.shape,self.hint,self.binding)

def unknown(why,steps=(),hint=False):
    return Value('',tuple(steps)[:MAX_TRACE],why,'dynamic',hint)

def join(parts):
    steps=tuple(s for x in parts for s in x.steps)[:MAX_TRACE]
    if sum(len(x.steps) for x in parts)>MAX_TRACE:return unknown('超過資料流步驟上限',steps,True)
    hint=any(x.hint or SQL_START.match(x.text) for x in parts)
    reason=next((x.reason for x in parts if x.reason),'')
    if reason:return unknown(reason,steps,hint)
    if sum(len(x.text) for x in parts)>MAX_TEXT:return unknown('SQL 超過長度上限',steps,hint)
    return Value(''.join(x.text for x in parts),steps,'','concat',hint)

def append(old,value):
    """A string list keeps every item on a line of its own, also after Text := '...'."""
    line=[Value('\n')] if old.text and not old.text.endswith('\n') else []
    return join([old]+line+[value,Value('\n')])

def render(v):
    if v.reason:return None,v.reason
    if HOLE not in v.text:return v.text,''
    # Allow only scalar comparison values. Never interpolate a name, list or SQL fragment.
    pieces=v.text.split(HOLE)
    sql=pieces[0]
    for n,right in enumerate(pieces[1:],1):
        if not re.search(r'(?:[=<>!]+|\blike)\s*$',sql,re.I) or not re.match(r'^\s*(?:$|[);]|\b(?:and|or|order|group|for)\b)',right,re.I):
            return None,'動態表名、欄位或 SQL 結構無法確認'
        if sql.count("'")%2 or '--' in sql or '/*' in sql:
            return None,'無法確認 SQL 引號或註解範圍'
        sql+=':CC_VALUE_'+str(n)+right
    return sql,''

def step(m,t,kind,detail):
    return dict(path=m.path,symbol=m.symbol,line=t.line,kind=kind,detail=detail)

class Analysis:
    def __init__(self,lines,cfg,identify):
        self.lines=lines
        self.identify=identify
        self.skip={n.casefold() for n in cfg.get('wrappers',[])}
        self.rules={r['call'].casefold() for r in cfg.get('patterns',[])}
        self.scoped={(r['call'].casefold(),r['arity']) for r in cfg.get('reviewed',[])}
        self.methods=[];self.gaps=[];self.events=[];self.links={};self.sites=[]
        self.sinks={r.split('.')[-1] for r in self.rules}|{r.split('.')[-1] for r,_ in self.scoped}
        self.index=defaultdict(list);self.units=defaultdict(set);self.exports=defaultdict(dict)
        self.visited=set();self.count=defaultdict(int);self.seen=set();self.assigned={};self.direct={};self.reached={};self.filled={};self.owned=defaultdict(list)
        for path,src in sorted(lines.items()):
            if path.lower().endswith('.pas'):
                for m in parse(path,src,self.gaps,self.exports):
                    self.methods.append(m)
                    self.index[m.name.casefold()].append(m)
                    if m.owner:self.owned[m.owner.casefold()].append(m)
                    self.units[m.unit.casefold()].add(path)
        self.globals=self.exports.pop('',{})

    def resolve(self,m,call,n):
        seg=call.casefold().split('.')
        leaf=seg.pop()
        matches=self.index.get(leaf,())
        if not matches:return None,''
        self_only=seg==['self']
        if self_only:seg=[]
        visible=lambda x:x.path==m.path or (x.unit.casefold() in m.imports and x.public)
        candidates=[x for x in matches if visible(x)]
        if not seg:
            same=[x for x in candidates if m.owner and x.path==m.path and x.owner.casefold()==m.owner.casefold()]
            local=[x for x in candidates if not x.owner and x.path==m.path]
            options=same if self_only else (same or local or [x for x in candidates if not x.owner])
        elif len(seg)==1:
            q=seg[0]
            cls=self.kind(m,q)
            options=[x for x in candidates if (x.owner and x.owner.casefold()==cls) or
                     (not x.owner and x.unit.casefold()==q)]
        elif len(seg)==2:
            options=[x for x in candidates if x.unit.casefold()==seg[0] and x.owner.casefold()==seg[1]]
        else:options=[]
        if not options:return None,''
        exact=[x for x in options if len(x.args)==n] or [x for x in options if len(x.args)-len(x.defaults)<=n<len(x.args)]
        if len(exact)!=1 or len(self.units[exact[0].unit.casefold()])>1:
            return None,'同名、參數數量不符或多載無法唯一解析'
        return exact[0],''

    def sets(self,m):
        """What one routine sets, with the qualifier in front of it: x, x.text of a list or an edit, and q.sql.text of a component."""
        if m not in self.assigned:
            found=set();blocks=[];k=keys(m.body+m.inner)+['']*4
            def plain(i):
                """SQL without a component belongs to one of the WITH statements around it."""
                found.update(x for a,b,heads in blocks if a<i<b for x in heads)
            def put(i):
                """Is the text or the list that ends here set, extended or handed over?"""
                if k[i+1]=='[':i=next((j for j in range(i+1,len(k)-4) if k[j]==']'),i)
                return k[i+1] in (':=',',',')') or k[i+1]=='.' and (k[i+2] in LISTS or k[i+3]==':=' or k[i+2]=='strings')
            for i,name in enumerate(k):
                if name=='with':
                    at=k.index('do',i) if 'do' in k[i:] else i
                    blocks.append((at,statement(k,at+1),{(x+'.sql.text',k[j-2] if k[j-1]=='.' and k[j-2]!='self' else '') for j,x in enumerate(k[i+1:at],i+1) if delphi._IDENT.fullmatch(x)}))
                    if 'sql' in k[i+1:at]:found|=blocks[-1][2]         # WITH Q.SQL DO Add('..')
                if name in ('result',m.name.casefold()) or not delphi._IDENT.fullmatch(name):continue
                front=k[i-2] if i>1 and k[i-1]=='.' else ''
                if front=='self':front=''
                if name=='sql' and k[i-1:i]!=['.'] and put(i):plain(i)
                if k[i+1]==':=':found.add((name,front))
                elif k[i+1:i+3]==['.','sql']:
                    if put(i+2):found.add((name+'.sql.text',front))
                elif k[i+1]=='.' and (k[i+2] in LISTS or k[i+2:i+4]==['text',':=']):found.add((name+'.text',front))
            self.assigned[m]=found
        return self.assigned[m]

    def fills(self,m):
        """What M sets through its parameters, also by passing one on: parameter -> '' for a VAR string, .text or .sql.text."""
        if m not in self.filled:
            found=self.filled[m]=defaultdict(set)
            for name in m.byref:found[name].add('')
            for name,front in self.sets(m):
                base,dot,end=name.partition('.')
                if dot and not front and base in m.args:found[base].add(dot+end)
            for t,_,target,args in self.calls(m):
                for name,front in self.handed(m,t.key,target,args):
                    base,dot,end=name.partition('.')
                    if dot and not front and base in m.args:found[base].add(dot+end)
        return self.filled[m]

    def handed(self,m,leaf,target,args):
        """What a call sets in the arguments that it gets, each with the qualifier in front of it."""
        found=set()
        for x in (target,) if target else self.named(m,leaf) if any(len(a) in (1,3) for a in args) else ():
            for a,param in zip(args,x.args):
                if a and word(a[-1]) and (len(a)==1 or len(a)==3 and a[1].key=='.'):
                    front=a[0].key if len(a)==3 and a[0].key!='self' else ''
                    found|={(a[-1].key+end,front) for end in self.fills(x).get(param,())}
        return found

    def kind(self,m,name):
        """The class of a variable that M can see. A form is usually reached through a variable of its own unit."""
        return m.types.get(name) or next((self.exports[u][name] for u in sorted(m.imports) if name in self.exports[u]),name)

    def shown(self,m):
        """The methods of the forms that M shows and waits for. Their events run before ShowModal returns."""
        k=keys(m.body+m.inner)
        at=[i for i,name in enumerate(k) if name=='showmodal']
        names={k[i-2] for i in at if i>1 and k[i-1]=='.'}
        if any(k[i-1:i]!=['.'] for i in at):        # WITH TPick.Create(Self) DO ShowModal
            names|={k[i+1] for i,name in enumerate(k[:-1]) if name=='with'}
        return [x for name in sorted(names) for x in self.owned[self.kind(m,name)]]

    def named(self,m,leaf):
        """Methods that a call of M can mean when nobody can tell which one."""
        return [x for x in self.index.get(leaf,()) if x is not m and (x.path==m.path or x.unit.casefold() in m.imports)]

    def effects(self,m):
        """What one routine sets outside itself, and the routines that it calls or shows."""
        if m not in self.direct:
            calls=list(self.calls(m))
            found=self.sets(m).union(*(self.handed(m,t.key,target,args) for t,_,target,args in calls))
            called=[x for t,_,target,_ in calls for x in ([target] if target else self.named(m,t.key))]
            self.direct[m]=[(name,(front,m)) for name,front in found if front or name.partition('.')[0] not in m.own],list(dict.fromkeys(called+self.shown(m)))
        return self.direct[m]

    def reach(self,starts):
        """What some routines set outside themselves, and all those that they call or show: name -> (qualifier, routine)."""
        if starts not in self.reached:
            todo,seen,found=list(starts),set(starts),defaultdict(list)
            while todo:
                changed,called=self.effects(todo.pop())
                for name,who in changed:found[name].append(who)
                todo+=[x for x in called if x not in seen]
                seen.update(todo)
            self.reached[starts]=found
        return self.reached[starts]

    def touched(self,m,call,target):
        """Can this call set a variable or a component of M in a way that M does not show? Overloaded methods, other units and forms that are shown.

        The answer is a question: (name, qualifier) -> yes or no. None says that nothing like that happens.
        """
        leaf=call.casefold().rpartition('.')[2]
        starts=(target,) if target else tuple(self.shown(m) if leaf=='showmodal' else self.named(m,leaf))
        if not starts or leaf in ('create','destroy','free'):return None
        found=self.reach(starts)
        units=lambda x:(x.unit.casefold(),*self.exports[x.unit.casefold()])     # the names under which other units know this one
        def hit(name,front=''):
            base=name.partition('.')[0]
            mine=base in m.types and base not in m.own
            for q,x in found.get(name,()):
                theirs=base in x.types and base not in x.own
                if front and q:same=front==q
                elif front:same=theirs and front in units(x)        # DM.X here is X in the unit of DM
                elif q:same=q in units(m)                           # Form1.X there is X here
                else:same=x.path==m.path or not (mine and theirs) and (theirs or base in self.globals or 'with' in keys(x.body))
                if same:return True
            return False
        return hit

    def unsure(self,m,call,target,args,env,t):
        """After a call, a value that the called method, or anything that it calls, can have replaced is not known any more."""
        for name,front in self.handed(m,call.casefold().rpartition('.')[2],target,args):
            if '.' in name and not front:env.pop(name,None)
        hit=self.touched(m,call,target)
        for key in [x for x in env if hit and x.partition('.')[0] not in m.own and x!='result' and hit(x)]:
            why='呼叫 '+call+' 之後可能已改變'
            if '.' in key:env.pop(key)
            else:env[key]=unknown(why,env[key].steps+(step(m,t,'stop',why),),env[key].hint)

    def issue(self,m,t,why):
        key=(m.path,t.line,why)
        if key in self.seen:return
        self.seen.add(key)
        self.gaps.append(dict(path=m.path,src=m.symbol,start=t.line,end=t.last,reason=why))

    def emit(self,m,t,last,name,args,context,why='',component=False):
        if not self.paths.fresh():return
        vals=[]
        for v in args:
            sql,cause=render(v)
            if why:sql,cause=None,why
            op,eff=self.identify(sql) if sql else (None,[])
            steps=[]
            origins=[s for s in v.steps if s['kind']=='input']
            prefix=[] if any(s['kind']=='argument' for s in v.steps) else list(context)
            for s in origins+prefix+list(v.steps):
                if s not in steps:steps.append(s)
            steps=list(self.paths.trail)+steps
            if not steps:steps.append(step(m,t,'literal','直接傳入字串或參數'))
            shape=v.shape
            if any(s['kind'] in ('argument','return') for s in steps):shape='flow'
            vals.append(dict(sql=sql,op=op,effects=eff,hint=bool(v.hint or op or SQL_START.match(v.text)),
                        shape='dynamic' if cause else shape,start=min([t.line]+[s['line'] for s in steps if s['path']==m.path and s['symbol']==m.symbol]),
                        trace=steps+[step(m,t,'sink',name)],error=cause,template=bool(sql and HOLE in v.text)))
        at=dict(src=m.symbol,path=m.path,start=t.line,end=last.last,route=list(context))
        if component:at['component']=True
        if any(x['hint'] for x in vals) or name.casefold() in self.rules or (name.casefold(),len(args)) in self.scoped or any(x['error'] for x in vals):
            self.events.append((at,name,name.casefold(),vals,m.conditional))

    def invoke(self,m,t,last,name,args,stack,context):
        qualified=name
        if name.lower().startswith('self.'):name=name[5:]
        key=name.casefold()
        def record(is_db,method=name):
            self.paths.site_no+=1
            marker=(self.paths.choices,self.paths.site_no)
            if marker in self.paths.site_seen:return
            self.paths.site_seen.add(marker)
            proc=''
            if is_db and args and not args[0].reason and delphi._DBNAME.fullmatch(args[0].text):
                proc=args[0].text.upper()
            self.sites.append(dict(src=m.symbol,path=m.path,start=t.line,end=last.last,
                method=method,arity=len(args),db=is_db,proc=proc,route=list(context),
                guards=list(self.paths.trail)))
        if key in self.skip:
            record(True)
            return unknown('已設定的 Stored Procedure 呼叫')
        explicit=key in self.rules or (key,len(args)) in self.scoped
        target,why=self.resolve(m,qualified,len(args))
        if target and not explicit:
            record(False,target.symbol)
            self.links[(m.path,t.line,target.path,target.start)]=dict(src=m.symbol,dst=target.symbol,
                path=m.path,start=t.line,end=last.last,kind='CALLS',resolution='candidate',
                dest_path=target.path,dest_start=target.start)
            start=step(m,t,'call','呼叫 '+target.symbol)
            if target in stack or len(stack)>=MAX_DEPTH:
                why='偵測到遞迴呼叫' if target in stack else '呼叫深度超過 12 層'
                self.issue(m,t,why)
                return unknown(why,[start])
            fresh=self.paths.fresh(True)
            if fresh and self.count[target]>=MAX_CONTEXTS:
                self.issue(m,t,'同一方法超過 128 個分析情境')
                return unknown('超過分析情境上限',[start])
            frame=[]
            for i,(arg,param) in enumerate(zip(args,target.args),1):
                v=arg.push(start).push(step(target,delphi._Token('','',target.start,target.start),
                                             'argument',f'第 {i} 個參數 → {param}'))
                frame.append(v)
            result=self.run(target,frame,stack,context+(start,),fresh)
            return result.push(step(m,t,'receive','接收 '+target.symbol+' 回傳值'))
        if why and not explicit:
            self.issue(m,t,name+' · '+why)
            return unknown(why,[step(m,t,'stop',name)])
        if key in ('quotedstr','sysutils.quotedstr','inttostr','sysutils.inttostr') and len(args)==1 and not explicit:
            arg=args[0]
            if arg.reason and not arg.reason.startswith('未知變數'):return arg
            if arg.reason or HOLE in arg.text:text=HOLE
            elif key.endswith('quotedstr'):text="'"+arg.text.replace("'","''")+"'"
            elif re.fullmatch('[0-9]+',arg.text):text=arg.text
            else:text=HOLE
            return Value(text,arg.steps).push(step(m,t,'value',name+' 純量值'))
        if '.' in name and not explicit:record(False)
        if args:self.emit(m,t,last,name,args,context)
        return unknown('無法解析函式或未匯入的 Unit：'+name,[step(m,t,'stop',name)])

    def expr(self,m,tokens,env,stack,context,level=0):
        if not tokens or level>32:return unknown('運算式過深或不完整')
        chunks=list(split(tokens,'+'))
        if len(chunks)>1:return join([self.expr(m,a,env,stack,context,level+1) for a in chunks])
        t=tokens[0]
        if t.key=='(' and close(tokens,0)==len(tokens)-1:
            return self.expr(m,tokens[1:-1],env,stack,context,level+1)
        if len(tokens)==1 and t.text.startswith("'"):
            s=t.text[1:-1].replace("''","'")
            return Value(s,(step(m,t,'literal','字串常值'),),hint=bool(SQL_START.match(s)))
        if len(tokens)==1 and t.key.isdigit():return Value(t.text.lstrip('0') or '0')
        if len(tokens)==1 and t.key in ('true','false'):return Value(t.key)
        if not word(t):return unknown('未支援的 Delphi 運算式')
        j=1
        while j+1<len(tokens) and tokens[j].key=='.' and word(tokens[j+1]):j+=2
        name=flat(tokens[:j]);key=name.casefold()
        if j==len(tokens):
            if key in env:
                v=env[key];rows=key.endswith('.sql.text') or key.endswith('.text') and LIST_TYPE.fullmatch(m.types.get(t.key,''))
                # The text of a list has a line break behind every line, also behind the last one.
                return Value(v.text+'\n',v.steps,v.reason,v.shape,v.hint,v.binding) if rows and v.text and v.text[-1]!='\n' else v
            target,why=self.resolve(m,name,0)
            if key in m.types and '.' not in key:
                return unknown('未知變數或動態值：'+name,[step(m,t,'input',name)])
            if target and not why:
                val=self.invoke(m,t,tokens[-1],name,[],stack,context)
                self.unsure(m,name,target,(),env,t)
                return val
            self.unsure(m,name,None,(),env,t)
            return unknown(why or '未知變數或動態值：'+name,[step(m,t,'input',name)])
        if tokens[j].key=='(' and close(tokens,j)==len(tokens)-1:
            args=[self.expr(m,a,env,stack,context,level+1) for a in split(tokens[j+1:-1],',')]
            val=self.invoke(m,t,tokens[-1],name,args,stack,context)
            target,_=self.resolve(m,name,len(args))
            fn=key.removeprefix('self.')
            pure=fn in ('inttostr','quotedstr','sysutils.inttostr','sysutils.quotedstr')
            external=not target and not pure and fn not in self.rules and (fn,len(args)) not in self.scoped
            for idx,a in enumerate(split(tokens[j+1:-1],',')):
                if keys(a)[1:]==['.','sql']:env.pop(a[0].key+'.sql.text',None)      # AddFilter(Q.SQL) can add lines
                if len(a)!=1 or not word(a[0]):continue
                arg=a[0].key
                if target and target.args[idx] in target.byref or (external and arg in env):
                    why='var/out 呼叫後來源未知' if target else '外部方法可能改寫參數：'+name
                    prev=env.get(arg,Value())
                    env[arg]=unknown(why,prev.steps+(step(m,t,'stop',why),),prev.hint)
                if arg+'.text' in env:env.pop(arg+'.text')
            self.unsure(m,name,target,list(split(tokens[j+1:-1],',')),env,t)
            return val
        return unknown('未支援的呼叫或運算式：'+name)

    def run(self,m,args,parents=(),context=(),fresh=True):
        stack=parents+(m,)
        self.visited.add(m);self.count[m]+=int(fresh)
        env=dict(zip(m.args,args))
        for arg in m.args[len(args):]:env[arg]=self.expr(m,m.defaults[arg],{},stack,context)
        for arg in m.byref:env[arg]=unknown('var/out 參數可能改寫來源')
        # Never treat the last lexical assignment of an IF/ELSE as a proven return.
        if m.blocked:
            if any(t.key in self.index or t.key in self.sinks or
                   t.text.startswith("'") and SQL_START.match(t.text[1:]) for t in m.body):
                self.gaps.append(dict(path=m.path,src=m.symbol,start=m.start,end=m.end,
                                      reason=m.symbol+' · 未跨方法傳遞：'+m.blocked))
            return unknown(m.blocked,context+(dict(path=m.path,line=m.start,symbol=m.symbol,kind='stop',detail=m.blocked),))
        def unbound(node):
            if node.name.casefold() in ('true','false'):return Value(node.name.casefold())
            return unknown('未知變數或動態值：'+node.name,[step(m,node.token,'input',node.name)])
        for part in self.paths.walk(m,env,unbound):
            if part[0].key=='exit':break
            k=keys(part);t=part[0]
            # A Delphi query component has a mutable SQL property. Only an
            # explicit execution on that same instance can attach references.
            key=t.key+'.sql.text'
            if k[1:6]==['.','sql','.','text',':=']:
                env[key]=self.expr(m,part[6:],env,stack,context).push(step(m,t,'assign',t.text+'.SQL.Text :='),'list')
                continue
            if k[1:5]==['.','sql','.','clear'] and k[5:] in ([],['(',')']):
                env[key]=Value('',(step(m,t,'clear',t.text+'.SQL.Clear'),))
                continue
            if k[1:6]==['.','sql','.','add','('] and k[-1]==')' and key in env:
                value=self.expr(m,part[6:-1],env,stack,context)
                env[key]=append(env[key],value).push(step(m,t,'append',t.text+'.SQL.Add'),'list')
                continue
            if key in env and k[1:2]==['.'] and len(k)>2 and k[2] in ('open','execsql') and k[3:] in ([],['(',')']):
                self.emit(m,t,part[-1],flat(part[:3]),[env[key]],context,component=True)
                continue
            if k[1:3]==['.','sql'] or k[1:2]==[':='] or k[1:3]==['.','free']:
                env.pop(key,None)
            if len(k)>=3 and k[1]==':=':
                key='result' if t.key==m.name.casefold() else t.key
                v=self.expr(m,part[2:],env,stack,context)
                env.pop(key+'.text',None)
                if key=='result' and context and not any(s['kind']=='argument' for s in v.steps):
                    v=Value(v.text,context+v.steps,v.reason,v.shape,v.hint,v.binding)
                env[key]=v.push(step(m,t,'return' if key=='result' else 'assign',t.text+' :='),'variable')
            elif k[1:2]==['['] and ':=' in k:
                # S[3] := 'x' changes one character, L[3] := 'x' one line. Nobody can tell which.
                self.expr(m,part,env,stack,context)
                if t.key in env:
                    why='逐字修改字串：'+t.text
                    env[t.key]=unknown(why,env[t.key].steps+(step(m,t,'stop',why),),env[t.key].hint)
                env.pop(t.key+'.text',None)
            elif k[1:4]==['.','text',':=']:
                env[t.key+'.text']=self.expr(m,part[4:],env,stack,context).push(step(m,t,'assign',t.text+'.Text :='),'list')
            elif k[1:3]==['.','clear'] and k[3:] in ([],['(',')']):
                env[t.key+'.text']=Value('',(step(m,t,'clear','清空字串清單'),))
            elif k[1:4]==['.','add','('] and k[-1]==')' and t.key+'.text' in env:
                old=env[t.key+'.text']
                val=self.expr(m,part[4:-1],env,stack,context)
                env[t.key+'.text']=append(old,val).push(step(m,t,'append','加入 SQL 片段'),'list')
            else:
                self.expr(m,part,env,stack,context)
                if t.key+'.text' in env:env.pop(t.key+'.text')
        return env.get('result',unknown('沒有可追蹤的回傳值',context))

    def references(self,m):
        """Calls that name one known method. Bare names inside WITH may mean something else."""
        return (x for x in self.calls(m,'with' in keys(m.body)) if x[2])

    def calls(self,m,ambiguous=False):
        """Calls that name a known method, or several of them. For these no target is given."""
        for i,t in enumerate(m.body):
            if t.key not in self.index:continue
            after=m.body[i+1].key if i+1<len(m.body) else ''
            if after in ('.',':='):continue
            j=i
            while j>=2 and m.body[j-1].key=='.' and word(m.body[j-2]):j-=2
            name=flat(m.body[j:i+1])
            args=[];last=i
            if after=='(':
                last=close(m.body,i+1)
                if last is None:continue
                args=list(split(m.body[i+2:last],','))
            elif i==j and t.key in m.types:continue
            if ambiguous and i==j or j and m.body[j-1].key in ('.','@'):continue
            key=name.casefold().removeprefix('self.')
            if key in self.skip or key in self.rules or (key,len(args)) in self.scoped:continue
            target,why=self.resolve(m,name,len(args))
            if target or why:yield t,m.body[last],target,args

    def analyze(self):
        # Process callers before callees so each input is evaluated in its own context.
        called=set()
        graph=defaultdict(set)
        for m in self.methods:
            for t,last,target,_ in self.references(m):
                if not m.blocked:
                    called.add(target)
                    graph[m].add(target)
                elif target is not m:
                    # The paths are unknown, the calls are still written in the source.
                    self.links.setdefault((m.path,t.line,target.path,target.start),dict(src=m.symbol,dst=target.symbol,
                        path=m.path,start=t.line,end=last.last,kind='CALLS',resolution='candidate',
                        dest_path=target.path,dest_start=target.start))
        # Avoid reintroducing a statically pruned callee as an unconditional root.
        # Components without a root (e.g. mutual recursion) still get one entry.
        covered=set()
        for m in sorted(self.methods,key=lambda x:x in called):
            if m in covered:continue
            pending=[m]
            while pending:
                node=pending.pop()
                if node in covered:continue
                covered.add(node)
                pending.extend(graph[node]-covered)
            args=[unknown('未知變數或動態值：'+p,[dict(path=m.path,symbol=m.symbol,line=m.start,kind='input',detail=p)]) for p in m.args]
            self.paths=cf.Paths()
            self.paths.site_seen=set()
            while self.paths.todo:
                try:
                    self.paths.start()
                    self.paths.site_no=0
                    self.run(m,args,fresh=self.paths.n==1)
                except cf.Budget as err:
                    self.gaps.append(dict(path=m.path,src=m.symbol,start=m.start,end=m.end,
                        reason=m.symbol+' · '+str(err)+'，未完整分析。'))
                    break
        return self

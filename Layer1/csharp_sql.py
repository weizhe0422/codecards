"""Bounded static interpretation of the expression trees emitted by Roslyn."""
import re
import itertools
from collections import defaultdict, Counter
import oracle_sql
from plsql import _tokens, _name

HOLE=oracle_sql.UNKNOWN
MAX_SQL=131072
MAX_STEPS=4000
MAX_DEPTH=8
DEFAULT={'db.call','db.execproc'}
SINKS=set('getdata getdataset getdatatable getreader getscalar executesql executesqlcommand filldataset runsql selectsql commandtext executestoredprocedure execproc query queryfirst queryfirstordefault querysingle querysingleordefault querymultiple queryunbuffered execute executenonquery executescalar executereader'.split())
BUILDERS={'append','appendline','appendformat','clear'}
DB_PROC={'executestoredprocedure','execproc','call'}
SQL_START=re.compile(r'^\s*(?:(?:--[^\n]*\n|/\*.*?\*/)\s*)*(?:SELECT|WITH|INSERT|DELETE|UPDATE|MERGE)\b',re.I|re.S)
# A supported value is an immutable piece of text. The sentinel represents a
# hole in that text, never a concrete schema/table, a bind value or a SQL name.

def bounded(s):
    if len(s)>MAX_SQL:raise ValueError('SQL 超過 128 Ki 字元')
    return s


def status(rows):
    counts=Counter(r['status'] for r in rows)
    n=len(rows)
    return dict(total=n,parsed=counts['parsed'],candidate=counts['candidate'],
                unresolved=counts['unresolved'],percent=round(100*counts['parsed']/n,1) if n else None)


def report(rows):
    return dict(summary=status(rows),sites=rows)


def format_text(args):
    if not args:return HOLE
    def item(m):
        idx=int(m[1])+1
        return args[idx] if idx<len(args) else HOLE
    return bounded(re.sub(r'(?<!{){(\d{1,5})(?:[:,][^{}]*)?}(?!})',item,args[0]))


def sql_site(value,loc,trace,conditional,prefer_proc=False):
    record=dict(**loc,sql=value[:MAX_SQL].replace(HOLE,'⟨?⟩'),refs=[],status='unresolved',
                reasons=[],trace=trace,ast=None)
    notes=record['reasons']
    if conditional:notes.append('分支、迴圈或可變欄位，需核對實際路徑')
    if HOLE in value:notes.append('動態 SQL 有執行期參數或未解析的字串片段')
    try:
        if not SQL_START.match(value):
            if HOLE not in value:
                keys=[t.key for t in _tokens(value)]
                start=int(bool(keys and keys[0] in ('BEGIN','CALL','EXEC','EXECUTE')))
                name,end=_name(keys,start)
                if name and (end==len(keys) or keys[end] in ('(',';')) and (prefer_proc or start or '.' in name):
                    record.update(proc=name,status='candidate' if notes else 'parsed')
                    return record
            notes.append('找不到完整 SQL 起點或唯一程序名稱')
            return record
        tree,refs,issues=oracle_sql.analyze(value)
        notes+=issues
        record.update(ast=tree.export(),refs=refs)
        if refs:
            record['status']='candidate' if notes else 'parsed'
        elif not notes:notes.append('找不到可辨識的實體資料表')
    except (ValueError,RecursionError) as exc:
        notes.append('SQL 語法未閉合或超出解析範圍，請核對原始碼')
    return record


def paths(row):
    """Generate feasible lexical alternatives without mixing assignments from sibling arms."""
    groups={}
    labels={}
    for op in row['flow']['ops']:
        for g in op.get('guards',[]):
            groups[g['id']]=g['count']
            labels[g['id'],g['arm']]=g['label']
    for values in itertools.islice(itertools.product(*(range(n) for n in groups.values())),33):
        choice=dict(zip(groups,values))
        active=[o for o in row['flow']['ops'] if all(choice[g['id']]==g['arm'] for g in o.get('guards',[]))]
        yield active,[labels.get((k,v)) or ('!('+labels[k,0]+')' if groups[k]==2 and (k,0) in labels else 'else / default') for k,v in choice.items()]

def alternatives(expr):
    """Expand conditional expressions even inside interpolations and calls."""
    if not isinstance(expr,list) or not expr:
        yield expr,[]
    elif expr[0]=='choice':
        cond=expr[4] if len(expr)>4 else '?'
        for sub,label in [(expr[1],cond),(expr[2],'!('+cond+')')]:
            for part,trail in alternatives(sub):yield part,[label]+trail
    else:
        variant=[([],[])]
        for part in expr:
            values=list(itertools.islice(alternatives(part),33)) if isinstance(part,list) else [(part,[])]
            variant=list(itertools.islice(((a+[v],b+trail) for a,b in variant for v,trail in values),33))
        yield from variant

def variants(ops):
    # All alternatives share an evaluation budget per method.
    if not any('choice' in str(op['expr']) for op in ops):return [(ops,[])]
    queue=[([],[])]
    for op in ops:
        values=list(itertools.islice(alternatives(op['expr']),33))
        queue=list(itertools.islice(((steps+[dict(op,expr=expr)],conditions+trail)
            for steps,conditions in queue for expr,trail in values),33))
    return queue


class BranchResult(Exception):
    # Re-evaluate the caller with one concrete return value per feasible path.
    def __init__(self,signature,options):
        self.signature=signature
        self.options=options


class Project:
    def __init__(self,outputs,wrappers=()):
        self.fields=defaultdict(list)
        self.methods=defaultdict(list)
        self.wrappers={w.casefold() for w in wrappers}|DEFAULT
        for path,unit in outputs.items():
            for f in unit.get('fields',[]):
                self.fields[f['key']].append((path,f))
            for row in unit['rows']:
                if 'flow' in row:self.methods[row['name']].append((path,row))
        self.bound={(p,r.get('offset')):(p,r) for group in self.methods.values() for p,r in group if 'offset' in r}
        self.results=defaultdict(list)
        self.by_site=defaultdict(dict)
        for group in self.methods.values():
            for path,row in group:
                self.budget=MAX_STEPS
                self.execute(path,row,{},[],set())
        for key,choices in self.by_site.items():
            records=list(choices.values())
            # A generic helper may have both an unknown input and known call
            # sites. Keep unresolved alternatives visible, never merge paths.
            for r in records:
                self.results[key[0]].append(r)

    def resolve_name(self,key,owner,table):
        key=key.removeprefix('this.')
        local=owner+'.'+key
        if local in table:return local
        if key in table:return key
        return local

    def execute(self,path,row,env,stack,seen):
        results=[]
        attempts=0
        for ops,labels in paths(row):
            for selected,extra in variants(ops):
                pending=[{}]
                while pending:
                    chosen=pending.pop()
                    attempts+=1
                    if attempts>32 or self.budget<=0:
                        loc=dict(file=path,line=row['start'],method=row['name'],target='analysis')
                        gap=sql_site(HOLE,loc,[],True)
                        gap['reasons'].insert(0,'路徑或運算上限，仍有分支待核對')
                        self.by_site[path,row['start'],'analysis',row['name']][('cap',)]=gap
                        return (results+[(HOLE,True,[])])[:32]
                    conditions=list(dict.fromkeys(labels+extra))
                    try:
                        value,risky=self._execute(path,row,dict(env),stack,seen,selected,conditions,chosen)
                    except BranchResult as split:
                        for option in reversed(split.options):
                            if len(pending)>=33:break
                            pending.append({**chosen,split.signature:option})
                        continue
                    results.append((value,risky,conditions))
        return results or [(HOLE,True,[])]

    def _execute(self,path,row,env,stack,seen,ops,conditions,chosen):
        token=(path,row['name'],row.get('offset',row['start']))
        if token in seen or len(stack)>=MAX_DEPTH or self.budget<=0:return HOLE,True
        seen=seen|{token}
        trace=stack+[dict(file=path,method=row['name'],line=row['start'])]
        owner=row['name'].rpartition('.')[0]
        args=row['flow']['args']
        for name in args:env.setdefault(name,HOLE)
        evolving=set()
        returns=[]
        uncertain=False
        resolving=set()
        used_fields=[]
        seen_calls={}
        def invoke(sig,p,m,params):
            if sig not in chosen:
                options=self.execute(p,m,params,trace,seen)
                if len({v for v,_,_ in options})>1:raise BranchResult(sig,options)
                result=options[0][0],any(r for _,r,_ in options),[]
            else:result=chosen[sig]
            answer,risky,labels=result
            for label in labels:
                qualified=m['name']+' · '+label
                if qualified not in conditions:conditions.append(qualified)
            used_fields.append(dict(file=p,method=m['name'],line=m['start']))
            return answer,risky or bool(labels)
        def val(x):
            nonlocal uncertain
            self.budget-=1
            if self.budget<0:raise ValueError('字串追蹤超過單一方法的運算上限')
            tag=x[0]
            if tag=='s':return bounded(x[1])
            if tag=='?':return HOLE
            if tag=='choice':
                left,right=val(x[1]),val(x[2])
                if left!=right:uncertain=True
                return left if left==right else HOLE
            if tag=='v':
                key=x[1]
                if key in ('string.Empty','String.Empty','System.String.Empty'):return ''
                if key in env:
                    uncertain |= key in evolving
                    return env[key]
                name=self.resolve_name(key,owner,self.fields)
                entries=self.fields.get(name,[])
                if len(entries)!=1 or name in resolving or len(resolving)>=8:
                    prop=self.methods.get(self.resolve_name(key,owner,self.methods),[])
                    if len(prop)==1 and not prop[0][1]['flow']['args']:
                        result,risky=invoke(('prop',key),*prop[0],{})
                        uncertain |= risky
                        return result
                    return HOLE
                p,f=entries[0]
                used_fields.append(dict(file=p,method=name,line=f['line']))
                uncertain |= not f['frozen']
                resolving.add(name)
                try:return val(f['expr'])
                finally:resolving.remove(name)
            if tag=='+':
                parts=[]
                size=0
                for part in x[1]:
                    chunk=val(part)
                    size+=len(chunk)
                    if size>MAX_SQL:raise ValueError('SQL 超過 128 Ki 字元')
                    parts.append(chunk)
                return ''.join(parts)
            if tag=='new':
                return val(x[2][0]) if x[1]=='StringBuilder' and x[2] and x[2][0][0]!='?' else '' if x[1]=='StringBuilder' else HOLE
            if tag!='call':return HOLE
            key=x[1]
            base,_,last=key.rpartition('.')
            method=last.casefold()
            if method=='clear':return ''
            if method in BUILDERS or method=='tostring':
                prefix=val(x[3]) if x[3][0]!='?' else val(['v',base])
                if method=='tostring':return prefix
                parts=[val(expr) for expr in x[2]]
                extra=format_text(parts) if method=='appendformat' else parts[0] if parts else ''
                return bounded(prefix+extra+('\n' if method=='appendline' else ''))
            if key.casefold() in ('string.concat','system.string.concat'):
                return bounded(''.join(val(a) for a in x[2]))
            if key.casefold() in ('string.format','system.string.format'):
                return format_text([val(a) for a in x[2]])
            full=self.resolve_name(key,owner,self.methods)
            options=[(p,r) for p,r in self.methods.get(full,[]) if len(r['flow']['args'])==len(x[2])]
            link=x[5] if len(x)>5 else None
            if link:
                bound=self.bound.get((link['path'] or path,link['offset']))
                if bound:options=[bound]
                uncertain |= link['dispatch']
            if len(options)!=1:return HOLE
            p,m=options[0]
            values=[val(a) for a in x[2]]
            sig=full,p,m.get('offset',m['start']),tuple(values)
            if sig not in seen_calls:
                params={named or k:v for named,k,v in zip(x[4],m['flow']['args'],values)}
                seen_calls[sig]=invoke(sig,p,m,params)
            answer,risky=seen_calls[sig]
            uncertain |= risky
            return answer

        assigned={}
        command=False
        chained=set()
        for op in ops:
            mode,k,x=op['mode'],op['key'],op['expr']
            base,_,method=k.rpartition('.')
            short=method.casefold().removesuffix('async')
            uncertain=op['conditional'] or bool(conditions)
            used_fields.clear()
            sink=mode=='sql'
            if mode=='call':
                sink=bool(x[2]) and (short in SINKS or k.casefold() in self.wrappers or short in self.wrappers)
                if sink:
                    pos=next((i for i,n in enumerate(x[4]) if n.lower() in ('sql','commandtext','query','strsql')),0)
                    x=x[2][pos]
                elif short in BUILDERS:
                    receiver=x
                    while receiver[0]=='call' and receiver[3][0]=='call':receiver=receiver[3]
                    base=receiver[1].rpartition('.')[0]
                    if base in env:
                        # Commit the outer chain once, ignoring its child calls.
                        if (base,op['line']) in chained:continue
                elif self.resolve_name(k,owner,self.methods) not in self.methods and not (len(x)>5 and x[5]):
                    # Unregistered APIs remain visible, but logging/display never proves execution.
                    if short not in ('concat','format','tostring'):
                        for index,arg in enumerate(x[2]):
                            try:fragment=val(arg)
                            except (ValueError,RecursionError):continue
                            if not SQL_START.match(fragment):continue
                            loc=dict(file=path,line=op['line'],method=row['name'],target=k)
                            rec=sql_site(fragment,loc,trace,True)
                            rec.update(audit_only=True,argument=index+1,conditions=conditions.copy(),status='candidate' if rec['refs'] else 'unresolved')
                            rec['reasons']=['未登錄的 SQL 參數，請確認元件用途與位置']+rec['reasons'][1:]
                            self.by_site[path,op['line'],k,row['name']].setdefault((fragment,index),rec)
                    continue
            problem=''
            try:answer=val(x)
            except (ValueError,RecursionError) as exc:
                answer=HOLE
                problem=str(exc)[:120]
            if sink:
                command=True
                loc=dict(file=path,line=op['line'],method=row['name'],target=k)
                record=sql_site(answer,loc,trace+used_fields[:8],uncertain,short in DB_PROC or k.casefold() in self.wrappers or short in self.wrappers)
                record['conditions']=conditions.copy()
                if problem:record['reasons'].append(problem)
                bucket=self.by_site[path,op['line'],k,row['name']]
                if len(bucket)<64:
                    key=(answer,record['status'],op.get('at'),tuple((v['file'],v['line']) for v in trace))
                    if key in bucket:
                        # Independent branches do not create more executions of this sink.
                        bucket[key]['conditions']=[label for label in bucket[key]['conditions'] if label in conditions]
                    else:bucket[key]=record
            elif mode in ('set','append'):
                before=env.get(k,HOLE)
                if mode=='append':
                    answer=before+answer if len(before)+len(answer)<=MAX_SQL else HOLE
                    uncertain |= k in evolving
                env[k]=answer
                assigned[k]=op['line']
                if uncertain:evolving.add(k)
                else:evolving.discard(k)
            elif mode=='call' and short in BUILDERS and base in env:
                env[base]=answer
                if uncertain:evolving.add(base)
                if x[3][0]=='call':chained.add((base,op['line']))
            elif mode=='return':returns.append((answer,uncertain))
        if not command:
            for key,n in assigned.items():
                value=env[key]
                if not SQL_START.match(value):continue
                loc=dict(file=path,line=n,method=row['name'],target=key)
                rec=sql_site(value,loc,trace,False)
                rec['status']='candidate' if rec['refs'] else 'unresolved'
                rec['reasons'].append('SQL 字串未追蹤到資料庫呼叫')
                for ref in rec['refs']:
                    spelling=re.search(r'(?<![\w$#])'+re.escape(ref['name'])+r'(?![\w$#])',value,re.I)
                    if spelling:ref['name']=spelling[0]
                self.by_site[path,n,key,row['name']].setdefault((value,()),rec)
        # Once a guarded return on the selected path has run, a trailing
        # fallback return cannot replace its value.
        if returns:return returns[0]
        return HOLE,True

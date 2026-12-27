"""Conservative static recognition of Delphi calls that carry SQL. Never runs SQL."""
import re
import delphi
import dataflow
import plsql

def verdict(call):
    words=re.sub(r'([a-z])([A-Z])',r'\1 \2',call).lower()
    if re.search(r'\b(?:log|logging|logger|trace|tracer|debug|metrics|print|preview|format|audit|display|show|cache|record|writelog)\b',words) or call.lower().endswith(('.add','.append')):
        return 'SINK'
    return 'REVIEW'

def validate(rules,wrappers):
    if not isinstance(rules,list) or len(rules)>64:raise ValueError('規則必須為 JSON 陣列，最多 64 筆。')
    seen={x.casefold() for x in wrappers}
    ids=set()
    for r in rules:
        if not isinstance(r,dict) or set(r)!={'id','call','sql_arg','service','mode'}:
            raise ValueError('每筆規則需包含 id、call、sql_arg、service、mode。')
        if any(not isinstance(r[k],str) or not r[k].strip() or len(r[k])>100 for k in ['id','call','service','mode']):
            raise ValueError('規則名稱、方法、服務及模式皆為必填文字。')
        if not re.fullmatch(r'\w+(?:\.\w+)*',r['call']) or r['call'].casefold() in seen or r['id'] in ids:
            raise ValueError('規則 ID 或方法重複，或方法格式不符。請勿與程序呼叫元件重複。')
        if type(r['sql_arg'])!=int or not 1<=r['sql_arg']<=32 or r['mode'] not in ('QUERY','WRITE','AUTO'):
            raise ValueError('sql_arg 從 1 開始，mode 限 QUERY、WRITE 或 AUTO。')
        if verdict(r['call'])=='SINK':raise ValueError('疑似非執行用途，不能指定為 SQL 執行規則。')
        seen.add(r['call'].casefold())
        ids.add(r['id'])
    return {r['call'].casefold():r for r in rules}

def args_of(body,i):
    level=0
    start=i+1
    args=[]
    for n in range(start,len(body)):
        k=body[n].key
        if k==';':break
        if k==')' and level==0:return args+[body[start:n]],n
        if k in ('(','['):level+=1
        if k in (')',']'):level-=1
        if k==',' and not level:
            args.append(body[start:n])
            start=n+1
    return [],i

def literal(tokens,known):
    if not tokens or len(tokens)%2==0:return None
    if len(tokens)==3 and tokens[1].key=='.' and tokens[2].key=='text':
        return known.get(tokens[0].key+'.text')
    parts=[]
    start=tokens[0].line
    for i,t in enumerate(tokens):
        if i%2:
            if t.key!='+':return None
        elif t.key in known:
            text,line=known[t.key]
            start=min(start,line)
            parts.append(text)
        elif t.text.startswith("'") and t.text.endswith("'"):
            parts.append(t.text[1:-1].replace("''","'"))
        else:return None
    if sum(map(len,parts))>1000000:return None
    return ''.join(parts),start

def identify(text):
    try:
        tokens=list(plsql._tokens(text))
    except ValueError:return None,[]
    keys=[t.key for t in tokens]
    if keys and keys[-1]==';':keys.pop();tokens.pop()
    if not keys or keys[0] not in ('SELECT','UPDATE','DELETE','INSERT'):return None,[]
    op=keys[0]
    if ';' in keys or any(k in ('@','WITH','RETURNING','UNION','MERGE','INTERSECT','MINUS') for k in keys) or keys.count('SELECT')>1:
        return op,[]
    if op!='SELECT' and 'SELECT' in keys:return op,[]
    out={'edges':[],'gaps':[]}
    plsql._effects(tokens,'sql','sql',out,[])
    if out['gaps']:return op,[]
    effects=[(e['kind'],e['dst']) for e in out['edges']]
    if op=='DELETE':effects=[k for k in effects if k[0]=='DELETES']
    required={'SELECT':'READS','UPDATE':'UPDATES','INSERT':'INSERTS','DELETE':'DELETES'}
    if not any(e[0]==required[op] for e in effects):return op,[]
    return op,effects

def track(part,known):
    """Keep a small straight-line string environment. Forget it at unknown writes."""
    if not part:return
    keys=[x.key for x in part]
    if len(part)>=3 and delphi._IDENT.fullmatch(part[0].text):
        k=keys[0]
        if keys[1]==':=':
            val=literal(part[2:],known)
            if val:
                known[k]=val
                return
        if keys[1:3]==['.','clear'] and keys[3:] in ([],['(',')']):
            known[k+'.text']=('',part[0].line)
            return
        if keys[1:4]==['.','add','('] and keys[-1]==')' and k+'.text' in known:
            val=literal(part[4:-1],known)
            old,line=known[k+'.text']
            if val and len(old)+len(val[0])<1000000:
                known[k+'.text']=(old+val[0]+'\n',min(line,val[1]))
                return
    known.clear()

def calls(lines,skip,routines=None):
    ignore=lambda *a:None
    for path,src in lines.items():
        if not path.lower().endswith('.pas'):continue
        text='\n'.join(src)
        conditional=bool(re.search(r'\{\s*\$\s*(?:if|include|i\b)|\(\*\s*\$\s*(?:if|include|i\b)',text,re.I))
        bodies=delphi._methods(delphi._lex(text,ignore),ignore,ignore) if routines is None else (
            (m.symbol,m.body) for m in routines if m.path==path)
        for name,body in bodies:
            known={}
            stmt=1
            for i,t in enumerate(body):
                if t.key==';':
                    track(body[stmt:i],known)
                    stmt=i+1
                    continue
                if t.key in ('if','case','for','repeat','with','while','try','except','else','then','begin','end','goto'):known.clear()
                if not delphi._IDENT.fullmatch(t.text) or (i and body[i-1].key=='.'):continue
                j=i+1
                while j+1<len(body) and body[j].key=='.' and delphi._IDENT.fullmatch(body[j+1].text):j+=2
                if j>=len(body) or body[j].key!='(':continue
                call=''.join(x.text for x in body[i:j])
                if call.lower().startswith('self.'):call=call[5:]
                key=call.casefold()
                if key.endswith('.add') and key[:-4]+'.text' in known:continue
                if key in skip:
                    known.clear()
                    continue
                args,last=args_of(body,j)
                if not args or not any(args):continue
                at=dict(src=name,path=path,start=t.line,end=body[last].last)
                values=[]
                for arg in args:
                    raw=literal(arg,known)
                    shape='variable' if len(arg)==1 and arg[0].key in known else 'literal'
                    if len(arg)>1:shape='list' if arg[-1].key=='text' else 'concat'
                    if not raw:
                        hint=any(a.text.startswith("'") and re.match(r"'\s*(?:select|update|insert|delete)\b",a.text,re.I) for a in arg)
                        values.append(dict(sql=None,start=t.line,shape='dynamic',op=None,effects=[],hint=hint))
                    else:
                        sql,line=raw
                        op,eff=identify(sql)
                        values.append(dict(sql=sql,start=line,shape=shape,op=op,effects=eff,hint=bool(op)))
                yield at,call,key,values,conditional
                known.clear()

def scan(lines,cfg,observations=None,analysis=None,flows=None):
    rules=validate(cfg.get('patterns',[]),cfg['wrappers'])
    scoped={(r['call'].casefold(),r['arity']):r for r in cfg.get('reviewed',[])}
    skip={n.casefold() for n in cfg['wrappers']}
    found={}
    links=[]
    gaps=[]
    # Cache call sites only for methods with SQL evidence or a selected rule.
    grouped={}
    engine=analysis or dataflow.Analysis(lines,cfg,identify).analyze()
    if flows is None:flows=[]
    blocked={m.path for m in engine.methods if m.blocked}
    events=engine.events[:]
    # In complex bodies retain directly visible calls. Avoid speculative branch propagation.
    if blocked:
        ranges=[m for m in engine.methods if m.blocked]
        for ev in calls({k:lines[k] for k in blocked},skip,ranges):
            at,call,key,values,cond=ev
            m=next((r for r in ranges if r.path==at['path'] and r.symbol==at['src'] and r.start<=at['start']<=r.end),None)
            if not m:continue
            for v in values:
                if v['shape']!='literal' or cond or any(t.key in ('if','case','exit','for','repeat','while') for t in m.body):v.update(sql=None,op=None,effects=[],shape='dynamic',error=m.blocked)
                v['trace']=[dict(path=m.path,line=at['start'],symbol=m.symbol,kind='sink',detail=call)]
            events.append(ev)
    for at,call,key,values,conditional in events:
        signature=(key,len(values))
        rule=scoped.get(signature) or rules.get(key)
        match=[i for i,v in enumerate(values,1) if v['hint']]
        if not match and not rule and not any(v['shape']=='dynamic' for v in values):continue
        if observations is not None:
            group=grouped.setdefault(signature,dict(call=call,arity=len(values),sites=[],seen=False))
            group['seen'] |= bool(match or rule)
            args=[]
            for pos,v in enumerate(values,1):
                if not v['hint'] and v['shape']!='dynamic' and (not rule or rule['sql_arg']!=pos):continue
                args.append(dict(pos=pos,op=v['op'],shape=v['shape'],start=v['start'],
                                 effects=[] if conditional else v['effects'],hint=v['hint'],trace=v.get('trace',[]),error=v.get('error','')))
            group['sites'].append(dict(at,args=args,conditional=conditional))
        def warn(reason):
            gaps.append(dict(at,reason=call+' · '+reason))
        for pos,v in enumerate(values,1):
            if not v['hint'] and not (rule and rule['sql_arg']==pos):continue
            state='PENDING'
            why=v.get('error','')
            if verdict(call)=='SINK' or (rule and rule['mode']=='IGNORE'):
                state='EXCLUDED';why='已排除或可能僅記錄 SQL'
            elif len(match)>1:
                state='UNRESOLVED';why='多個參數含 SQL'
            elif not v['effects'] or conditional:
                state='UNRESOLVED';why=why or '語法或目標物件無法確認'
            elif rule:
                if rule['sql_arg']!=pos or rule['mode'] not in ('AUTO','QUERY' if v['op']=='SELECT' else 'WRITE'):
                    state='UNRESOLVED';why='參數位置或 SQL 操作與規則不符'
                else:state='LINKED'
            flow_id='F%04d'%(len(flows)+1)
            v['flow_id']=flow_id
            flows.append(dict(id=flow_id,route=at.get('route',[]),arity=len(values),src=at['src'],path=at['path'],line=at['start'],call=call,
                arg=pos,state=state,reason=why,sql=v['sql'],template=v.get('template',False),
                operation=v['op'],effects=v['effects'],rule_id=rule['id'] if rule else None,
                service=rule['service'] if rule else None,steps=v.get('trace',[]),conditions=[s['detail'] for s in v.get('trace',[]) if s['kind']=='branch']))
        if rule and (verdict(call)=='SINK' or rule['mode']=='IGNORE'):continue
        if rule and len(values)<rule['sql_arg']:
            warn('SQL 參數位置超出範圍。')
            continue
        if rule and len(match)>1:
            warn('多個參數含有 SQL，請核對實際傳送位置。')
            continue
        for pos,v in enumerate(values,1):
            if rule and pos!=rule['sql_arg']:continue
            if v['sql'] is None or conditional:
                if rule or v['hint']:warn('動態 SQL 或來源未確認。'+v.get('error',''))
                continue
            op,effects=v['op'],v['effects']
            if not rule:
                if op and effects:
                    item=found.setdefault((key,pos,op),dict(call=call,sql_arg=pos,operation=op,hits=0,examples=[]))
                    item['hits']+=1
                    if len(item['examples'])<5:item['examples'].append(dict(at))
                continue
            if not effects:
                warn('SQL 類型或語法未支援，未建立資料關聯。')
                continue
            if rule['mode'] not in ('AUTO','QUERY' if op=='SELECT' else 'WRITE'):
                warn('SQL 操作 '+op+' 與規則 '+rule['mode']+' 不符。')
                continue
            for kind,dst in effects:
                links.append(dict(at,kind=kind,dst=dst,bridge=rule,call_line=at['start'],sql=v['sql'],
                                  operation=op,flow_id=v['flow_id'],evidence_start=min(at['start'],v['start'])))
    if observations is not None:
        for g in grouped.values():
            if not g.pop('seen'):continue
            for site in g['sites']:
                first=min([site['start']]+[a['start'] for a in site['args'] if a['hint']])
                site['first']=max(first,site['end']-11)
                source=lines[site['path']]
                site['excerpt']='\n'.join(source[site['first']-1:site['end']])[:1200]
            observations.append(g)
    return links,gaps,list(found.values())

"""Bounded Delphi patterns. No repository-specific identifiers or line numbers."""
import re
from collections import defaultdict
from parser_port import TOK

def site(p,n,end=None):
    return dict(path=p,start=n,end=end or n)

def labels(lines,db):
    # Resolve captions only in the same DFM object as an already bound event.
    bound={(p,n):(target,v) for target,v,p,n in db.execute(
        'select b.target,b.evidence_id,e.path,e.start_line from binding b join evidence e on e.id=b.evidence_id')}
    for p,body in lines.items():
        if not p.lower().endswith('.dfm'):continue
        stack=[]
        for n,s in enumerate(body,1):
            t=s.strip()
            if re.match(r'(?i)(object|inherited|inline)\s+\w+\s*:',t):stack.append([len(s)-len(s.lstrip()),'',[]])
            if not stack:continue
            indent=len(s)-len(s.lstrip())
            if indent==stack[-1][0]+2:
                m=re.fullmatch(r"(?i)Caption\s*=\s*'((?:[^']|'')+)'",t)
                if m:stack[-1][1]=m[1].replace("''","'")
                if (p,n) in bound:stack[-1][2].append(bound[p,n])
            if t.lower()=='end' and indent==stack[-1][0]:
                _,caption,events=stack.pop()
                if caption:
                    for target,v in events:db.execute('INSERT INTO ui_label VALUES(?,?,?)',(target,caption,v))

def enrich(lines,symbols,db,evidence,new,link,gap):
    labels(lines,db)
    clean={};parents=defaultdict(set)
    for p,body in lines.items():
        if not p.lower().endswith('.pas'):continue
        def mask(m):
            if m[0].startswith("'"):return "'"+'_'*(len(m[0])-2)+"'"
            return re.sub('[^\n]',' ',m[0])
        src=TOK.sub(mask,'\n'.join(body))
        clean[p]=src.split('\n')
        for sub,base in re.findall(r'(?i)\b(\w+)\s*=\s*class\s*\(\s*(\w+)\s*\)',src):
            parents[sub.lower()].add(base.lower())
    methods=defaultdict(list);getters=defaultdict(list);sets=defaultdict(list)
    factories=defaultdict(list);calls=[];errs=defaultdict(int)
    for (p,full),entries in symbols.items():
        if p not in clean or '.' not in full:continue
        owner,fn=full.rsplit('.',1)
        for x,cid in entries:
            methods[owner,fn].append(cid)
            start=x['start'];body=clean[p][start-1:x['end']]
            if not body:continue
            header=re.search(r'(?i)function\s+[\w.]+\(\s*(?:(?:const|var)\s+)?(\w+)\s*:\s*\w+\s*\)',body[0])
            selector=None;branch=None;guard=None
            for n,s in enumerate(body,start):
                t=s.strip();low=t.lower()
                if not t:continue
                if low.startswith('case '):
                    case=re.match(r'(?i)case\s+([\w.]+)\s+of',t)
                    selector=case[1].lower().split('.')[-1] if case else None
                    branch=None
                elif re.fullmatch(r'(?i)\w+:\s*(?:begin)?',t) and selector:
                    branch=(selector,t.split(':')[0],n)
                elif low in ('end;','else','end'):branch=None
                if branch and low.startswith('result'):
                    m=re.fullmatch(r'(?i)Result\s*:=\s*(\w+)\.Create\s*\(.*\);',t)
                    if m:factories[branch[0],branch[1].lower()].append((m[1].lower(),site(p,branch[2],n)))
                if branch and ':=' in s and '[' in s:
                    m=re.fullmatch(r"(?i)\s*(\w+)\[(\w+)\]\s*:=\s*'_*'\s*;\s*",s)
                    if m:
                        prefix=lines[p][n-1][s.index("'")+1:s.rindex("'")]
                        if re.fullmatch(r'(?i)(?:TRUNCATE(?:\s+TABLE)?|DELETE\s+FROM)\s+',prefix):
                            sets[owner,m[1].lower(),m[2].lower()].append((branch,cid,prefix,site(p,n)))
                if header and low.startswith('result'):
                    m=re.fullmatch(r'(?i)Result\s*:=\s*(\w+)\[(\w+)\];',t)
                    if m and m[2].lower()==header[1].lower():getters[owner,fn].append((cid,m[1].lower()))
                if '.query' in low or '.execsql' in low or '.execute' in low:
                    m=re.fullmatch(r'(?i)(\w+)\.(Query|Execute|ExecSQL)\(\s*\1\.(\w+)\(\s*(\w+)\s*\)\s*\+\s*([\w.]+)\s*\);',t)
                    if m:
                        types=re.findall(r'(?im)^\s*'+re.escape(m[1])+r'\s*:\s*(\w+)\s*;', '\n'.join(body[:n-start]))
                        if len(types)==1:calls.append((cid,types[0].lower(),m.groups(),site(p,n)))
                if low.startswith('if '):
                    g=re.fullmatch(r'(?i)if\s+(.+?)\s+then(?:\s+begin)?',t)
                    guard=(g[1],n) if g and "'" not in t else None
                elif low in ('end;','else','end') or (guard and n-guard[1]>6):guard=None
                if low.startswith('raise '):
                    m=re.fullmatch(r'(?i)raise\s+(\w+)\.Create\(\s*([\w.]+)(?:\(\))?\s*\);',t)
                    if m:
                        name=m[1]+' · '+m[2];errs[cid,name]+=1
                        ev=evidence(site(p,n));ordinal=errs[cid,name]
                        target=new('ERROR',['DELPHI',cid,name,ordinal],name,ev)
                        db.execute('INSERT INTO error_card VALUES(?,?,?,?,?,?)',(target,'DELPHI_RAISE',None,None,guard[0] if guard else None,ordinal))
                        link(cid,'RAISES',target,ev,m[2])
            selector=None
    def dispatch(src,dst,at,ev,literal):
        """The configured route replaces the plain call found at the same line."""
        db.execute("""DELETE FROM edge WHERE src=? AND kind='CALLS' AND dst=? AND evidence_id IN
                      (SELECT id FROM evidence WHERE path=? AND start_line=?) AND evidence_id<>?""",(src,dst,at['path'],at['start'],ev))
        link(src,'CALLS',dst,ev,literal,'CANDIDATE')
    for entry,owner,expr,call in calls:
        receiver,api,fn,key,table=expr
        gets=getters[owner,fn.lower()]
        if len(gets)!=1:
            gap(call,'SQL 設定存取方法無法唯一解析 '+fn);continue
        getter,field=gets[0]
        options=sets[owner,field,key.lower()]
        if not options:
            gap(call,'無法確認設定鍵對應的 SQL 前綴 '+key);continue
        call_ev=evidence(call)
        dispatch(entry,getter,call,call_ev,fn+'('+key+')')
        for (selector,branch,_),config,prefix,assign in options:
            candidates=[(c,v) for c,v in factories[selector,branch.lower()] if parents[c]=={owner}]
            if len(candidates)!=1 or sum(1 for opt in options if opt[0][:2]==(selector,branch))!=1:
                gap(assign,'設定分支或建構函式不唯一 '+branch);continue
            impl,factory=candidates[0];dest=methods[impl,api.lower()]
            if len(dest)!=1:
                gap(call,'SQL 執行目標不唯一 '+branch);continue
            executor=dest[0];config_ev=evidence(assign);factory_ev=evidence(factory)
            link(getter,'LOOKUP',config,config_ev,branch+' · '+key+' · '+prefix.strip(),'CANDIDATE')
            dispatch(entry,executor,call,call_ev,branch+' · '+api)
            scope=f"{call['path']}:{call['start']} / {key} / {branch}"
            name='{'+table+'} · '+branch
            ref=new('DATA',['DYNAMIC',scope,name],name,call_ev)
            db.execute('INSERT INTO data_card VALUES(?,?,?,?,?,?)',(ref,name,None,'DYNAMIC','UNRESOLVED',scope))
            op='TRUNCATES' if prefix.upper().startswith('TRUNCATE') else 'DELETES'
            eid=link(entry,op,ref,call_ev,prefix+'{'+table+'}','CANDIDATE')
            db.execute('INSERT INTO sql_call VALUES(?,?,?,?,?,?,?,?)',(eid,'delphi.indexed-prefix.v1',branch,receiver+'.'+api,1,call['start'],op,prefix+'{'+table+'}'))
            db.execute('INSERT INTO sql_route VALUES(?,?,?,?,?,?,?,?,?,?,?)',(entry,getter,config,executor,ref,branch,key,prefix,call_ev,config_ev,factory_ev))

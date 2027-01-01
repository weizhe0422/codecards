"""Derived, reviewable evidence for one snapshot. No network or code execution."""
import hashlib,json,re
from collections import defaultdict,Counter,deque
from pathlib import Path
from xml.etree import ElementTree
import columns6,oracle_sql,sql_quality

SQL=re.compile(r'\b(SELECT|MERGE\s+INTO|INSERT\s+INTO|UPDATE\s+["\w.]+(?:\s+\w+)?\s+SET|DELETE\s+FROM|EXECUTE\s+IMMEDIATE|DBMS_SQL\.PARSE)\b',re.I)
RULE=re.compile(r'\b(if|else\s+if|elsif|when|case|switch)\b\s*([^{};]+)',re.I)
EVENT=re.compile(r'\b(BeginTransaction|StartTransaction|Commit(?:Async)?|Rollback(?:Async)?|SAVEPOINT|TransactionScope|BEGIN\s+TRANSACTION|SET\s+TRANSACTION)\b',re.I)
HANDLER=re.compile(r'\b(catch|except|when\s+others|finally|raise_application_error|throw|raise|ShowMessage|MessageDlg|MessageBox\.Show|LogError)\b',re.I)
INTERFACE=re.compile(r'\[(Http(?:Get|Post|Put|Delete|Patch)|Route)\s*(?:\(\s*"([^"]*)")?|\b([\w.]+\.(?:GetAsync|PostAsync|SendAsync|PutAsync|DeleteAsync|Publish|SendMessage|InvokeAsync|CallWebService))\s*\(',re.I)
SETTING=re.compile(r'''(?:AppSettings|ConnectionStrings|configuration|config|GetEnvironmentVariable|GetSection|ReadString|ReadInteger|ReadBool)\s*[\[(]\s*['"]([^'"]+)''',re.I)
def digest(*v):
    return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:28]

def settings(aux):
    """Only the key and its position are retained. Do not serialize values."""
    for p,text in sorted(aux.items()):
        if p.lower().endswith('.ini'):
            group=''
            for i,line in enumerate(text.splitlines(),1):
                line=line.strip()
                if line.startswith('['):group=line.strip('[]')
                elif '=' in line and not line.startswith((';','#')):
                    yield p,i,line.split('=',1)[0].strip(),group
        elif p.lower().endswith(('.config','.xml')) and '<!DOCTYPE' not in text.upper():
            try:root=ElementTree.fromstring(text)
            except ElementTree.ParseError:continue
            for node in root.iter():
                name=node.get('key') or (node.get('name') if node.tag in ('setting','add','connectionString') else None)
                if name and len(name)<160:
                    idx=text.find(name)
                    yield p,1+text.count('\n',0,max(0,idx)),name,node.tag

def build(doc,extra,files,sql,flows):
    scope=doc['scope']
    evidence={e['id']:e for e in doc['evidence']}
    cards={c['id']:c for c in doc['cards']}
    graph={};edges={};problems=[];signal=set();matched=set()
    def gap(p,n,reason,group='audit'):
        problems.append(dict(file=p,line=n,reason=reason,group=group))
    def node(kind,name,p,n,owner='',status='candidate',**extra):
        key=digest(kind,name,p,n,owner)
        if key not in graph:
            graph[key]=dict(id=key,kind=kind,name=name,file=p,line=n,status=status,**extra)
        return key
    def link(a,k,b,p,n,status='candidate',detail=''):
        if not a or not b:return
        edges[a,k,b,p,n,detail]=dict(src=a,kind=k,dst=b,file=p,line=n,status=status,detail=detail)
    dictionary=columns6.Dictionary(extra.get('codecards.catalog.json'),scope)
    for problem in dictionary.problems:gap('codecards.catalog.json',1,problem,'dictionary')
    methods=defaultdict(list);lookup=defaultdict(list);tables=defaultdict(list);incoming=set()
    adjacency=defaultdict(list);handlers=defaultdict(list);rules=defaultdict(list)
    for c in cards.values():
        ev=evidence[c['evidence_id']];p=ev['path'];n=ev['start_line'];key=c['id']
        graph[key]=dict(id=key,kind=c['type'],name=c['name'],file=p,line=n,end=ev['end_line'],
            status='reference' if c['type']=='DATA' else 'source',uid=c['uid'],fields=c['fields'])
        if c['type']=='CODE':
            methods[p].append((n,ev['end_line'],key));lookup[p,c['name'].casefold()].append(key)
        elif c['type']=='DATA':
            # The text that names a table can stand in a form file. Its reader is still the unit.
            for place in dict.fromkeys((p,c['fields']['reference_scope'])):tables[place,c['name'].upper()].append(key)
            paths,notes=dictionary.resolve(c['name'])
            if paths:graph[key]['dictionaryPaths']=paths
            if notes:graph[key]['resolutionNotes']=notes
            if dictionary.items:
                for text in notes:gap(p,n,text,'dictionary')
                for path in paths:
                    prev=key
                    for part in path:
                        obj=node('OBJECT',part,'codecards.catalog.json',1,status='catalog',objectType=dictionary.items[part]['type'])
                        link(prev,'RESOLVES_TO',obj,'codecards.catalog.json',1,'catalog')
                        prev=obj
    def owner(p,name,n):
        matches=[k for k in lookup[p,name.casefold()] if graph[k]['line']<=n<=graph[k]['end']]
        return matches[0] if len(matches)==1 else ''
    system=node('SYSTEM',scope['system'],'',0,status='snapshot',revision=scope['revision'],fab=scope['fab'])
    for e in doc['edge']:
        ev=evidence[e['evidence_id']];a=e['src'];b=e['dst'];kind=e['kind']
        link(a,kind,b,ev['path'],ev['start_line'],e['resolution'].lower(),e.get('literal') or '')
        if kind in ('CALLS','DB_CALL'):
            incoming.add(b);adjacency[a].append(b)
            if kind=='DB_CALL':
                face=node('INTERFACE',cards[b]['name'],ev['path'],ev['start_line'],a,protocol='database')
                link(a,'INVOKES',face,ev['path'],ev['start_line'])
                link(face,'TARGET',b,ev['path'],ev['start_line'])
    definitions=defaultdict(list)
    for p,n,key,section in settings(extra):
        if not key:continue
        definitions[key.casefold()].append(node('CONFIG',key,p,n,status='source',section=section))
    entries=defaultdict(list)
    for b in doc['binding']:
        ev=evidence[b['evidence_id']]
        entries[b['target']].append((b['event'],ev['path'],ev['start_line']))
    for p,items in methods.items():
        lines=files.get(p,'').splitlines()
        for start,end,key in items:
            c=cards[key];last_rule=None;transaction=None;writes=[]
            if c['fields']['kind']=='component':continue        # SQL of a form, not a step or an entry
            for n in range(start,min(end,len(lines))+1):
                raw=lines[n-1].strip()
                if not raw or raw.startswith(('--','//','/*','*','(*')):continue
                masked=re.sub(r'''(?:"(?:\\.|[^"])*"|'(?:''|[^'])*')''','?',raw).split('//')[0].split('--')[0]
                guard=RULE.search(masked)
                if guard:
                    text=raw[guard.start():].split('{',1)[0].split(';',1)[0][:220]
                    last_rule=node('RULE',text,p,n,key,origin='control flow')
                    link(key,'CHECKS',last_rule,p,n)
                    rules[key].append(last_rule)
                for m in INTERFACE.finditer(raw):
                    if m.group(1) and not raw.startswith('['):continue
                    face=(m.group(3) or m.group(1)+' '+(m.group(2) or c['name'])).split('?')[0]
                    dest=node('INTERFACE',face,p,n,key,protocol='call' if m.group(3) else 'HTTP')
                    link(key,'INVOKES' if m.group(3) else 'EXPOSES',dest,p,n)
                    if not m.group(3):entries[key].append((face,p,n))
                for m in SETTING.finditer(raw):
                    name=m.group(1)
                    if 'read' in m.group(0).lower():
                        rest=re.match(r'''['"]\s*,\s*['"]([^'"]+)''',raw[m.end():])
                        if rest:name=rest.group(1)
                    targets=definitions.get(name.casefold(),[])
                    if len(targets)!=1:
                        targets=[node('CONFIG',name,p,n,key)]
                        gap(p,n,'Unresolved configuration key · '+name,'config')
                    for target in targets:link(key,'USES_SETTING',target,p,n)
                for m in HANDLER.finditer(masked):
                    role=m.group(1).upper()
                    item=node('EXCEPTION',role,p,n,key)
                    link(key,'ERROR_STEP',item,p,n)
                    if role in ('CATCH','EXCEPT','WHEN OTHERS','FINALLY'):handlers[key].append(item)
                    if last_rule:link(last_rule,'MAY_TRIGGER',item,p,n)
                for m in EVENT.finditer(masked):
                    role=m.group(1).upper()
                    step=node('TRANSACTION',role,p,n,key)
                    link(key,'BOUNDARY',step,p,n,'source')
                    if transaction:link(transaction,'NEXT_BOUNDARY',step,p,n)
                    transaction=step
            if key not in incoming and not entries[key]:
                entries[key].append((c['name'],p,start))
            if not entries[key] and re.search(r'\b(public|published)\b',c['fields'].get('signature_raw') or '',re.I):
                entries[key].append((c['name'],p,start))
    for e in doc['edge']:
        a,b=e['src'],e['dst'];ev=evidence[e['evidence_id']];p=ev['path'];n=ev['start_line']
        if e['kind']=='RAISES':
            guard=cards[b]['fields'].get('guard_raw')
            if guard:
                rule=node('RULE',guard,p,n,a,origin='exception guard')
                link(a,'CHECKS',rule,p,n);link(rule,'ON_TRUE',b,p,n)
            for dest in handlers[a]:link(b,'POSSIBLE_HANDLER',dest,p,n)
        if e['kind'] in ('CALLS','DB_CALL'):
            for dest in handlers[a]:link(b,'ERROR_TO_CALLER',dest,p,n)
    # Build components from observed entries. Select a representative for a closed call cycle.
    reached=set()
    def process(key,title,p,n):
        f=node('FEATURE',title,p,n,key);pr=node('PROCESS',title,p,n,key)
        link(system,'FEATURE',f,p,n);link(f,'PROCESS',pr,p,n);link(pr,'STARTS_AT',key,p,n)
        q=deque([(key,0)]);seen=set()
        while q and len(seen)<96:
            k,h=q.popleft()
            if k in seen:continue
            seen.add(k);reached.add(k)
            if h:link(pr,'REACHES',k,graph[k]['file'],graph[k]['line'],detail='depth '+str(h))
            if h<12:q.extend((child,h+1) for child in adjacency[k] if child not in seen)
            elif adjacency[k]:graph[pr]['limited']=True
        if q:graph[pr]['limited']=True
        graph[pr]['methods']=len(seen)
    for k,values in list(entries.items()):
        for title,p,n in dict.fromkeys(values):process(k,title,p,n)
    for k,c in cards.items():
        if c['type']=='CODE' and c['fields']['kind']!='component' and k not in reached:
            process(k,c['name'],graph[k]['file'],graph[k]['line'])
    statements = [r for r in sql if not r.get('text_role')]
    text_sites = set()
    for row in sql:
        if not row.get('text_role'):
            continue
        p,n = row['file'],row['line']
        text_sites.add((p,n,row['target'].lower()))
        uid=node('SQL_TEXT',row['target']+' · '+row['method'],p,n,digest(row['sql']),
                 'text',sql=row['sql'],conditions=row['conditions'],purpose=row['text_role'],references=[])
        link(owner(p,row['method'],n),'HAS_SQL_TEXT',uid,p,n)

    for f in flows:
        if not f.get('sql') or f.get('state')=='EXCLUDED' or f.get('recovered'):continue
        if f['state']!='LINKED' and (f['path'],f['line'],f['call'].lower()) in text_sites:continue
        try:_,refs,notes=oracle_sql.analyze(f['sql'])
        except (ValueError,RecursionError):refs=[];notes=['Unsupported SQL']
        statements.append(dict(file=f['path'],line=f['line'],method=f['src'],target=f['call'],sql=f['sql'],
            refs=refs,status='candidate' if refs else 'unresolved',reasons=notes+([f['reason']] if f['reason'] else []),
            conditions=f['conditions'],audit_only=f['state']!='LINKED',runs=f.get('runs',[])))
    def column(name,p,n):
        table,_,col=name.rpartition('.')
        cid=node('COLUMN',name,p,n,table,table=table,column=col)
        for target in tables[p,table.upper()]:link(target,'HAS_COLUMN',cid,p,n)
        return cid
    boundaries=defaultdict(list)
    for e in edges.values():
        if e['kind']=='BOUNDARY':boundaries[e['src']].append((e['line'],e['dst']))
    locations=defaultdict(set);by_path=defaultdict(list)
    uncertain_lines=set();same=Counter()
    call=lambda r:(r['file'],r['line'],r['method'],r['target'])
    read={call(r) for r in statements if r['refs'] and not r.get('audit_only')}
    for r in statements:
        p,n=r['file'],r['line'];k=owner(p,r['method'],n)
        by_path[p].append(r)
        # An unknown path has a gap of its own. It does not undo the text that another path of the same call confirms.
        if (r.get('audit_only') or not r['refs']) and call(r) not in read:uncertain_lines.add((p,n))
        if r['refs'] and not r.get('audit_only'):
            locations[p].update([n]+r.get('lines',[]))
            for place,row in r.get('form',[]):locations[place].add(row)
        # A statement is known by its place and its text, a table link by method, operation and table.
        which=(p,n,r['method'],r['target'],r['sql']);same[which]+=1
        uid=node('QUERY',r['target']+' · '+r['method'],p,n,digest(r['sql'],same[which]),r['status'],sql=r['sql'][:131072].replace(oracle_sql.UNKNOWN,'⟨?⟩'),
                 purpose=sql_quality.classify(r),conditions=r.get('conditions',[]),reasons=r['reasons'],references=r['refs'],trace=r.get('trace',[]))
        link(k,'CANDIDATE_SQL' if r.get('audit_only') else 'USES_SQL',uid,p,n)
        for x in r.get('runs',[]):link(owner(x['file'],x['method'],x['line']),'USES_SQL',uid,x['file'],x['line'])
        for condition in r.get('conditions',[]):
            rid=node('RULE',condition,p,n,k)
            link(k,'CHECKS',rid,p,n);link(rid,'SELECTS_PATH',uid,p,n)
        if r.get('audit_only') or r['status']=='unresolved':
            gap(p,n,' · '.join(r['reasons']) or 'SQL awaiting confirmation','SQL')
            continue
        for ref in r['refs']:
            for dest in tables[p,ref['name'].upper()]:link(uid,ref['kind'],dest,p,n,r['status'])
        for at,step in reversed(boundaries[k]):
            if at<=n:link(step,'PRECEDES_SQL',uid,p,n);break
        for at,step in boundaries[k]:
            if at>=n:link(uid,'FOLLOWED_BY',step,p,n);break
        fields,notes=columns6.field_refs(r['sql'],r['refs'],dictionary)
        for note in notes:gap(p,n,note.replace(oracle_sql.UNKNOWN,'⟨?⟩'),'column')
        for field in fields:
            field['expression']=field['expression'].replace(oracle_sql.UNKNOWN,'⟨?⟩')
            dst=column(field['table']+'.'+field['column'],p,n)
            link(uid,field['role'],dst,p,n,detail=field['expression'])
            for src in field['inputs']:
                link(column(src,p,n),'VALUE_TO',dst,p,n,detail=field['expression'])
            if field['mapped']:link(dst,'CATALOG_SOURCE',column(field['mapped'],p,n),p,n,'catalog')
    # Independent lexical inventory. Signals and parsed queries use different denominators.
    for p,text in files.items():
        indexed=defaultdict(set)
        for r in by_path[p]:
            if r.get('audit_only') or not r['refs']:continue
            for ref in r['refs']:
                indexed[ref['name'].upper()].add(r['line'])
        for n,line in enumerate(text.splitlines(),1):
            if line.lstrip().startswith(('--','//','/*','*','(*')) or not SQL.search(line):continue
            signal.add((p,n))
            targets=re.findall(r'(?i)\b(?:FROM|JOIN|UPDATE|INTO|USING)\s+([A-Z][\w$#.@]*)',line)
            if (p,n) in uncertain_lines:continue
            if n in locations[p]:
                matched.add((p,n))
            elif targets and all(t.upper() in indexed for t in targets):
                matched.add((p,n))
            else:gap(p,n,'SQL text without a verified source match','inventory')
    for g in doc['gap']:gap(g['path'],g['start_line'],g['reason'],'parser')
    unique=list({(r['file'],r['line'],r['reason']):r for r in problems}.values())
    links=list(edges.values())
    if any(e['src'] not in graph or e['dst'] not in graph for e in links):raise ValueError('Dangling knowledge link')
    summary=dict(types=dict(Counter(n['kind'] for n in graph.values())),links=len(links),signals=len(signal),
        matched=len(matched),unmatched=len(signal-matched),problems=len(unique),statements=len(statements),
        unregistered=sum(bool(r.get('audit_only')) for r in statements)+sum(f['state']=='PENDING' and bool(f.get('recovered')) for f in flows))
    summary['sqlQuality']=sql_quality.summary(graph.values())
    return dict(version='6.0',scope=scope,nodes=list(graph.values()),edges=links,issues=unique,summary=summary)

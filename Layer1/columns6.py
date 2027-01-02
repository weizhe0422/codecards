"""Local Oracle object dictionary and conservative projection/assignment lineage."""
import json,re
from collections import defaultdict
import plsql,oracle_sql

_WORD=plsql.FIRST+plsql.LATER+'*'
NAME=re.compile(_WORD+r'(?:\.'+_WORD+r')*(?:@[^\W\d_][\w$#.]+)?\Z')
SKIP=oracle_sql.STOP|set('AS NULL DECODE COALESCE NVL CASE ELSE END DISTINCT COUNT MIN MAX SUM AVG CAST IN IS NOT EXISTS OR AND LIKE ASC DESC NULLS FIRST LAST TRUE FALSE SYSDATE CURRENT_TIMESTAMP ROWID ROWNUM DISTINCT ALL EXTRACT YEAR MONTH DAY INTERVAL DATE TIMESTAMP VARCHAR2 NUMBER OVER BETWEEN HAVING CONVERT WITH THEN WHEN UNION BY FOR RECURSIVE'.split())

class Dictionary:
    def __init__(self,raw,scope):
        self.items={}
        self.problems=[]
        self.owner=''
        if not raw:return
        try:
            catalog=json.loads(raw)
            for field in ('fab','db_service','environment'):
                if catalog.get(field) and catalog[field]!=scope.get(field):
                    raise ValueError('catalog scope')
            owner=catalog.get('owner','').upper()
            rows=catalog['objects']
            if not isinstance(rows,list) or len(rows)>50000:raise ValueError()
            for r in rows:
                name=r['name'].upper()
                kind=r['type'].upper()
                if kind not in ('TABLE','SYNONYM','VIEW','DBLINK','MATERIALIZED VIEW') or not NAME.fullmatch(name):raise ValueError()
                if name in self.items:raise ValueError()
                targets=r.get('sources',[]) or ([r['target']] if r.get('target') else [])
                if not isinstance(targets,list) or not all(isinstance(x,str) and NAME.fullmatch(x) for x in targets):raise ValueError()
                cols=r.get('columns',[])
                if not isinstance(cols,(list,dict)) or not all(isinstance(x,str) and NAME.fullmatch(x) for x in cols):raise ValueError()
                mapping={k.upper():v.upper() for k,v in cols.items() if isinstance(v,str) and NAME.fullmatch(v)} if isinstance(cols,dict) else {}
                self.items[name]=dict(type=kind,sources=[x.upper() for x in targets],columns=[x.upper() for x in cols],mapping=mapping)
            self.owner=owner
        except (TypeError,ValueError,KeyError,AttributeError,RecursionError):
            self.items={}
            self.problems.append('Invalid, duplicated or out-of-scope catalog')

    def key(self,name):
        if '"' in name:return name
        raw=name.upper()
        if '.' not in raw and '@' not in raw:
            if self.owner+'.'+raw in self.items:return self.owner+'.'+raw
            if raw not in self.items and 'PUBLIC.'+raw in self.items:return 'PUBLIC.'+raw
        return raw

    def describe(self,name):
        # Only transparent, single-target synonyms inherit the target's attributes.
        seen=set()
        while len(seen)<12:
            key=self.key(name)
            if key in seen:return {}
            seen.add(key)
            item=self.items.get(key,{})
            if item.get('type') not in ('SYNONYM','DBLINK') or len(item['sources'])!=1 or item['columns']:
                return item
            name=item['sources'][0]
        return {}

    def resolve(self,name,trail=()):
        key=self.key(name)
        if key in trail or len(trail)>=12:return [],['cycle / depth · '+key]
        item=self.items.get(key)
        if not item:return [],['unverified · '+key]
        if item['type']=='TABLE':return [list(trail)+( [key] )],[]
        paths=[];notes=[]
        for target in item['sources'][:64]:
            p,n=self.resolve(target,trail+(key,))
            paths.extend(p);notes.extend(n)
            if len(paths)+len(notes)>128:
                notes.append('expansion truncated');break
        if not item['sources']:notes.append('no dependency · '+key)
        return paths,notes

def parts(ts):
    depth=0;start=0
    for i,t in enumerate(ts):
        if t=='(':depth+=1
        if t==')':depth-=1
        if not depth and t==',':
            yield ts[start:i];start=i+1
    if start<len(ts):yield ts[start:]

def field_refs(text,refs,catalog):
    """Return proven or uniquely attributable names. Never guess between join partners."""
    try:
        tokens=[t.key for t in plsql._tokens(text)]
    except ValueError:return [],['lexical error']
    if not tokens or not refs:return [],[]
    sources=list(dict.fromkeys(x['name'] for x in refs if x['kind']=='READS'))
    targets=list(dict.fromkeys(x['name'] for x in refs if x['kind']!='READS'))
    alias=defaultdict(set)
    for r in refs:
        for k in (r['name'].rsplit('.',1)[-1],r.get('alias')):
            if k:alias[k].add(r['name'])
    notes=[];rows=[]
    def add(role,table,col,expr='',inputs=None):
        if not col or col in SKIP or not NAME.fullmatch(col) or oracle_sql.UNKNOWN in col:return
        mapped=catalog.describe(table).get('mapping',{}).get(col)
        a=dict(role=role,table=table,column=col,expression=expr[:320],inputs=inputs or [],mapped=mapped)
        if a not in rows:rows.append(a)
    def reads(seq,default=()):
        results=[]
        for i,t in enumerate(seq):
            before=seq[i-1] if i else ''
            after=seq[i+1] if i+1<len(seq) else ''
            if t in SKIP or not NAME.fullmatch(t) or after in ('.','(') or before in (':','AS','@') or t in alias:continue
            if before=='.' and i>=2:
                options=list(alias.get(seq[i-2],[]))
            else:
                options=list(default)
                if len(options)>1:
                    options=[s for s in options if t in catalog.describe(s).get('columns',[])]
                elif len(options)==1:
                    known=catalog.describe(options[0]).get('columns',[])
                    if known and t not in known:options=[]
            if len(options)==1:
                add('READS',options[0],t)
                results.append(options[0]+'.'+t)
            elif len(default)>1:notes.append('ambiguous column · '+t)
        return list(dict.fromkeys(results))
    def span(i,stops):
        depth=0
        for j in range(i,len(tokens)):
            t=tokens[j]
            if depth==0 and t in stops:return tokens[i:j]
            if t=='(':depth+=1
            if t==')':
                if not depth:return tokens[i:j]
                depth-=1
        return tokens[i:]
    target=targets[0] if len(targets)==1 else None
    projection=[]
    for i,t in enumerate(tokens):
        if t=='SELECT':
            seq=span(i+1,{'FROM','INTO','UNION',';'})
            projection=[]
            for expr in parts(seq):
                if expr==['*'] or expr[-2:]==['.','*']:
                    opts=sources if expr==['*'] else list(alias.get(expr[0],()))
                    for src in opts:
                        cols=catalog.describe(src).get('columns',[])
                        if not cols:notes.append('wildcard · '+src)
                        for col in cols:
                            add('READS',src,col)
                            projection.append((col,[src+'.'+col]))
                    continue
                if 'AS' in expr:expr=expr[:expr.index('AS')]
                projection.append((' '.join(expr),reads(expr,sources)))
        elif t in ('WHERE','ON','HAVING') and not (i and tokens[i-1]=='PARTITION'):
            seq=span(i+1,{'GROUP','ORDER','RETURNING','WHERE','JOIN','INNER','LEFT','RIGHT','UNION','WHEN',';'})
            reads(seq,sources or targets)
        elif t=='SET' and target:
            for assignment in parts(span(i+1,{'WHERE','WHEN','RETURNING',';'})):
                if '=' not in assignment:continue
                j=assignment.index('=')
                if not j:continue
                rhs=assignment[j+1:]
                add('WRITES',target,assignment[j-1],' '.join(rhs),reads(rhs,[target]))
    if target and 'INSERT' in tokens:
        start=tokens.index('INSERT')+1
        if tokens[start:start+1]==['INTO']:start+=2
        while tokens[start:start+1]==['.']:start+=2
        if tokens[start:start+1]==['(']:
            columns=span(start+1,{')'})
            if 'VALUES' in tokens:
                projections=parts(span(tokens.index('VALUES')+2,{')'}))
                projection=[(' '.join(expr),reads(expr,sources)) for expr in projections]
            for j,col in enumerate(parts(columns)):
                if not col:continue
                expr,inputs=projection[j] if j<len(projection) else ('',[])
                add('WRITES',target,col[-1],expr,inputs)
        else:notes.append('missing INSERT column list')
    return rows,list(dict.fromkeys(notes))

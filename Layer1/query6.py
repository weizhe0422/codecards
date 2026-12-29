"""Oracle statement extraction for stored routines. Values are never executed."""
import re
import oracle_sql

def quoted(t):
    if t.startswith(("q'","Q'")):return t[3:-2]
    if t.startswith(("n'","N'")):t=t[1:]
    if t.startswith("'") and t.endswith("'"):return t[1:-1].replace("''","'")
    return None

def dynamic(ts,env):
    pieces=[]
    for i,t in enumerate(ts):
        if t.key in ('USING','INTO','RETURNING'):break
        if i%2:
            if t.key!='||':return oracle_sql.UNKNOWN
        else:
            literal=quoted(t.raw)
            pieces.append(literal if literal is not None else env.get(t.key,oracle_sql.UNKNOWN))
    text=''.join(pieces)
    return text if len(text)<=131072 else oracle_sql.UNKNOWN

def statements(tokens,src,path,out):
    start=0
    env={}
    for idx,sep in enumerate(tokens):
        if sep.key!=';':continue
        ts=tokens[start:idx];start=idx+1
        keys=[t.key for t in ts]
        if not keys:continue
        if ':=' in keys:
            a=keys.index(':=')
            if a:
                value=dynamic(ts[a+1:],env)
                name=keys[a-1]
                if 'VARCHAR2' in keys[:a] or 'CLOB' in keys[:a]:
                    pos=next(i for i,k in enumerate(keys[:a]) if k in ('VARCHAR2','CLOB'))
                    if pos:name=keys[pos-1]
                env[name]=value if not any(k in keys for k in ('IF','THEN','ELSE','LOOP')) else oracle_sql.UNKNOWN
        dyn=False
        if 'EXECUTE' in keys and keys[keys.index('EXECUTE')+1:][:1]==['IMMEDIATE']:
            pos=keys.index('EXECUTE')
            sql=dynamic(ts[pos+2:],env);dyn=True
        elif 'DBMS_SQL' in keys and 'PARSE' in keys:
            pos=keys.index('DBMS_SQL')
            commas=[i for i,k in enumerate(keys) if i>pos and k==',']
            sql=dynamic(ts[commas[0]+1:commas[1]],env) if len(commas)>1 else oracle_sql.UNKNOWN
            dyn=True
        elif 'OPEN' in keys and 'FOR' in keys and not set(keys)&{'SELECT','WITH'}:
            pos=keys.index('OPEN');sql=dynamic(ts[keys.index('FOR')+1:],env);dyn=True
        else:
            pos=next((j for j,k in enumerate(keys) if k in oracle_sql.DML and (k!='UPDATE' or not j or keys[j-1]!='FOR')),None)
            if pos is None:continue
            chunks=[];line=ts[pos].line
            for t in ts[pos:]:
                chunks.extend(['\n'*(t.line-line) if t.line>line else ' ',t.raw]);line=t.last
            sql=''.join(chunks).strip()
        n=ts[pos].line
        site=dict(file=path,line=n,method=src,target='DYNAMIC' if dyn else 'SQL',sql=sql[:131072],refs=[],reasons=[])
        try:
            tree,refs,notes=oracle_sql.analyze(sql)
            site.update(refs=refs,reasons=notes)
        except (ValueError,RecursionError):
            site['reasons'].append('SQL 語法不完整或巢狀過深')
        if dyn:
            site['reasons'].append('動態 SQL，需核對執行期參數')
        if not site['refs'] and not site['reasons']:site['reasons'].append('未找到來源物件')
        site['status']='unresolved' if not site['refs'] else 'candidate' if site['reasons'] else 'parsed'
        out.setdefault('queries',[]).append(site)
        for note in site['reasons']:
            out['gaps'].append(dict(path=path,src=src,start=n,end=n,reason=note))
        for ref in site['refs']:
            where=n if dyn else n+ref['line']-1
            out['edges'].append(dict(src=src,path=path,start=where,end=where,kind=ref['kind'],
                dst=ref['name'],resolution='candidate' if site['reasons'] else 'static'))

"""Deterministic, additive parser extension. Model text never becomes code or a regex."""
import re
from collections import defaultdict
import delphi,plsql

VERSION='bounded-shape-1'
WORDS=set('initialization finalization begin end if else then with procedure function class constructor destructor var const out inherited uses unit implementation interface exception try except finally raise case of for do while repeat until to downto nil true false result self create or replace is as return loop declare select into from where delete update insert values set when others null merge and not execute immediate'.split())

def shape(tokens):
    def norm(t):
        s=t.key.casefold()
        if s in WORDS:return s
        if s.startswith(("'","n'","q'","nq'")):return '$str'
        if s.isdigit():return '$num'
        if s.startswith('"') or re.fullmatch(r'[^\W\d][\w$#]*',s):return '$id'
        return s
    return [norm(t) for t in tokens]

def tokenize(src,lang):
    if lang=='Delphi':
        errors=[]
        tokens=delphi._lex(src,lambda *a:errors.append(a))
        return [] if errors else tokens
    try:return list(plsql._tokens(src))
    except ValueError:return []

def family(tokens,lang):
    k=[t.key.casefold() for t in tokens]
    if not k or len(k)>240:return None
    if lang=='Delphi':
        if k[0] in ('initialization','finalization') and len(k)>=3:
            if any(t in ('procedure','function','constructor','destructor','implementation','initialization','finalization') for t in k[1:]):return None
            if k[-1]!=';':return None
            depth=0
            for x in k[1:]:
                if x in ('begin','case','try','asm'):depth+=1
                if x=='end':depth-=1
                if depth<0:return None
            return k[0] if not depth else None
        if k[0] not in delphi._METHOD or len(k)<6 or k[-2:]!=['end',';']:return None
        if not delphi._IDENT.fullmatch(k[1]) or k.count('begin')!=1 or k.count('end')!=1:return None
        if any(t in delphi._METHOD or t in ('forward','external','interface','implementation','asm','try','case') for t in k[1:]):return None
        if ';' not in k[:k.index('begin')]:return None
        return 'delphi_'+k[0]
    if len(k)<10 or k[:3]!=['create','or','replace'] or k[3] not in ('procedure','function'):return None
    try:
        keys=[t.key for t in tokens]
        name,i=plsql._name(keys,4)
        a,b=plsql._bounds(keys,i)
        if name and a and b==len(k)-1:return 'oracle_'+k[3]
    except (ValueError,IndexError):pass
    return None

def derive(lang,snippet):
    ts=tokenize(snippet,lang)
    f=family(ts,lang)
    if not f:return None
    if ts[0].line!=1 or ts[-1].last!=len(snippet.splitlines()):return None
    return dict(engine=VERSION,language=lang,family=f,shape=shape(ts))

def candidates(src,lang,rules,existing):
    if not rules:return []
    ts=tokenize(src,lang)
    if not ts:return []
    keys=[t.key.casefold() for t in ts]
    unit=''
    if lang=='Delphi':
        if keys[:1]!=['unit'] or keys[-2:]!=['end','.'] or keys.count('implementation')!=1:return []
        unit=ts[1].text
        first=keys.index('implementation')+1
    else:first=0
    by_start=defaultdict(list)
    for rule in rules:
        p=rule['spec']
        if p['engine']==VERSION and p['language']==lang:by_start[p['shape'][0]].append(rule)
    out=[];occupied=list(existing)
    for i in range(first,len(ts)):
        if keys[i] not in by_start or (i and ts[i-1].last==ts[i].line):continue
        for rule in by_start[keys[i]]:
            spec=rule['spec'];f=spec['family']
            j=i+len(spec['shape'])
            if j>len(ts) or (j<len(ts) and ts[j].line==ts[j-1].last):continue
            if f in ('initialization','finalization'):
                if keys.count(keys[i])!=1:continue
                if j!=len(ts)-2 and not (f=='initialization' and keys[j:j+1]==['finalization']):continue
                if f=='finalization' and 'initialization' not in keys[first:i]:continue
                if f=='initialization' and 'finalization' in keys[first:i]:continue
                name=unit+'.$'+f
            elif lang=='Delphi':
                if i>first and keys[i-1]!=';':continue
                name=ts[i+1].text
                if keys[i+2]=='.':name+='.'+ts[i+3].text
                else:name=unit+'.'+name
            else:
                if i!=0 or keys[j:] not in ([],['/']):continue
                name,_=plsql._name([t.key for t in ts],4)
            chunk=ts[i:j]
            if shape(chunk)!=spec['shape'] or family(chunk,lang)!=f:continue
            if any(chunk[q].key.casefold()!=v for q,v in spec.get('fixed',[])):continue
            a,b=ts[i].line,ts[j-1].last
            if any(x<=b and a<=y for x,y in occupied):continue
            out.append(dict(rule=rule['id'],start=a,end=b,name=name,kind='method' if lang=='Delphi' else keys[3]))
            occupied.append((a,b));break
    return out

def examples(src,lang):
    """Split adjacent lifecycle sections. Do not infer a range across a source gap."""
    tokens=tokenize(src,lang)
    cuts=[1]
    if lang=='Delphi':
        cuts.extend(t.line for t in tokens if t.key in ('initialization','finalization') and t.line>1)
    lines=src.splitlines()
    cuts=sorted(set(cuts+[len(lines)+1]))
    for a,b in zip(cuts,cuts[1:]):
        part='\n'.join(lines[a-1:b-1])
        spec=derive(lang,part)
        if spec:yield spec,a,b-1,part

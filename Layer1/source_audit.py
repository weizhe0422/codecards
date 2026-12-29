"""Independent lexical inventory compared with *persisted* card evidence.
Never use parser method lists as the denominator. All line numbers are 1-based.
"""
from collections import Counter, defaultdict
import csv, io, re, sqlite3
from pathlib import Path
from code_index import SQL, git
from parser_port import preprocess, Unsupported

# A lightweight, independent lexer. Preserve line numbers, mask literal contents.
PASCAL=re.compile(r"//[^\n]*|\{[^}]*\}|\(\*.*?\*\)|'(?:''|[^'\n])*'|\{|\(\*|'",re.S)
ORACLE=re.compile(r'''--[^\n]*|/\*.*?\*/|(?:n?q)'(?:\[.*?\]|\{.*?\}|\(.*?\)|<.*?>|(?P<delim>.).*?(?P=delim))'|(?:n)?'(?:''|[^'])*'|"(?:""|[^"])*"|/\*|'|"''',re.I|re.S)
METHOD=re.compile(r'\b(?:procedure|function|constructor|destructor)\s+([a-z_]\w*(?:\s*\.\s*[a-z_]\w*)*)',re.I)
CHANGE=re.compile(r'\b(?:select|update|insert\s+into|delete\s+from|merge\s+into)\b',re.I)
TABLE=re.compile(r'\b(?:from|join|update|insert\s+into|delete\s+from|merge\s+into)\s+([\w$#.]+)',re.I)
RAISE=re.compile(r'\braise_application_error\s*\(',re.I)
def lex(text,sql=False):
    literals=set()
    def mask(m):
        t=m[0]
        if t in ("'",'"','{','(*','/*'):raise Unsupported('字串或註解未結束，無法可靠劃分程式行')
        literal=t.startswith(("'",'"')) or (sql and t[0].lower() in 'nq')
        if not sql and literal and CHANGE.search(t):literals.add(m.start())
        return re.sub(r'[^\n]','X' if literal else ' ',t)
    clean=(ORACLE if sql else PASCAL).sub(mask,text)
    lines=clean.splitlines()
    found=set()
    if literals:
        pos=0
        # Convert offsets without rescanning long files for each literal.
        ordered=iter(sorted(literals));off=next(ordered,None)
        for no,line in enumerate(clean.splitlines(True),1):
            pos+=len(line)
            while off is not None and off<pos:
                found.add(no);off=next(ordered,None)
    return lines,found

def persisted(folder):
    code=defaultdict(list);linked=defaultdict(set);errors=defaultdict(set)
    con=sqlite3.connect((folder/'cards.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
    try:
        for path,a,b,name in con.execute("""SELECT v.path,v.start_line,v.end_line,c.name FROM card c
            JOIN code_card d ON d.id=c.id JOIN evidence v ON c.evidence_id=v.id"""):
            code[path].append((a,b,name.casefold()))
        for path,a,b in con.execute("""SELECT v.path,v.start_line,v.end_line FROM edge e
            JOIN evidence v ON v.id=e.evidence_id JOIN data_card d ON d.id=e.dst
            UNION SELECT v.path,v.start_line,v.end_line FROM flow_step s JOIN flow_edge f
            ON s.flow_id=f.flow_id JOIN evidence v ON v.id=s.evidence_id"""):
            linked[path].update(range(a,b+1))
        for path,a,b in con.execute("""SELECT v.path,v.start_line,v.end_line FROM error_card d
            JOIN card c ON c.id=d.id JOIN evidence v ON v.id=c.evidence_id"""):
            errors[path].update(range(a,b+1))
    finally:con.close()
    return code,linked,errors

def inventory(repo,commit):
    for entry in git(repo,'ls-tree','-rz','--full-tree',commit).split(b'\0'):
        if entry:
            meta,raw=entry.split(b'\t',1)
            mode,kind,oid=meta.split()
            yield raw.decode('utf8','backslashreplace'),mode.decode(),oid.decode()

def classify(text,active,sql):
    plain,_=lex(text,sql) if text!=active else (None,None)
    lines,signals=lex(active,sql)
    if plain is None:plain=lines
    if len(lines)!=len(plain):raise Unsupported('前處理前後行號不一致')
    codes=set();inactive=set();structure=set();blank=set()
    in_impl=sql or not re.search(r'(?im)^\s*unit\b','\n'.join(lines))
    for no,line in enumerate(lines,1):
        if not line.strip():
            (inactive if plain[no-1].strip() else blank).add(no)
            continue
        if not sql:
            if not in_impl:
                section=re.search(r'\bimplementation\b',line,re.I)
                if section:
                    in_impl=True
                    line=line[section.end():]
                else:line=''
            if re.fullmatch(r'\s*(?:class\s+)?(?:procedure|function|constructor|destructor)\s+[^\n]*?;\s*(?:forward|external(?:\s+[^;]+)?)\s*;\s*',line,re.I) and not re.search(r'\bbegin\b',line,re.I):
                structure.add(no);continue
            if not line.strip() or re.fullmatch(r'\s*(?:end\s*\.|implementation|interface|uses\b[^;]*;)\s*',line,re.I):
                structure.add(no);continue
        elif re.fullmatch(r'\s*/\s*',line):
            structure.add(no);continue
        codes.add(no)
    if not in_impl:raise Unsupported('Unit 缺少 implementation，請檢查檔案結構')
    return lines,codes,inactive,structure,blank,signals

def audit(files,inv,ids,evidence,flags,enabled,parser_files):
    lookup={}
    for p in files:lookup[p.casefold()]=None if p.casefold() in lookup else p
    result=[];regions=[];totals={};other=Counter()
    for path,mode,oid in inv:
        ext=Path(path).suffix.lower()
        kind='pas' if ext=='.pas' else 'sql' if ext in SQL else 'cs' if ext=='.cs' and path in files else 'other'
        if kind=='other' and ext not in ('.dpr','.inc','.dpk','.dfm','.cs','.vb') and mode not in ('160000','120000'):
            other[ext or '(無副檔名)']+=1;continue
        src=files.get(path);raw=src.splitlines() if src is not None else []
        rec=dict(path=path,oid=oid,kind=kind,lines=len(raw) if src is not None else None,counts={},state='ok',why='')
        result.append(rec)
        def put(tag,a,b,keys,why,include=True):
            # Keep explicit row ranges; split long gaps so every line is reachable.
            for first in range(a,b+1,50):
                last=min(b,first+49)
                regions.append(dict(path=path,start=first,end=last,tag=tag,missing=keys,why=why,
                    snippet='\n'.join(raw[first-1:last]) if include else ''))
                if tag=='common':
                    regions[-1].update(before=[v[:400] for v in active_lines[max(0,first-4):first-1]],
                                       after=[v[:400] for v in active_lines[last:last+3]])
        try:
            if mode in ('160000','120000'):raise Unsupported('子模組或符號連結未展開')
            if kind=='other':
                rec.update(state='outside',why='不由方法卡衡量，請另查事件、專案入口或其他語言')
                if ext in ('.inc','.dpr','.dpk') and src is not None:
                    try:
                        if any(t.strip() for t in lex(src)[0]):rec['why']='有程式碼的專案入口或 Include，未獨立建方法卡'
                        else:rec['why']='設定或註解檔，不單獨建卡'
                    except Unsupported:rec['why']='需人工檢查原始檔'
                continue
            if src is None:raise Unsupported('無法解碼或二進位檔')
            if src.startswith('version https://git-lfs.github.com/spec/v1'):raise Unsupported('Git LFS 指標，沒有實際檔案')
            sql=kind=='sql'
            active=preprocess(files,path,flags,lookup) if kind=='pas' and enabled else src
            if kind=='pas' and not enabled and re.search(r'(?:\{|\(\*)\s*\$\s*(?:IF\w*|I|INCLUDE)\b',src,re.I):
                raise Unsupported('未套用共同前處理，無法確認有效分支')
            if kind=='cs':
                lines=raw
                codes={i for i,line in enumerate(raw,1) if line.strip()}
                blank=set(range(1,len(raw)+1))-codes
                inactive,structure,literals=set(),set(),set()
            else:lines,codes,inactive,structure,blank,literals=classify(src,active,sql)
        except Unsupported as ex:
            rec.update(state='unknown',why=str(ex),preview='\n'.join(raw[:12])[:1400])
            continue
        active_lines=active.splitlines()
        rec.update(eligible=len(codes),inactive=len(inactive),structure=len(structure),blank=len(blank))
        assert len(codes)+len(inactive)+len(structure)+len(blank)==len(raw)
        # One physical line contributes at most once per engine, including nested routines.
        covered={};starts={};failed=[]
        for k in ids:
            cards=evidence[k][0].get(path,[])
            entered=defaultdict(set);hit=set()
            for a,b,n in cards:
                entered[a].add(n)
                hit.update(range(max(1,a),min(b,len(lines))+1))
            starts[k]=entered
            covered[k]=hit & codes
            rec['counts'][k]=len(covered[k])
            status=parser_files.get(path,{}).get('runs',{}).get(k,{})
            if status.get('state') in ('failed','skipped'):failed.append(k)
        rec['failed']=failed
        if failed:rec['why']='未完成解析：'+', '.join(failed)
        rec['union']=len(set().union(*covered.values()))
        rec['common']=len(codes)-rec['union']
        current=None
        for no in sorted(codes):
            absent=[k for k in ids if no not in covered[k]]
            if not absent:continue
            tag='common' if len(absent)==len(ids) else 'partial'
            if current and current[1]+1==no and current[2]==absent:
                current[1]=no
            else:
                if current:put(current[3],*current[:3],rec['why'] or '此處未落在 CODE 卡的來源行範圍')
                current=[no,no,absent,tag]
        if current:put(current[3],*current[:3],rec['why'] or '此處未落在 CODE 卡的來源行範圍')
        if kind=='cs':continue
        for no in sorted(codes):
            line=lines[no-1]
            # Independent declaration hints can catch a missed local function
            # even when all its lines are covered by an enclosing card.
            for m in METHOD.finditer(line):
                n=re.sub(r'\s+','',m[1]).casefold()
                if re.search(r'\b(forward|external)\b',line[m.end():],re.I):continue
                missing=[k for k in ids if not any(x==n or x.endswith('.'+n) for x in starts[k].get(no,()))]
                if missing:put('method',no,no,missing,'疑似方法沒有同名、同起始行的程式卡 · '+n)
            if (sql and TABLE.search(line) or no in literals or (not sql and re.search(r'\b(?:ExecSQL|ExecuteSQL|SendSQL|OpenQuery)\s*\(',line,re.I))):
                missing=[k for k in ids if no not in evidence[k][1].get(path,())]
                if missing:put('data',no,no,missing,'疑似 SQL 或執行點，該行未對應資料操作證據')
            if sql and RAISE.search(line):
                missing=[k for k in ids if no not in evidence[k][2].get(path,())]
                if missing:put('error',no,no,missing,'疑似拋錯位置，該行沒有錯誤卡')
    for kind in ('pas','sql','cs'):
        if kind=='cs' and not any(r['kind']=='cs' for r in result):continue
        group=[r for r in result if r['kind']==kind]
        known=[r for r in group if r['state']=='ok']
        totals[kind]=dict(files=len(group),unknown=len(group)-len(known),counts={k:sum(f['counts'][k] for f in known) for k in ids},
            **{k:sum(r[k] for r in known) for k in ('eligible','union','common','inactive','blank','structure','lines')})
    return dict(totals=totals,files=result,regions=regions,other=dict(other))

def from_git(stage,doc,original,parser_files):
    ids=doc['parsers']
    records={k:persisted(stage if k==ids[0] else stage/k) for k in ids}
    from polyglot import language
    inventory_rows=inventory(stage.parent/'clone',doc['commit'])
    if doc.get('languages'):
        inventory_rows=[r for r in inventory_rows if language(r[0]) is None or language(r[0]) in doc['languages']]
    return audit(original,inventory_rows,ids,records,doc['defines'],doc['preprocess'],parser_files)

def export(z,doc,safe):
    data=doc['coverage'];keys=doc['parsers']
    for filename,header,rows in [
      ('Coverage.csv',['path','blob','type','state','lines','eligible','blank_comment_directive','inactive','structure','union','uncovered',*keys,'reason'],
       ([f.get(k,'') for k in ('path','oid','kind','state','lines','eligible','blank','inactive','structure','union','common')]+[f['counts'].get(k,'') for k in keys]+[f['why']] for f in data['files'])),
      ('Uncovered.csv',['path','first','last','type','missing','reason','source'],
       ([r['path'],r['start'],r['end'],r['tag'],','.join(r['missing']),r['why'],r['snippet']] for r in data['regions']))]:
        f=io.StringIO();w=csv.writer(f);w.writerow(['commit']+header)
        for v in rows:w.writerow([doc['commit']]+[safe(x) for x in v])
        z.writestr(filename,f.getvalue().encode('utf-8-sig'))

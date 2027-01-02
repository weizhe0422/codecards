"""Offline Layer 1 prototype, one snapshot per output directory."""
import argparse
import card_contract
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sqlite3
import bridge
import csharp_sql
import dataflow
import delphi_text
import source_lookup
import source_view
from flow_report import write_report
from intelligence import build, connect, serialize

HOME=Path(__file__).resolve().parent

def graph_text(graph):
    """What serialize(graph) gives, in parts."""
    for n,key in enumerate(sorted(graph)):
        value=graph[key]
        yield ('{' if not n else ',')+'\n  '+json.dumps(key)+': '
        if not isinstance(value,list) or not value:
            yield serialize(value).replace('\n','\n  ')
            continue
        for at in range(0,len(value),500):
            yield ('[' if not at else ',')+serialize(value[at:at+500])[1:-2].replace('\n','\n  ')
        yield '\n  ]'
    yield '\n}'

def compile_cards(source, config, out, ref=None, cards_only=False, keep=None):
    """Write the results to OUT. A team index gets the objects in KEEP instead of the files that only Studio shows."""
    cfg=json.loads(config.read_text(encoding='utf-8-sig'))
    if not all(cfg.get(k) for k in ('system','fab','environment','revision')):
        raise ValueError('必須填寫 system、fab、environment、revision')
    out.mkdir(parents=True,exist_ok=False)
    cfg['engine']=card_contract.ENGINE
    facts=build(source,cfg,out/'index',ref)
    con=connect(out/'index')
    try:
        lines={p:(s or '').splitlines() for p,s in con.execute('SELECT path,content FROM files')}
    finally:
        con.close()
    # The C# parser defines no symbols. What it leaves out has to be visible as well.
    facts['gaps'].extend(dict(path=p,src='',start=n,end=n,reason='條件編譯只讀取沒有定義符號時的內容，需核對建置設定')
        for p,rows in lines.items() if p.lower().endswith('.cs') for n,row in enumerate(rows,1) if re.match(r'\s*#\s*if\b',row))
    observations=[];flows=[]
    engine=dataflow.Analysis(lines,cfg,bridge.identify).analyze()
    extra,misses,patterns=bridge.scan(lines,cfg,observations,engine,flows)
    methods={(x['path'],x['start'],x['name'].casefold()) for x in facts['symbols'] if x['kind']=='method'}
    for m in engine.methods:
        if 'parser' in cfg:continue
        if (m.path,m.start,m.symbol.casefold()) not in methods:
            facts['symbols'].append(dict(path=m.path,start=m.start,end=m.end,name=m.symbol,kind='method'))
    linked={(x['src'],x['path'],x['start'],x['dst']) for x in facts['edges'] if x['kind']=='CALLS'}
    for e in engine.links.values():
        if (e['src'],e['path'],e['start'],e['dst']) not in linked:facts['edges'].append(e)
    covered={m.path for m in engine.methods}
    facts['gaps']=[g for g in facts['gaps'] if not (g['path'] in covered and '僅完成全文切片' in g['reason'])]
    known={tuple(sorted(g.items())) for g in facts['gaps']}
    for g in engine.gaps:
        key=tuple(sorted(g.items()))
        if key not in known:known.add(key);facts['gaps'].append(g)
    facts['edges'].extend(extra)
    linked={(e['path'],e['src'],e['kind'],e['dst']) for e in facts['edges'] if e['kind'] not in ('CALLS','BINDS')}
    text=delphi_text.recover(lines,facts['symbols'],engine,flows,cfg,facts['routine'],linked)
    facts['edges'].extend(text['edges'])
    facts['symbols'].extend(text['symbols'])
    facts['gaps']=[g for g in facts['gaps'] if not (g['path'] in text['forms'] and '僅完成全文切片' in g['reason'])]
    facts['queries']=facts.get('queries',[])+text['queries']
    for n in text['recovered']:flows[n]['recovered']=True
    # Each place with an unknown part is reported once, by the tracer or by the reading of the text.
    read={(f['path'],f['line']) for f in flows if f.get('recovered')}
    misses=[g for g in misses if not ((g['path'],g['start']) in read and '動態 SQL 或來源未確認' in g['reason'])]
    noted={(g['path'],g['start']) for g in misses if '動態 SQL 或來源未確認' in g['reason']}
    facts['gaps'].extend(g for g in text['gaps'] if (g['path'],g['start']) not in noted)
    facts['gaps'].extend(misses)
    db=sqlite3.connect(out/'cards.sqlite')
    db.row_factory=sqlite3.Row
    db.executescript((HOME/'schema.sql').read_text(encoding='utf8'))
    scope=facts['scope']
    db.execute('INSERT INTO scope VALUES(?,?,?,?,?,?,?)',
               [scope[k] for k in ('snapshot','system','fab','environment','revision')]+[cfg.get('db_service'),cfg.get('deployment_ref')])
    ids=Counter()
    def uid(prefix):
        ids[prefix]+=1
        return f'{prefix}{ids[prefix]:02d}'
    def snippet(x):
        return '\n'.join(lines[x['path']][x['start']-1:x['end']])
    originals={k:v.splitlines() for k,v in facts.get('originals',{}).items()}
    def evidence(x):
        key=uid('V')
        db.execute('INSERT INTO evidence VALUES(?,?,?,?,?,?)',(key,x['path'],facts['manifest'][x['path']],x['start'],x['end'],'\n'.join(originals.get(x['path'],lines[x['path']])[x['start']-1:x['end']])))
        return key
    def new(kind,key,name,ev):
        card_id=uid(kind[0])
        db.execute('INSERT INTO card VALUES(?,?,?,?,?)',(card_id,kind,serialize(key),name,ev))
        return card_id
    def link(src,kind,dst,ev,literal=None,status='STATIC'):
        lid=uid('L')
        db.execute('INSERT INTO edge VALUES(?,?,?,?,?,?,?)',(lid,src,kind,dst,status,ev,literal))
        return lid
    def gap(x,reason):
        db.execute('INSERT INTO gap VALUES(?,?,?)',(x['path'],x['start'],reason))
    # Several paths of one line often share a reason. It is told once.
    for path,start,reason in dict.fromkeys((x['path'],x['start'],x['reason']) for x in facts['gaps']):
        gap(dict(path=path,start=start),reason)
    symbols=defaultdict(list)
    extension_hits=[]
    by_name=defaultdict(list)
    key_by_id={}
    for x in sorted(facts['symbols'],key=lambda x:(x['kind']!='method',x['path'],x['start'])):
        if x['kind']=='event':continue
        pas=x['kind']=='method'
        lang=x.get('language') or ('Delphi' if pas else 'PL/SQL')
        # Display only a one-line declaration. A complete signature resolver is out of scope.
        raw=snippet(x).splitlines()[0].strip()
        if not (raw.endswith(';') if pas else raw.upper().endswith((' IS',' AS'))):
            raw=None
        if pas and lang=='Delphi' and cfg.get('parser') in ('ast','tree'):
            import delphi
            # Include multiline declaration up to the first top-level semicolon.
            declaration=snippet(x)
            depth=0
            for token in delphi._TOKENS.finditer(declaration):
                t=token.group()
                if t=='(':depth+=1
                if t==')':depth-=1
                if not depth and t==';':
                    raw=declaration[:token.end()].strip()
                    break
        if '.$' in x['name'] and x.get('rule'):raw=None
        name=x['name'].casefold()
        key=[lang,x['path'],name,raw]
        ordinal=len(symbols[(x['path'],name)])+1
        if ordinal>1:
            key.append(ordinal)
            gap(x,'同名定義使用快照內序號區隔，禁止按名稱自動綁定。')
        cid=new('CODE',key,x['name'],evidence(x))
        if x.get('rule'):extension_hits.append(dict(card=cid,**x))
        key_by_id[cid]=key
        symbols[x['path'],name].append((x,cid))
        if x['kind'] not in ('trigger','view','component'):by_name[name].append(cid)
        db.execute('INSERT INTO code_card VALUES(?,?,?,?,?)',(cid,lang,x['kind'],x['name'],raw))
    def caller(x):
        matches=[cid for s,cid in symbols[x['path'],x['src'].casefold()] if s['start']<=x['start']<=s['end']]
        if len(matches)==1:return matches[0]
        gap(x,'無法由檔案與行號確認唯一來源 '+x['src'])
    def card_at(path,name,line):
        options=[cid for item,cid in symbols[path,name.casefold()] if item['start']<=line<=item['end']]
        return options[0] if len(options)==1 else None
    flowmap={f['id']:f for f in flows}
    for f in flows:
        f['edge_ids']=[]
        f['source_card']=card_at(f['path'],f['src'],f['line'])
        if not f['source_card'] and f['state']=='LINKED':
            f.update(state='UNRESOLVED',reason='來源方法無法唯一識別')
        db.execute('INSERT INTO sql_flow VALUES(?,?,?,?,?,?,?,?,?,?,?)',(f['id'],f['source_card'],f['call'],f['arg'],f['state'],f['reason'],f['sql'],int(f['template']),f['operation'],f['rule_id'],f['service']))
        f['steps']=[dict(t) for t in f['steps']]
        for idx,t in enumerate(f['steps'],1):
            t['card_id']=card_at(t['path'],t['symbol'],t['line'])
            t['evidence_id']=evidence(dict(path=t['path'],start=t['line'],end=t['line']))
            db.execute('INSERT INTO flow_step VALUES(?,?,?,?,?,?)',(f['id'],idx,t['kind'],t['detail'],t['card_id'],t['evidence_id']))
            if t['kind']=='branch':
                db.execute('INSERT INTO flow_condition VALUES(?,?,?,?,?)',
                    (f['id'],idx,t['branch_type'],t['test_line'],t['basis']))
    route_evidence={}
    def source_step(s):
        key=s['path'],s['line']
        if key not in route_evidence:
            route_evidence[key]=evidence(dict(path=s['path'],start=s['line'],end=s['line']))
        return dict(s,card_id=card_at(s['path'],s['symbol'],s['line']),evidence_id=route_evidence[key])
    for f in flows:
        f['route']=[source_step(s) for s in f['route']]
    sites=[]
    for site in engine.sites:
        sites.append(dict(site,source_card=card_at(site['path'],site['src'],site['start']),
            route=[source_step(s) for s in site['route']],evidence_id=evidence(site)))
    # Preserve unsatisfied references even when a database source is in another repo.
    covered_methods={card_at(m.path,m.symbol,m.start) for m in engine.methods if not m.blocked}
    captured={(x['path'],x['start'],x['proc']) for x in sites if x['db']}
    for e in facts.get('external',[])+[x for x in facts['edges'] if x['kind']=='DB_CALL']:
        if (e['path'],e['start'],e['dst'].upper()) in captured:continue
        if e['kind']=='DB_CALL' and card_at(e['path'],e['src'],e['start']) in covered_methods:continue
        sites.append(dict({k:v for k,v in e.items() if k!='proof'},source_card=card_at(e['path'],e['src'],e['start']),db=True,
            method='',arity=None,proc=e['dst'].upper(),route=[],guards=[],evidence_id=evidence(e),fallback=True))
    refs={};near={};text_edges=[];stored={}
    def shown(x):
        """One quotation of a form file serves every table and method that depends on it."""
        key=x['path'],x['start'],x['end']
        if key not in stored:stored[key]=evidence(x)
        return stored[key]
    def opened(x,name):
        """The evidence is the form. Say where the unit runs the component."""
        return f"{name} · {x['path']}:{x['start']}" if x.get('proof') else name
    for x in facts['edges']:
        kind=x['kind']
        name=x['dst']
        if kind in ('CALLS','BINDS','DB_CALL'):
            targets=[cid for cid in by_name[name.casefold()] if key_by_id[cid][0]!='C#']
            if x.get('dest_path'):
                targets=[v for obj,v in symbols[x['dest_path'],name.casefold()] if obj['start']==x['dest_start'] and ('dest_offset' not in x or x['dest_offset']==obj.get('offset'))]
            if len(targets)!=1 or x['resolution'] not in ('static','candidate'):
                gap(x,kind+' 找不到唯一目標 '+name)
                continue
            if kind=='BINDS':
                db.execute('INSERT INTO binding VALUES(?,?,?)',(x['src'],targets[0],evidence(x)))
                continue
            src=caller(x)
            if src:link(src,kind,targets[0],shown(x['proof']) if x.get('proof') else evidence(x),opened(x,x.get('literal') or name),x['resolution'].upper())
        else:
            src=caller(x)
            if not src:continue
            rule=x.get('bridge')
            ev=shown(x['proof']) if x.get('proof') else evidence(dict(x,start=x.get('evidence_start',x['start'])))
            refscope=x['path'] if not rule else rule['service']+' / '+x['path']
            key=(refscope,name)
            # The same table read from text joins the card that a component rule already made.
            if x.get('text') and (x['path'],name) in near:key=near[x['path'],name]
            near.setdefault((x['path'],name),key)
            if key not in refs:
                refs[key]=new('DATA',['REF',*key],name,ev)
                db.execute('INSERT INTO data_card VALUES(?,?,?,?,?,?)',(refs[key],name,None,None,'UNRESOLVED',refscope))
            lid=link(src,kind,refs[key],ev,opened(x,name),'CANDIDATE' if rule or x.get('resolution')=='candidate' else 'STATIC')
            if x.get('text'):text_edges.append(lid)
            if rule:
                flowmap[x['flow_id']]['edge_ids'].append(lid)
                db.execute('INSERT INTO flow_edge VALUES(?,?)',(x['flow_id'],lid))
                db.execute('INSERT INTO sql_call VALUES(?,?,?,?,?,?,?,?)',
                    (lid,rule['id'],rule['service'],rule['call'],rule['sql_arg'],x['call_line'],x['operation'],x['sql']))
    error_sites=Counter()
    for x in facts['rules']:
        src=caller(x)
        if not src:continue
        ev=evidence(x)
        k=(src,x['code'],x['message'])
        error_sites[k]+=1
        target=new('ERROR',['RAISE',key_by_id[src],x['code'],x['message'],error_sites[k]],x['message'],ev)
        db.execute('INSERT INTO error_card VALUES(?,?,?,?,?,?)',
                   (target,'RAISE_APPLICATION_ERROR',int(x['code']),x['message'],x['condition'],error_sites[k]))
        link(src,'RAISES',target,ev)
    for x in facts['throws']:
        src=caller(x)
        if not src:continue
        ev=evidence(x)
        message=x.get('message') or snippet(x).strip()[:200] or 'throw'
        error_sites[src]+=1
        number=error_sites[src]
        target=new('ERROR',['CS_THROW',key_by_id[src],number],message,ev)
        db.execute('INSERT INTO error_card VALUES(?,?,?,?,?,?)',(target,'CSHARP_THROW',None,x.get('message'),x.get('guard'),number))
        link(src,'RAISES',target,ev)
    for x in text['errors']:
        src=caller(dict(x,start=x['line']))
        if not src:continue
        ev=evidence(dict(path=x['path'],start=x['line'],end=x['end']))
        error_sites[src,x['message']]+=1
        number=error_sites[src,x['message']]
        target=new('ERROR',['DELPHI_TEXT',key_by_id[src],x['message'],number],x['message'],ev)
        db.execute('INSERT INTO error_card VALUES(?,?,?,?,?,?)',(target,'DELPHI_RAISE',None,x['message'] if x['known'] else None,x['guard'],number))
        link(src,'RAISES',target,ev)
    import delphi_routes
    delphi_routes.enrich(lines,symbols,db,evidence,new,link,gap)
    assert not list(db.execute('PRAGMA foreign_key_check'))
    db.commit()
    def rows(table):
        order=' ORDER BY path,start_line,reason' if table=='gap' else ''
        return [dict(r) for r in db.execute('SELECT * FROM '+table+order)]
    cards=rows('card')
    subtype={r['id']:r for kind in ('code','error','data') for r in rows(kind+'_card')}
    for c in cards:
        c['logical_key']=json.loads(c['logical_key'])
        c['fields']={k:v for k,v in subtype[c['id']].items() if k!='id'}
    # Full text and the SQL AST are local sidecars. The portable card
    # contract stays compatible and the Expert Agent never reads the index.
    search=dict(revision=scope['revision'],snapshot=scope['snapshot'],files={p:'\n'.join(originals.get(p,v)) for p,v in lines.items()},
                sql=csharp_sql.report(facts.get('sql_sites',[])))
    if keep is None:(out/'SQLCoverage.json').write_text(json.dumps(search['sql'],ensure_ascii=False,indent=2),encoding='utf8')
    result={'language_files':facts['language_files'],'text_edges':text_edges,'extension_hits':extension_hits,'impact_methods':sorted(i for i in covered_methods if i),'call_sites':sites,'flows':flows,'observations':observations,'pattern_candidates':patterns,'ui_label':rows('ui_label'),'sql_route':rows('sql_route'),'sql_calls':rows('sql_call'),'scope':rows('scope')[0],'cards':cards,**{t:rows(t) for t in ('binding','edge','gap','evidence')}}
    try:
        import knowledge6
        card_contract.export(result,db,out,render=False)
        doc=json.loads((out/'layer1.json').read_bytes())
        knowledge=knowledge6.build(doc,facts.get('aux',{}),search['files'],
                                   facts.get('sql_sites',[])+facts.get('queries',[]),
                                   [dict(f,runs=text['again'].get(n,[])) for n,f in enumerate(flows)])
        result['knowledge_summary']=knowledge['summary']
        search['knowledge']=knowledge
        if keep is not None:
            keep.update(doc=doc,source=search)
            return result
        # As one text each of these would need as much memory as everything before.
        with (out/'Knowledge.json').open('w',encoding='utf8') as f:f.writelines(graph_text(knowledge))
        with (out/'SourceIndex.json').open('w',encoding='utf8') as f:f.writelines(source_lookup.pieces(search,3))
        source_view.write(out/'Cards.html',out,card_contract.viewer(source_view.CARDS,search=source_view.SEARCH))
        db.execute('CREATE TABLE knowledge_node(id TEXT PRIMARY KEY,kind TEXT,name TEXT,body TEXT)')
        db.execute('CREATE TABLE knowledge_edge(src TEXT REFERENCES knowledge_node,kind TEXT,dst TEXT REFERENCES knowledge_node,body TEXT)')
        db.execute('CREATE TABLE knowledge_issue(file TEXT,line INTEGER,body TEXT)')
        db.executemany('INSERT INTO knowledge_node VALUES(?,?,?,?)',
            ((r['id'],r['kind'],r['name'],serialize(r)) for r in knowledge['nodes']))
        db.executemany('INSERT INTO knowledge_edge VALUES(?,?,?,?)',
            ((r['src'],r['kind'],r['dst'],serialize(r)) for r in knowledge['edges']))
        db.executemany('INSERT INTO knowledge_issue VALUES(?,?,?)',
            ((r['file'],r['line'],serialize(r)) for r in knowledge['issues']))
        db.execute('CREATE INDEX knowledge_by_source ON knowledge_edge(src,kind)')
        db.execute('CREATE INDEX knowledge_by_target ON knowledge_edge(dst,kind)')
        db.commit()
    finally:
        db.close()
    (out/'cards.json').write_text(serialize(result),encoding='utf8')
    if not cards_only:
        write_report(result,out/'SQL-Flow.html')
    return result

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--source',type=Path,default=HOME/'example')
    cli.add_argument('--config',type=Path,default=HOME/'pilot.json')
    cli.add_argument('--out',type=Path,required=True)
    cli.add_argument('--cards-only',action='store_true',help='略過延伸報表')
    a=cli.parse_args()
    r=compile_cards(a.source,a.config,a.out,cards_only=a.cards_only)
    print('cards:',dict(Counter(c['type'] for c in r['cards'])))
    print('edges:',len(r['edge']),'bindings:',len(r['binding']),'gaps:',len(r['gap']))

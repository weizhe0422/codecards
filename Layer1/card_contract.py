"""Layer 1 v1.0. Portable records, schema and referential checks. Standard library only."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

VERSION = "1.1.0"
EXTENDED = "1.2.0"
V60_KINDS = ('method','procedure','function')
NEW_KINDS = ('trigger','view','component')
ENGINE = "cards-2.1"
HOME = Path(__file__).resolve().parent
DEST = dict(CALLS='CODE', DB_CALL='CODE', READS='DATA', INSERTS='DATA',
            UPDATES='DATA', DELETES='DATA', RAISES='ERROR', LOOKUP='CODE', TRUNCATES='DATA')


def digest(*parts):
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf8')).hexdigest()


def object_spec(**fields):
    return dict(type='object', required=list(fields), properties=fields, additionalProperties=False)


def enum(*items):
    return dict(enum=list(items))


def many(spec):
    return dict(type='array', items=spec)


def schema(legacy=False, version=VERSION, preview=False):
    check(version in (VERSION, EXTENDED), 'Unsupported CodeCards schema')
    kinds = V60_KINDS + (NEW_KINDS if version == EXTENDED or preview else ())
    text = dict(type='string')
    value = dict(type='string', minLength=1)
    optional = dict(type=['string', 'null'])
    number = dict(type='integer')
    pos = dict(type='integer', minimum=1)
    sha = dict(type='string', pattern='^[a-f0-9]{64}$')
    subtypes = dict(
        CODE=object_spec(language=enum('PL/SQL','Delphi','C#'), kind=enum(*kinds),
                         qualified_name=value, signature_raw=optional),
        DATA=object_spec(raw_name=value, owner=optional, object_type=optional,
                         resolution=enum('UNRESOLVED'), reference_scope=value),
        ERROR=object_spec(mechanism=enum('RAISE_APPLICATION_ERROR','DELPHI_RAISE','CSHARP_THROW'), error_number=dict(type=['integer','null']),
                          message_literal=optional, guard_raw=optional, site_no=pos))
    variants = [object_spec(id=value, uid=sha, match_key=sha, type=enum(kind), name=text,
                            evidence_id=value, fields=spec) for kind,spec in subtypes.items()]
    scope = object_spec(snapshot=sha, system=value, fab=value, environment=value, revision=value,
                        db_service=optional, deployment_ref=optional)
    ev = object_spec(id=value, path=value, sha256=sha, start_line=pos, end_line=pos, snippet=text)
    edge = object_spec(id=value, src=value, dst=value, kind=enum(*DEST),
                       resolution=enum('STATIC','CANDIDATE'), evidence_id=value, literal=optional)
    bind = object_spec(event=value, target=value, evidence_id=value)
    gap = object_spec(path=text, start_line=number, reason=value)
    sql = object_spec(edge_id=value, rule_id=text, service=text, method=value, sql_arg=number,
                      call_line=pos, operation=text, sql_text=text)
    root = object_spec(schema_version=enum(version), engine=enum(ENGINE), scope=scope,
                       cards=many(dict(oneOf=variants)), edge=many(edge), binding=many(bind),
                       evidence=many(ev), gap=many(gap), sql_calls=many(sql),
                       ui_label=many(object_spec(target=value,caption=value,evidence_id=value)),
                       sql_route=many(object_spec(entry=value,getter=value,config=value,executor=value,ref=value,
                           branch=value,setting=value,prefix=value,call_ev=value,assignment_ev=value,factory_ev=value)))
    if legacy:
        for key in ('ui_label','sql_route'):
            root['properties'].pop(key);root['required'].remove(key)
        root['properties'].update(schema_version=enum('1.0.0'),engine=enum('cards-1.5'))
        subtypes['ERROR']['properties'].update(mechanism=enum('RAISE_APPLICATION_ERROR'),error_number=number,message_literal=text)
        edge['properties']['kind']=enum(*[k for k in DEST if k not in ('LOOKUP','TRUNCATES')])
    root['$schema']='https://json-schema.org/draft/2020-12/schema'
    root['title']='CodeCards Layer 1'
    return root


def check(ok, where):
    if not ok:
        raise ValueError('Layer 1 卡片規格不符 · '+where)


def shape(obj, spec, where='$'):
    """Evaluate exactly the small JSON Schema vocabulary emitted by schema()."""
    if 'oneOf' in spec:
        check(isinstance(obj,dict), where)
        choices=[s for s in spec['oneOf'] if obj.get('type') in s['properties']['type']['enum']]
        check(len(choices)==1, where+'.type')
        return shape(obj, choices[0], where)
    if 'enum' in spec:
        check(obj in spec['enum'],where)
        return
    t={dict:'object', list:'array', str:'string', int:'integer', type(None):'null'}.get(type(obj))
    types=spec['type']
    check(t in types if isinstance(types,list) else t==types, where)
    if t=='object':
        check(obj.keys()==spec['properties'].keys(), where+' 欄位')
        for name, child in spec['properties'].items():
            shape(obj[name], child, where+'.'+name)
    if t=='array':
        for i, item in enumerate(obj):
            shape(item, spec['items'], f'{where}[{i}]')
    if t=='string':
        check(len(obj)>=spec.get('minLength',0), where)
        if 'pattern' in spec:
            check(re.fullmatch(spec['pattern'],obj), where)
    if t=='integer' and 'minimum' in spec:
        check(obj>=spec['minimum'], where)


def match_key(scope, card, path, parent, ordinal,version=VERSION):
    f=card['fields']
    if card['type']=='CODE':
        parts=[f['language'],path,f['qualified_name'].casefold(),f['signature_raw'],ordinal]
    elif card['type']=='DATA':
        parts=[f['reference_scope'],f['raw_name']]
    else:
        parts=[parent,f['error_number'],card['name'],f['site_no']]
    # 1.2 only extends the kind enum. Adding a view must not re-key
    # every existing card in a system or break history for 1.1 readers.
    return digest(VERSION if version == EXTENDED else version, [scope[k] for k in ('system','fab','environment','db_service')],
                  card['type'], parts)


def validate(doc, assign=False):
    """Validate independently of the scanner. No unresolved endpoints are permitted."""
    if not assign:
        version=doc.get('schema_version')
        # PR #1 preview output already used the new kinds under 1.1.
        spec=schema(True) if version=='1.0.0' else schema(version=version, preview=version==VERSION)
        shape(doc,spec)
    scope=doc['scope']
    def index(rows, key):
        by_id={item[key]:item for item in rows}
        check(len(by_id)==len(rows),key+' 重複')
        return by_id
    cards=index(doc['cards'],'id')
    ev=index(doc['evidence'],'id')
    edges=index(doc['edge'],'id')
    for v in ev.values():
        check(v['start_line']<=v['end_line'],v['id']+' 行號')
    parents={}
    uses=Counter()
    for e in edges.values():
        src,dst=e['src'],e['dst']
        check(src in cards and cards[src]['type']=='CODE',e['id']+' 來源')
        check(dst in cards and cards[dst]['type']==DEST[e['kind']],e['id']+' 目標')
        check(e['evidence_id'] in ev,e['id']+' 證據')
        uses[dst]+=1
        if e['kind']=='RAISES':
            parents[dst]=src
    for b in doc['binding']:
        check(b['target'] in cards and cards[b['target']]['type']=='CODE'
              and b['evidence_id'] in ev,'DFM 入口')
    for item in doc.get('ui_label',[]):
        check(item['target'] in cards and cards[item['target']]['type']=='CODE' and item['evidence_id'] in ev,'畫面文字')
    dispatch={(e['src'],e['dst'],e['evidence_id'],(e['literal'] or '').split(' · ')[0]) for e in edges.values() if e['kind']=='CALLS' and e['resolution']=='CANDIDATE'}
    triples={(e['src'],e['kind'],e['dst'],e['evidence_id']) for e in edges.values() if e['resolution']=='CANDIDATE'}
    for route in doc.get('sql_route',[]):
        for k in ('entry','getter','config','executor','ref'):
            check(route[k] in cards and cards[route[k]]['type']==('DATA' if k=='ref' else 'CODE'),'路徑 '+k)
        for k in ('call_ev','assignment_ev','factory_ev'):check(route[k] in ev,'路徑行號')
        check((route['entry'],route['executor'],route['call_ev'],route['branch']) in dispatch,'執行分支不符')
        check(route['prefix'] in ev[route['assignment_ev']]['snippet'] and route['branch'].casefold() in ev[route['factory_ev']]['snippet'].casefold(),'分支證據不符')
        for src,kind,dst,ref in [('entry','CALLS','getter','call_ev'),('entry','CALLS','executor','call_ev'),
                                 ('getter','LOOKUP','config','assignment_ev'),('entry','TRUNCATES' if route['prefix'].upper().startswith('TRUNCATE') else 'DELETES','ref','call_ev')]:
            check((route[src],kind,route[dst],route[ref]) in triples,'SQL 路徑與卡片不一致')
    for key in index(doc['sql_calls'],'edge_id'):
        check(key in edges and DEST[edges[key]['kind']]=='DATA'
              and edges[key]['resolution']=='CANDIDATE',key+' SQL 規則')
    ordinals=Counter()
    # Source position disambiguates overloads. Input array order is irrelevant.
    for c in cards.values():
        check(c['evidence_id'] in ev,c['id']+' 證據')
    def order(c):
        v=ev[c['evidence_id']]
        return (c['type']!='CODE',v['path'],v['start_line'],c['id'])
    for c in sorted(cards.values(),key=order):
        ident=c['id']
        f=c['fields']
        parent=None
        v=ev[c['evidence_id']]
        group=(v['path'],c['name'].casefold(),f.get('signature_raw'))
        if c['type']=='CODE':
            check(c['name']==f['qualified_name'],ident+' 名稱')
            ordinals[group]+=1
        elif c['type']=='DATA':
            check(uses[ident]>0 and c['name']==f['raw_name'],ident+' 資料引用')
        else:
            valid=(f['error_number'] is None and (f['message_literal'] is None or f['message_literal']==c['name']) and bool(c['name'])) if f['mechanism'] in ('DELPHI_RAISE','CSHARP_THROW') else (type(f['error_number'])==int and c['name']==f['message_literal'])
            check(uses[ident]==1 and valid,ident+' 拋錯位置')
            parent=cards[parents[ident]]['match_key']
        key=match_key(scope,c,v['path'],parent,ordinals[group],doc['schema_version'])
        uid=digest(scope['snapshot'],key)
        if assign:
            c.update(match_key=key,uid=uid)
        check(c['uid']==uid and c['match_key']==key,ident+' 識別碼')
    index(doc['cards'],'uid')
    if assign:
        shape(doc,schema(version=doc['schema_version']))
    return True


def export(result, db, out, render=True):
    doc={k:result[k] for k in ('scope','edge','binding','evidence','gap','sql_calls','ui_label','sql_route')}
    used={x['evidence_id'] for group in ('cards','edge','binding') for x in result[group]}
    used.update(x['evidence_id'] for x in doc['ui_label'])
    used.update(x[k] for x in doc['sql_route'] for k in ('call_ev','assignment_ev','factory_ev'))
    doc['evidence']=[v for v in doc['evidence'] if v['id'] in used]
    version=EXTENDED if any(c['fields'].get('kind') in NEW_KINDS for c in result['cards']) else VERSION
    doc.update(schema_version=version,engine=ENGINE,cards=[
        {k:c[k] for k in ('id','type','name','evidence_id','fields')} for c in result['cards']])
    validate(doc,assign=True)
    for old,new in zip(result['cards'],doc['cards']):
        old.update(uid=new['uid'],match_key=new['match_key'])
    result.update(schema_version=version,engine=ENGINE)
    db.execute('INSERT INTO card_contract VALUES(?,?)',(version,ENGINE))
    db.executemany('INSERT INTO card_identity VALUES(?,?,?)',
                   [(c['id'],c['uid'],c['match_key']) for c in doc['cards']])
    for name,data in [('layer1.json',doc),('layer1.schema.json',schema(version=version))]:
        (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    if render:(out/'Cards.html').write_text(viewer(doc,search=json.loads((out/'SourceIndex.json').read_bytes()) if (out/'SourceIndex.json').is_file() else None),encoding='utf8')
    import semantic_cards
    (out/'semantic.json').write_text(json.dumps(semantic_cards.compile_semantics(doc),ensure_ascii=False),encoding='utf8')


def export_v60(doc, destination):
    """Opt-in, labelled projection for the 6.0 card reader. Keep the native file."""
    from copy import deepcopy
    import zipfile
    validate(doc)
    check(doc['schema_version'] in (VERSION,EXTENDED), 'Expected version 1.1 or 1.2')
    out=deepcopy(doc)
    out['schema_version']=VERSION
    ev={v['id']:v for v in out['evidence']}
    original={}
    for c in out['cards']:
        kind=c['fields'].get('kind')
        if kind in NEW_KINDS:
            old='method' if kind=='component' else 'procedure'
            c['fields']['kind']=old
            original[c['id']]=kind
            v=ev[c['evidence_id']]
            out['gap'].append(dict(path=v['path'], start_line=v['start_line'],
                reason='6.0 compatibility only: '+c['id']+' '+kind+' shown as '+old))
    shape(out,schema())
    validate(out)
    with zipfile.ZipFile(destination,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,obj in [('layer1.json',out), ('layer1.schema.json',schema()), ('original-kinds.json',original)]:
            archive.writestr(name,json.dumps(obj,ensure_ascii=False,indent=2).encode('utf8'))


def viewer(doc,offline=True,search=None):
    template=(HOME/'cards.template').read_text(encoding='utf8')
    policy=''
    if offline:
        policy="""<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">"""
        template=template.replace('<link rel="stylesheet" href="/desk.css">','<style>'+(HOME/'desk.css').read_text(encoding='utf8')+'\n'+(HOME/'toolbar.css').read_text(encoding='utf8')+'</style>')
        template=template.replace('<script src="/desk.js"></script>','<script>'+(HOME/'desk.js').read_text(encoding='utf8')+'</script>')
    import source_view
    payload=json.dumps(doc,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    return source_view.decorate(template.replace('@POLICY@',policy).replace('@DATA@',payload),search,offline)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='檢查 layer1.json 的結構、識別碼及關聯')
    parser.add_argument('file',type=Path)
    data=json.loads(parser.parse_args().file.read_text(encoding='utf8'))
    validate(data)
    print('PASS',len(data['cards']),'cards,',len(data['edge']),'edges')

if __name__ == '__main__':
    import argparse
    cli=argparse.ArgumentParser(description='Check a native CodeCards layer1.json before import.')
    cli.add_argument('source', type=Path)
    cli.add_argument('--export-v60', type=Path, help='New card-only ZIP with labelled 6.0 substitutes')
    options=cli.parse_args()
    record=json.loads(options.source.read_bytes())
    validate(record)
    kinds=sorted({c['fields'].get('kind') for c in record['cards']} & set(NEW_KINDS))
    print('Contract',record['schema_version'])
    if kinds or record['schema_version']==EXTENDED:
        print('Upgrade the reader to 6.1 before native import.', ', '.join(kinds))
    if options.export_v60:
        export_v60(record,options.export_v60)
        print('6.0 compatibility copy only. Check gap entries before use.')

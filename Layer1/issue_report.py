"""Package the outputs from two old and two new full-repository jobs for offline review."""
import json,zipfile,sys
from pathlib import Path
from card_contract import viewer,validate
ROOT=Path(__file__).resolve().parent/'issue1557'

def measure(old,new):
    from test_issue1557 import check_issue,REVS
    sides=[]
    with zipfile.ZipFile(ROOT/'measured.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for i,branch in enumerate(['before','after']):
            rows=[]
            for key,label in [('tree','Tree-sitter Pascal'),('builtin','CodeCards'),('ast','DelphiAST')]:
                row={'label':label}
                for version,folder in [('old',old),('new',new)]:
                    base=Path(folder+branch)
                    parsed=json.loads((base/'Parser.json').read_bytes())
                    meta=json.loads((base/'summary.json').read_bytes())
                    if not (parsed['preprocess'] and set(parsed['defines'])=={'VER340','WIN32'} and parsed['commit']==REVS[i]):raise ValueError('configuration mismatch')
                    doc=json.loads((base/('' if key=='tree' else 'parsers/'+key)/'layer1.json').read_bytes())
                    validate(doc)
                    names=set(c['name'] for c in doc['cards'] if c['type']=='CODE')
                    methods=len(names & {'TMainForm.actEmptyTablesExecute','TDBConnection.GetSQLSpecifity','TDBConnection.DoBeforeConnect','TSQLiteConnection.Query'})
                    metric=next(m for m in parsed['metrics'] if m['id']==key)
                    counts=metric['cards']
                    row[version]=dict(code=counts['CODE'],data=counts.get('DATA',0),error=counts.get('ERROR',0),edges=len(doc['edge']),methods=methods,
                        branches=sum(t['setting']=='spEmptyTable' for t in doc.get('sql_route',[])),gaps=len(doc['gap']),unknown=meta['coverage']['pas']['unknown'])
                    if version=='new':
                        row['sql']=check_issue(doc,i)
                        if key=='tree':archive.writestr(branch+'.json',json.dumps(doc,ensure_ascii=False))
                rows.append(row)
            sides.append(rows)
        details=json.dumps(dict(sides=sides),ensure_ascii=False,indent=2)
        archive.writestr('results.json',details)
        (ROOT/'results.json').write_text(details,encoding='utf8')

def render(offline=True):
    with zipfile.ZipFile(ROOT/'measured.zip') as z:
        data=json.loads(z.read('before.json'))
        more=''.join('<script type="application/json" id="'+key+'">'+z.read(f).decode().replace('<',r'\u003c')+'</script>' for key,f in [('measured','results.json'),('fixedData','after.json')])
    return viewer(data,offline).replace('<script id="data"',more+'<script id="data"',1)
if __name__=='__main__':
    if len(sys.argv)>2:measure(sys.argv[1],sys.argv[2])
    Path(sys.argv[-1]).write_text(render(),encoding='utf8')

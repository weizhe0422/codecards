"""Regenerate the bilingual SQL tour from the 57 SQL regression fixtures."""
from pathlib import Path
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'Layer1'))
import tempfile
import build_cards
import csharp_sql
import polyglot


def build():
    rows=[]
    cases=json.loads((ROOT/'Layer1/sql19.json').read_bytes())
    fixtures=json.loads((ROOT/'Layer1/sql57.json').read_bytes())
    for case,fixture in zip(cases,fixtures):
        u=polyglot.analyze(case['source'])
        site,=csharp_sql.Project({'Demo.cs':u}).results['Demo.cs']
        refs=[(a['kind'],a['name']) for a in site['refs']]
        assert sorted(n for k,n in refs if k=='READS')==case['reads']
        assert sorted(n for k,n in refs if k!='READS')==case['writes']
        item=dict(title=case['title'],source=case['source'],sql=site['sql'],refs=refs,partial=site['status']!='parsed')
        assert case['source']==fixture['csharp']
        for language,ext in [('delphi','pas'),('plsql','sql')]:
            with tempfile.TemporaryDirectory() as d:
                base=Path(d);src=base/'src';src.mkdir()
                (src/('Demo.'+ext)).write_text(fixture[language],encoding='utf8')
                cfg=json.loads((ROOT/'Layer1/pilot.json').read_bytes())
                cfg.update(parser='builtin',preprocess=False,defines=[],patterns=json.loads((ROOT/'Layer1/patterns.example.json').read_bytes()))
                (base/'cfg').write_text(json.dumps(cfg))
                build_cards.compile_cards(src,base/'cfg',base/'out',cards_only=True)
                graph=json.loads((base/'out/Knowledge.json').read_bytes())
                q,=[x for x in graph['nodes'] if x['kind']=='QUERY']
                actual=[(v['kind'],v['name']) for v in q['references']]
                assert set(actual)==set(refs),(language,case['id'],actual,refs)
                item[language]=dict(source=fixture[language],sql=q['sql'],refs=actual,partial=q['status']!='parsed')
        rows.append(item)
    assert len(rows)==19
    return json.dumps(rows,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')


if __name__=='__main__':
    template=ROOT/'templates/index.html'
    prefix,rest=template.read_text().split('<script type="application/json" id="sql51data">',1)
    old,end=rest.split('</script>',1)
    now=build()
    if '--write' in sys.argv:
        template.write_text(prefix+'<script type="application/json" id="sql51data">'+now+'</script>'+end)
    elif old!=now:raise ValueError('Run tools/sql_tour.py --write first')
    print('57 public examples match the parser')

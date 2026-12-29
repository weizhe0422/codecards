"""Regenerate the bilingual SQL tour from the same 19 released Roslyn inputs."""
from pathlib import Path
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'Layer1'))
import csharp_sql
import polyglot


def build():
    rows=[]
    cases=json.loads((ROOT/'Layer1/sql19.json').read_bytes())
    for case in cases:
        u=polyglot.analyze(case['source'])
        site,=csharp_sql.Project({'Demo.cs':u}).results['Demo.cs']
        refs=[(a['kind'],a['name']) for a in site['refs']]
        assert sorted(n for k,n in refs if k=='READS')==case['reads']
        assert sorted(n for k,n in refs if k!='READS')==case['writes']
        rows.append(dict(title=case['title'],source=case['source'],sql=site['sql'],refs=refs,partial=site['status']!='parsed'))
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
    print('19 public examples match the parser')

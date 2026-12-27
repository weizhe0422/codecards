"""Make a self-contained SQL trace viewer for a single immutable snapshot."""
from pathlib import Path
import json,html
HOME=Path(__file__).resolve().parent

def write_report(doc,path):
    scope=doc['scope']
    label=html.escape(' · '.join(str(scope[x]) for x in ('system','fab','environment','revision')))
    selected={s['evidence_id'] for f in doc['flows'] for s in f['steps']}
    slim=dict(gap=doc['gap'],flows=doc['flows'],cards=[dict(id=c['id'],name=c['name']) for c in doc['cards']],
              edge=doc['edge'],evidence=[x for x in doc['evidence'] if x['id'] in selected])
    payload=json.dumps(slim,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    page="""<!doctype html><html lang="zh-Hant"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>CodeCards · SQL 來源追蹤</title><style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#172942;font:15px/1.6 system-ui,"Microsoft JhengHei",sans-serif}
header{background:#17253f;color:#fff;padding:16px 0}header b{font-size:20px}header span{float:right;color:#b5eada}
main,.bar{width:min(1100px,94%);margin:auto}main{padding:20px 0}#scope{overflow-wrap:anywhere;color:#566987;font-size:14px;margin-bottom:16px}
#viewer{padding:22px;background:white;border:1px solid #dce3ed;border-radius:14px}
input{border:1px solid #cbd4e1;padding:10px 12px;border-radius:8px}button:focus-visible{outline:2px solid #667ae9}
@media(max-width:650px){#viewer{padding:14px}}
"""+(HOME/'flow.css').read_text(encoding='utf8')+"""</style></head><body>
<header><div class="bar"><b>CodeCards</b><span>Control Flow · 1.2</span></div></header>
<main><div id="scope">"""+label+"""</div><div id="viewer"></div></main>
<script type="application/json" id="snapshot">"""+payload+"""</script><script>"""+(HOME/'flow.js').read_text(encoding='utf8')+"""
mountFlows(document.getElementById('viewer'), JSON.parse(document.getElementById('snapshot').textContent));</script></body></html>"""
    path.write_text(page,encoding='utf8')

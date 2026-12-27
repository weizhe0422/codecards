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
<meta name="theme-color" content="#f5f8fa"><title>CodeCards · SQL 來源追蹤</title><style>
*{box-sizing:border-box}body{margin:0;background:#f5f8fa;color:#102944;font:15px/1.6 system-ui,"Microsoft JhengHei",sans-serif}
header{background:#fff;color:#102944;border-bottom:1px solid #d4e1e7;padding:16px 0}header svg{vertical-align:middle;margin-right:9px}header b{font-size:20px}header span{float:right;color:#006d68}
main,.bar{width:min(1100px,94%);margin:auto}main{padding:20px 0}#scope{overflow-wrap:anywhere;color:#566987;font-size:14px;margin-bottom:16px}
#viewer{padding:22px;background:white;border:1px solid #dce3ed;border-radius:14px}
input{border:1px solid #cbd4e1;padding:10px 12px;border-radius:8px}button:focus-visible{outline:2px solid #667ae9}
@media(max-width:650px){#viewer{padding:14px}}
"""+(HOME/'flow.css').read_text(encoding='utf8')+"""</style></head><body>
<header><div class="bar"><svg width="34" height="34" viewBox="0 0 48 48" aria-hidden="true"><path fill="#00a995" d="M4 35.5 1 17.6a4.8 4.8 0 0 1 4-5.5L37 6.7a4.6 4.6 0 0 1 5.3 3.8l.6 3.5H10a6 6 0 0 0-6 6z"/>  <rect x="5" y="15" width="42" height="26.5" rx="5" fill="#102944"/>  <g fill="none" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round">    <path stroke="#fff" d="m19.1 23.6-6 4.8 6 4.8m13.8-9.6 6 4.8-6 4.8"/>    <path stroke="#58e3c5" d="m28.8 20.7-5.6 15.1"/>  </g></svg><b>CodeCards</b><span>Control Flow · 1.2</span></div></header>
<main><div id="scope">"""+label+"""</div><div id="viewer"></div></main>
<script type="application/json" id="snapshot">"""+payload+"""</script><script>"""+(HOME/'flow.js').read_text(encoding='utf8')+"""
mountFlows(document.getElementById('viewer'), JSON.parse(document.getElementById('snapshot').textContent));</script></body></html>"""
    path.write_text(page,encoding='utf8')

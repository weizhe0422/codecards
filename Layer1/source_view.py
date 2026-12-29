"""Attach the searchable local sidecar without changing the portable card schema."""
from pathlib import Path
import json

HOME=Path(__file__).resolve().parent


def decorate(html, search, offline):
    if search is None:return html
    data=json.dumps(search,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    bundle='<script id="sourceIndex" type="application/json">'+data+'</script>'
    if offline:
        style='<style>'+(HOME/'source.css').read_text(encoding='utf8')+'</style>'
        bundle+='<script id="sourceScript">'+(HOME/'source.js').read_text(encoding='utf8')+'</script>'
    else:
        style='<link rel="stylesheet" href="/source.css">'
        bundle+='<script id="sourceScript" src="/source.js"></script>'
    return html.replace('</head>',style+'</head>',1).replace('</body>',bundle+'</body>',1)

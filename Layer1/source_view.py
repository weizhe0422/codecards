"""Attach the searchable local sidecar without changing the portable card schema."""
from pathlib import Path
import json
import secrets

HOME=Path(__file__).resolve().parent
# Marks that stand in a page for two files of a result, see parts. No source text can hold them.
CARDS,SEARCH=('@'+secrets.token_hex(12)+'@' for _ in range(2))

def search_in(z,prefix=''):
    """Results from before 5.1 have no text index."""
    return SEARCH if prefix+'SourceIndex.json' in z.namelist() else None

def parts(open_file,html):
    """The bytes of a page in small pieces. The two files go in place of their marks as they are, they are JSON already."""
    rest=html.encode()
    steps=[]
    for mark,name in ((CARDS,'layer1.json'),(SEARCH,'SourceIndex.json')):
        before,found,after=rest.partition(json.dumps(mark).encode())
        if not found:continue
        steps+=[before,name]
        rest=after
    def pieces():
        for step in steps:
            if isinstance(step,bytes):yield step
            else:
                with open_file(step) as f:
                    while part:=f.read(1<<18):yield part.replace(b'<',rb'\u003c')
        yield rest
    return pieces

def write(target,folder,html):
    with target.open('xb') as f:
        for part in parts(lambda name:(folder/name).open('rb'),html)():f.write(part)


def decorate(html, search, offline):
    if search is None:return html
    data=json.dumps(search,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    bundle='<script id="sourceIndex" type="application/json">'+data+'</script>'
    if offline:
        style='<style>'+(HOME/'source.css').read_text(encoding='utf8')+(HOME/'knowledge.css').read_text(encoding='utf8')+'</style>'
        bundle+='<script id="sourceScript">'+(HOME/'knowledge.js').read_text(encoding='utf8')+(HOME/'source.js').read_text(encoding='utf8')+'</script>'
    else:
        style='<link rel="stylesheet" href="/source.css"><link rel="stylesheet" href="/knowledge.css">'
        bundle+='<script src="/knowledge.js"></script><script id="sourceScript" src="/source.js"></script>'
    return html.replace('</head>',style+'</head>',1).replace('</body>',bundle+'</body>',1)

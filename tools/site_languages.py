"""Generate both public site locales offline. Never translate the evidence payloads."""
from pathlib import Path
import hashlib
import json
import re
import sys

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import handbook

DOCS = TOOLS.parent / 'docs'
PAGES = {
    'index': '<a class="git"',
    'team': '</nav></header>',
    'guide': '<div class="related">',
    'studio': '<nav id="nav"',
    'flow': '<a hidden id="back"',
    'demo': '<div class="right tools">',
}
JSON_DATA = re.compile(r'(<script [^>]*type="application/json"[^>]*>.*?</script>)', re.S)
PHRASE = re.compile(r"[\u3400-\u9fff「＋（，。：、！？](?:[^\n<>\"'\x60{}|]*[\u3400-\u9fff。，：？！、）」；…])?")
HAN = re.compile(r'[\u3400-\u9fff]')
CATALOG = {}
for path in sorted((TOOLS / 'i18n').glob('*.json')):
    for key, value in json.loads(path.read_text(encoding='utf8')).items():
        if key in CATALOG or not value.strip():
            raise ValueError(key)
        CATALOG[key] = value

def translate(source):
    def lookup(match):
        key = match[0]
        if HAN.search(key):
            if key not in CATALOG:
                raise ValueError('Missing English copy in tools/i18n for ' + repr(key))
            return CATALOG[key]
        return key
    parts = JSON_DATA.split(source)
    for i, part in enumerate(parts):
        if i % 2 == 0:
            parts[i] = PHRASE.sub(lookup, part).replace('。','.').replace('、',', ').replace('lang="zh-Hant"', 'lang="en"')
        elif 'id="snapshot"' in part.split('>', 1)[0]:
            tag, raw = part.split('>', 1)
            snap = json.loads(raw.removesuffix('</script>'))
            for key in ('cards', 'semantic', 'parser'):
                snap[key] = translate(snap[key])
            snap['workspace']['config']['name'] = 'Demo workspace'
            snap['job']['system'] = 'Library reservations · C# + Delphi + PL/SQL'
            raw = json.dumps(snap, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
            parts[i] = tag + '>' + raw + '</script>'
    return ''.join(parts)

def plain(html):
    return re.sub(r'<!--locale-->.*?<!--/locale-->', '', html, flags=re.S)

def mark(block):
    return '<!--locale-->' + block + '<!--/locale-->'

CSS = """
a#language{display:inline-flex;align-items:center;justify-content:center;gap:6px;
 color:#075e60;background:#e3f7f3;border:1px solid #9bdcd2;border-radius:100px;
 padding:7px 12px;line-height:1.25;font-size:13px;font-weight:650;text-decoration:none;
 white-space:nowrap;letter-spacing:0;min-height:34px;box-sizing:border-box;flex:none}
a#language:hover{background:#bdede4;color:#073a3a}
a#language:focus-visible{outline:3px solid #16b9a4;outline-offset:3px}
@media(max-width:520px){a#language{font-size:12px;padding:6px 9px}}
@media(max-width:365px){#language svg{display:none}}
"""
EXTRA = {
 'index': """
.night a#language{margin-left:auto;background:#12364a;color:#a0f3df;border-color:#387375}
.night a#language:hover{background:#195267}
header.bar{height:auto;min-height:76px;gap:14px}
header.bar nav{margin-left:auto}
@media(max-width:1050px){header.bar{gap:10px;padding-block:12px}header.bar nav{order:3;width:100%;justify-content:space-between;gap:8px}}
@media(max-width:600px){header.bar .git{font-size:0;gap:0;padding:8px}header.bar .git span{display:none}header.bar .brand{font-size:18px}}
@media(max-width:365px){header.bar .brand img{width:26px}header.bar nav a{font-size:12px}header.bar nav a span{display:none}}
html[lang=en] :is(h1,h2,h3,p,.button,button){word-break:normal;overflow-wrap:anywhere}
html[lang=en] .hero h1{font-size:clamp(36px,5vw,72px);line-height:1.08;letter-spacing:-.055em}
""",
 'guide': """@media(max-width:660px){header .bar{flex-wrap:wrap;gap:6px;height:auto;padding:8px 0}
header .related{width:100%;justify-content:flex-end}section{scroll-margin-top:106px}}""",
 'demo': """.top,.tools{flex-wrap:wrap}.top{padding-block:8px}@media(max-width:620px){.top{gap:6px}.top .brand{font-size:15px}.top .tools{margin-left:auto}}""",
 'team': """@media(max-width:540px){header nav .brand{order:-2}header nav #language{order:-1}header nav a:nth-child(2){margin-left:auto}header nav:after{content:"";order:-1;width:100%;height:0}header nav{row-gap:4px}}""",
 'studio': """aside #language{align-self:flex-start;margin:4px 0}aside{overflow-y:auto}""",
 'flow': """header{flex-wrap:wrap;height:auto}"""
}
SCRIPT = """
(function(){
 const link=document.getElementById('language'), target=link.getAttribute('href');
 const key='codecards.web.lang';
 function sync(){
   const zip=document.querySelector('#zip[aria-selected="true"]');
   let hash=location.hash;
   if(zip && (!hash || hash==='#install' || hash==='#curl'))hash='#zip';
   if(!zip && hash==='#zip')hash='#install';
   link.href=target+location.search+hash;
 }
 sync();
 window.addEventListener('hashchange',sync);
 document.addEventListener('click',sync);
 link.addEventListener('click',function(){
   sync();
   try{localStorage.setItem(key,link.hreflang)}catch(e){}
 });
})();
"""
AUTO = """<script>try{if(location.pathname.endsWith('/')&&!location.search&&!location.hash&&localStorage.getItem('codecards.web.lang')==='en')location.replace('en/')}catch(e){}</script>"""
ICON = '<svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><circle cx="10" cy="10" r="8.5"/><ellipse cx="10" cy="10" rx="3.8" ry="8.5"/><path d="M2 10h16"/></svg>'

def decorate(html, name, english):
    marker = PAGES[name]
    if marker not in html:
        raise ValueError('Missing language switch location in '+name)
    filename = name + '.html'
    lang, label, href = ('zh-Hant','繁體中文','../'+filename) if english else ('en','English','en/'+filename)
    switch = f'<a id="language" href="{href}" hreflang="{lang}" lang="{lang}">{ICON}{label}</a>'
    head = ''.join(f'<link rel="alternate" hreflang="{loc}" href="{handbook.SITE}{folder}{filename}">'
                   for loc, folder in [('zh-Hant',''), ('en','en/'), ('x-default','')])
    if name == 'index' and not english:
        head += AUTO
    head += '<style>'+CSS+EXTRA[name]+'</style>'
    html = html.replace('</head>',mark(head)+'</head>',1).replace(marker,mark(switch)+marker,1)
    front, end = html.rsplit('</body>',1)
    return front+mark('<script>'+SCRIPT+'</script>')+'</body>'+end

def generate(check=False):
    def write(path, text):
        if check:
            if path.read_text(encoding='utf8') != text:
                raise ValueError('Run python3 -IB tools/site_languages.py to refresh '+str(path))
        else:
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding='utf8')
    optics = translate((DOCS/'optics.js').read_text(encoding='utf8'))
    write(DOCS/'en/optics.js', optics)
    for name in PAGES:
        path = DOCS/(name+'.html')
        zh = plain(path.read_text(encoding='utf8'))
        en = handbook.render(english=True) if name == 'guide' else zh
        if name == 'guide':
            en = en.replace('>複製</button>', '>Copy</button>').replace('/main/GUIDE.md','/main/GUIDE.en.md')
            en = en.replace('請重啟服務','@RESTART_SAMPLE@')
        en = translate(en).replace('@RESTART_SAMPLE@','請重啟服務')
        if name == 'flow':
            en = en.replace('>1  hops<', '>1 hop<')
        if name == 'team':
            en = en.replace('https://github.com/weizhe0422/codecards/blob/main/GUIDE.md','guide.html')
        if name == 'index':
            en = re.sub(r'optics\.js\?v=[a-f0-9]+','optics.js?v='+hashlib.sha256(optics.encode()).hexdigest()[:10],en)
        en = re.sub(r'((?:href|src)=")(mark\.svg|coast\.css|install\.sh|document-links\.csv|systems\.csv|codecards-demo\.zip|lot-trace\.html|SHA256SUMS\.txt)(?=["?])',r'\1../\2',en)
        write(path, decorate(zh, name, False))
        write(DOCS/'en'/path.name, decorate(en, name, True))

if __name__ == '__main__':
    generate()

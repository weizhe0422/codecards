from pathlib import Path
from urllib.parse import urlsplit
from html.parser import HTMLParser
import sys,zipfile,hashlib,os,json,io,re
os.chdir(Path(__file__).resolve().parent.parent)
def check(ok,reason):
    if not ok:raise ValueError(reason)
class HTML(HTMLParser):
    def __init__(self):
        super().__init__();self.refs=set();self.ids=set();self.controls=set()
    def handle_starttag(self,t,attrs):
        a=dict(attrs)
        if 'id' in a:
            check(a['id'] not in self.ids,a['id'])
            self.ids.add(a['id'])
        for k in ['href','src']:
            if k in a:self.refs.add(a[k])
        for x in ('aria-controls','data-copy','aria-labelledby'):
            if x in a:self.controls.add(a[x])
html=HTML();index=Path('docs/index.html').read_text()
sys.path.insert(0, str(Path(__file__).resolve().parent))
from flow_page import render
from site_languages import plain
flow, flow_url = render()
check(plain(Path('docs/flow.html').read_text()).encode()==flow.encode('utf8'), 'Flow viewer differs from the current template')
check(index.count('href="'+flow_url+'"')>=2, 'Refresh the flow diagram links')
html.feed(index)
check(html.controls<=html.ids,html.controls-html.ids)
for ref in html.refs:
    if ref.startswith('https://'):continue
    check(ref[1:] in html.ids if ref.startswith('#') else (Path('docs')/urlsplit(ref).path).is_file(),ref)
for entry in Path('docs/SHA256SUMS.txt').read_text().splitlines():
    sha,n=entry.split()
    path=Path('dist')/n
    check(sha in index and sha in Path('docs/install.sh').read_text() and n in index,n)
    check(sha==hashlib.sha256(path.read_bytes()).hexdigest(),n)
    with zipfile.ZipFile(path) as z:
        check(z.read('__main__.py')==Path('tools/installer.py').read_bytes(),'installer')
        raw=json.loads(z.read('manifest.json'))
        for f,h in raw['files'].items():
            b=z.read('Layer1/'+f)
            check(hashlib.sha256(b).hexdigest()==h,f)
            if (Path('Layer1')/f).exists():check(b==(Path('Layer1')/f).read_bytes(),f)
    print(n,'OK')
print('Local Pages links and release integrity OK')

# Detect stale artwork and links in both deployment modes.
import xml.etree.ElementTree as ET
logo = Path('docs/mark.svg').read_bytes()
check(Path('Layer1/mark.svg').read_bytes()==logo,'Studio favicon')
paths = [el.get('d') for el in ET.fromstring(logo).iter() if el.get('d')]
for page in [*Path('Layer1').glob('*.html'),*Path('Layer1').glob('*.template'),
             *[Path('Layer1')/p for p in ('validation/report.html','sem/demo.html',
               'sample/Cards.html','impact_demo.py','change_report.py','flow_report.py')],
             Path('docs/demo.html'),Path('docs/flow.html'),Path('docs/studio.html')]:
    body=page.read_text(encoding='utf8')
    check(all(d in body for d in paths), 'Logo mismatch: '+str(page))
    check('color-scheme:dark' not in body, 'Old theme: '+str(page))
preview = Path('docs/studio.html').read_text(encoding='utf8')
for asset in ('studio.css', 'surface.css', 'studio.js'):
    check((Path('Layer1')/asset).read_text(encoding='utf8') in preview, 'Stale preview: '+asset)
for style in Path('Layer1').glob('*.css'):
    check('color-scheme:dark' not in style.read_text(), str(style))
check(plain(Path('docs/demo.html').read_text()).encode()==Path('Layer1/sample/Cards.html').read_bytes(),'Card sample')
install=Path('docs/install.sh').read_text()
for entry in Path('docs/SHA256SUMS.txt').read_text().splitlines():
    digest,name=entry.split()
    version=name.split('-')[1]
    base='https://github.com/weizhe0422/codecards/releases/download/v'+version
    check(base+'/'+name in index and base in install and name in install,'Release URL: '+name)
    with zipfile.ZipFile(Path('dist')/name) as z:
        check(z.read('Layer1/mark.svg')==logo,'Archive favicon')
        check(version in z.read('Layer1/studio.html').decode(),'Studio version')
        check(version in z.read('__main__.py').decode(),'Installer version')
print('Studio, offline reports, branding and release targets OK')

from check_docs import check as check_docs
check_docs()

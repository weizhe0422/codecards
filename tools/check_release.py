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
flow, flow_url = render()
check(Path('docs/flow.html').read_bytes()==flow.encode('utf8'), 'Flow viewer differs from the current template')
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

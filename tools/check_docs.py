"""Check public pages against their templates and the current release metadata."""
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import team_preview
import handbook
import site_languages

def read(name):
    text = (ROOT / name).read_text(encoding='utf8')
    return site_languages.plain(text) if name.startswith('docs/') and name.endswith('.html') else text

def require(ok,msg):
    if not ok:
        raise ValueError(msg)

def check():
    site_languages.generate(check=True)
    ver=team_preview.version()
    require(ver in read('GUIDE.en.md'), 'Refresh English guide')
    for name in ('GUIDE.md','RELEASE.md','Layer1/INSTALL.md','Layer1/FLOWMAP.md','Layer1/UBUNTU.md',
                 'docs/index.html','docs/studio.html','docs/flow.html','docs/team.html'):
        require(ver in read(name), 'Update version in '+name)
    for name in ('docs/index.html','docs/studio.html','docs/flow.html'):
        require('href="team.html"' in read(name),'Missing team preview link: '+name)
    for name in ('README.md','GUIDE.md','Layer1/INSTALL.md','docs/index.html'):
        require('團隊工作區' in read(name),'Missing team instructions: '+name)
    index=read('docs/index.html')
    manual=read('docs/guide.html')
    require(manual==handbook.render(),'Run python3 -IB tools/handbook.py')
    require('href="guide.html"' in index, 'Add the handbook link')
    for slug in re.findall(r'href="guide.html#([^"]+)"',index):
        require('id="'+slug+'"' in manual,'Missing handbook section: '+slug)
    flow=read('docs/flow.html')
    url='flow.html?v='+hashlib.sha256(flow.encode()).hexdigest()[:10]
    require(read('docs/team.html')==team_preview.render(url),'Stale team preview')
    data=json.loads(flow.split('<script type="application/json" id="payload">',1)[1].split('</script>',1)[0])
    require(data['doc']==json.loads(read('Layer1/sample/layer1.json')),'Flow sample differs')
    require('sh offline/install.sh' in index and 'sh offline/install.sh' in read('GUIDE.md'),'Missing offline instructions')
    rows=list(csv.reader(read('docs/document-links.csv').splitlines()))
    require(rows[0]==['title','url','card_id'] and len(rows)>1 and all(len(row)==3 for row in rows),'CSV format')
    template=read('templates/index.html').replace('@FlowURL@',url)
    for osname in ('Mac','Ubuntu'):
        filename='CodeCards-'+ver+'-'+osname+'.zip'
        entry=next(line for line in read('docs/SHA256SUMS.txt').splitlines() if line.endswith('  '+filename))
        require(entry[:64] in index and filename in index,'Stale '+filename)
        size=re.search(re.escape(filename)+r'">下載 ZIP ↓ · ([0-9.]+ MiB)',index)
        require(size,'Missing installer size: '+filename)
        template=template.replace('@'+osname+'SHA@',entry[:64]).replace('@'+osname+'SIZE@',size[1])
    require(template==index,'Install page differs from its template')
    print('Documentation, downloads, CSV and public previews PASS',ver)

if __name__=='__main__':
    check()

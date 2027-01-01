"""Build CodeCards release archives and the matching Pages deployment offline."""
from pathlib import Path
import hashlib,json,zipfile,os,sys
os.chdir(Path(__file__).resolve().parent.parent)
dist=Path('dist')
dist.mkdir(exist_ok=True)
def sha(b):return hashlib.sha256(b).hexdigest()
def add(z,name,b):
    info=zipfile.ZipInfo(name,(2027,1,1,0,0,0))
    info.create_system=3
    info.external_attr=0o100644<<16
    z.writestr(info,b,compress_type=zipfile.ZIP_STORED if name.endswith(('.zip','.tar.gz')) else zipfile.ZIP_DEFLATED,compresslevel=6)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bootstrap
from studio_assets import sync_assets
sync_assets()
files={}
for p in sorted(Path('Layer1').rglob('*')):
    if p.is_symlink():raise ValueError(p)
    if not p.is_file() or '__pycache__' in p.parts or p.suffix in ('.pyc','.pyo') or p.name=='.DS_Store':continue
    name=p.relative_to('Layer1').as_posix()
    if name.startswith(('models/runtime/','models/embed/','models/rank/')):continue
    files[name]=p.read_bytes()
expected={line[66:]:line[:64] for line in Path('Layer1/validation/models.sha256').read_text().splitlines()}
from flow_page import render
flow, flow_url = render()
Path('docs/flow.html').write_bytes(flow.encode('utf8'))
from handbook import render as handbook_page
Path('docs/guide.html').write_text(handbook_page(), encoding='utf8')
from team_preview import render as team_page
Path('docs/team.html').write_text(team_page(flow_url), encoding='utf8')
tokens={'@FlowURL@':flow_url}
checks=''
for osname in ('Mac','Ubuntu'):
    mac=osname=='Mac'
    if not mac:
        for part in ['models','onnx','python']:
            with zipfile.ZipFile('vendor/'+part+'.zip') as z:
                for name in z.namelist():
                    data=z.read(name)
                    if sha(data)!=expected.get(name) or name in files:raise ValueError(name)
                    files[name]=data
        if any(k not in files or sha(files[k])!=v for k,v in expected.items()):raise ValueError('models')
    out=dist/('CodeCards-6.2.0-'+osname+'.zip')
    hashes={}
    with zipfile.ZipFile(out,'w') as z:
        if not mac:
            runtime=Path('vendor/runtime.tar.gz').read_bytes()
            add(z,'runtime.tar.gz',runtime)
            add(z,'install.sh',bootstrap.script('6.2.0',runtime).encode())
        add(z,'__main__.py',Path('tools/installer.py').read_bytes())
        for name in ['README.md','THIRD_PARTY.md','GUIDE.md','GUIDE.en.md','RELEASE.md','SQL-REGRESSION.md','SQL61-VALIDATION.md']:add(z,name,Path(name).read_bytes())
        if mac:
            for rid in ('osx-arm64','osx-x64'):
                base=Path('vendor')/rid
                for needed in ('CodeCards.Roslyn','libcoreclr.dylib','Microsoft.CodeAnalysis.CSharp.dll','LICENSE.txt','ThirdPartyNotices.txt'):
                    if not (base/needed).is_file():raise ValueError(rid+' missing '+needed)
                for path in sorted(base.rglob('*')):
                    if not path.is_file():continue
                    name='.bundled/'+rid+'/'+path.relative_to(base).as_posix()
                    data=path.read_bytes()
                    hashes[name]=sha(data)
                    add(z,'Layer1/'+name,data)
        for name,data in sorted(files.items()):
            if mac and name in ('native/astcli','native/tscli','native/tscli.exe','native/astcli.exe'):continue
            hashes[name]=sha(data)
            add(z,'Layer1/'+name,data)
        add(z,'manifest.json',json.dumps(dict(os=osname,files=hashes),sort_keys=True).encode())
    digest=sha(out.read_bytes())
    if not mac:
        tokens['@BOOT@']=bootstrap.for_zip(out,'6.2.0',digest).rstrip()
    tokens['@'+osname+'SHA@']=digest
    tokens['@'+osname+'SIZE@']='%.1f MiB'%(out.stat().st_size/1048576)
    checks+=digest+'  '+out.name+'\n'
    print(out,len(hashes),digest,flush=True)
for filename in ('index.html','install.sh'):
    text=(Path('templates')/filename).read_text()
    for k,v in tokens.items():text=text.replace(k,v)
    (Path('docs')/filename).write_text(text)
for d in (Path('docs'),dist):(d/'SHA256SUMS.txt').write_text(checks)

from site_languages import generate
generate()

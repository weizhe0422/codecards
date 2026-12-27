"""Recover the optional offline Linux packages from the Ubuntu release ZIP."""
import os,sys,hashlib,tempfile,zipfile
from pathlib import Path
archive=Path(sys.argv[1]).resolve()
os.chdir(Path(__file__).resolve().parent.parent)
def check(b,h,name):
    if hashlib.sha256(b).hexdigest()!=h:raise ValueError('SHA-256 mismatch '+name)
digest=next(x.split()[0] for x in Path('docs/SHA256SUMS.txt').read_text().splitlines() if x.endswith('-Ubuntu.zip'))
check(archive.read_bytes(),digest,'Ubuntu')
v=Path('vendor')
v.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=v) as d,zipfile.ZipFile(archive) as src:
    for part in ['models','python','onnx']:
        name=part+'.zip'
        with zipfile.ZipFile(Path(d)/name,'w',zipfile.ZIP_DEFLATED) as z:
            for line in Path('Layer1/validation/models.sha256').read_text().splitlines():
                h,path=line.split('  ',1)
                if not path.startswith(('models/embed/','models/rank/','models/runtime/')):continue
                which='onnx' if path.startswith('models/runtime/onnxruntime') else 'python' if path.startswith('models/runtime/') else 'models'
                if which!=part:continue
                b=src.read('Layer1/'+path)
                check(b,h,path)
                z.writestr(path,b)
        os.replace(Path(d)/name,v/name)
        print(name,'OK')

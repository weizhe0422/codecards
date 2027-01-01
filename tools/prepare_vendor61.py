"""Recover unchanged dependencies from the verified 6.0.0 installers, offline."""
from pathlib import Path, PurePosixPath
from zipfile import ZipFile
import hashlib
import shutil
import sys

BASE = Path(__file__).resolve().parents[1]
VENDOR = BASE/'vendor'
PIN = {'Ubuntu':'d4f0aaa92c9d709a000ace4a2438664bdd29e790483db8c365bac15820846b85',
       'Mac':'a4d8bc7be3de7ef0bdb715658b0f1a858612c7f3753c624133205da8543105d0'}

def previous(source, platform):
    path=source/('CodeCards-6.0.0-'+platform+'.zip')
    h=hashlib.sha256()
    with path.open('rb') as f:
        for part in iter(lambda:f.read(1<<20),b''):
            h.update(part)
    if h.hexdigest()!=PIN[platform]:
        raise ValueError('Unexpected 6.0.0 '+platform+' archive')
    return ZipFile(path)

def prepare(source):
    VENDOR.mkdir(exist_ok=True)
    with previous(source,'Ubuntu') as linux, previous(source,'Mac') as mac:
        with linux.open('runtime.tar.gz') as src, (VENDOR/'runtime.tar.gz').open('wb') as dst:
            shutil.copyfileobj(src,dst)
        for group,prefix in [('models','models/rank/'),('onnx','models/embed/'),('python','models/runtime/')]:
            with ZipFile(VENDOR/(group+'.zip'),'w') as bundle:
                for path in sorted(linux.namelist()):
                    if path.startswith('Layer1/'+prefix) and not path.endswith('/'):
                        bundle.writestr(path[len('Layer1/'):],linux.read(path))
        for arch in ('osx-arm64','osx-x64'):
            root=VENDOR/arch
            prefix='Layer1/.bundled/'+arch+'/'
            for path in sorted(mac.namelist()):
                if path.startswith(prefix) and not path.endswith('/'):
                    name=PurePosixPath(path[len(prefix):])
                    if name.is_absolute() or '..' in name.parts:
                        raise ValueError(path)
                    dest=root/name
                    dest.parent.mkdir(exist_ok=True,parents=True)
                    dest.write_bytes(mac.read(path))
            expected={n[len(prefix):] for n in mac.namelist() if n.startswith(prefix) and not n.endswith('/')}
            if expected!={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}:
                raise ValueError('Use a clean vendor directory for '+arch)
    print('Verified 6.0.0 dependencies for Ubuntu x64, Mac arm64 and x64')

if __name__=='__main__':
    prepare(Path(sys.argv[1]))

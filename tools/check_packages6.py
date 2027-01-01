"""Cross-check the release archives, packaged sources, runtimes and offline parts."""
from pathlib import Path
from zipfile import ZipFile
import hashlib, json, struct, tarfile
ROOT=Path(__file__).resolve().parents[1]
VERSION=(ROOT/'README.md').read_text(encoding='utf8').splitlines()[0].split('v')[-1]
def check():
    names=['CodeCards-'+VERSION+'-'+os+'.zip' for os in ['Mac','Ubuntu']]
    old=(ROOT/'docs/SHA256SUMS.txt').read_text(encoding='utf8')
    assert old==(ROOT/'dist/SHA256SUMS.txt').read_text(encoding='utf8')
    archives=[ROOT/'dist'/n for n in names]
    for p in archives:
        assert hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name in old
    with ZipFile(archives[0]) as mac,ZipFile(archives[1]) as ubuntu:
        portable=[]
        for archive in [mac,ubuntu]:
            assert len(set(archive.namelist()))==len(archive.namelist())
            assert archive.testzip() is None
            for n in ['GUIDE.md','GUIDE.en.md','README.md','RELEASE.md','SQL-REGRESSION.md','SQL61-VALIDATION.md','THIRD_PARTY.md']:
                assert archive.read(n)==(ROOT/n).read_bytes(),n
            assert archive.read('__main__.py')==(ROOT/'tools/installer.py').read_bytes()
            files=json.loads(archive.read('manifest.json'))['files']
            for n,digest in files.items():
                assert hashlib.sha256(archive.read('Layer1/'+n)).hexdigest()==digest
            portable.append(files)
        for n,h in portable[0].items():
            if not n.startswith('.bundled/'):assert portable[1][n]==h,n
        with ubuntu.open('runtime.tar.gz') as raw,tarfile.open(fileobj=raw,mode='r|gz') as tf:
            helper=None
            for member in tf:
                if member.name.lstrip('./')=='roslyn/CodeCards.Roslyn.dll':
                    helper=tf.extractfile(member).read()
        assert helper and helper.startswith(b'MZ')
        pos=struct.unpack_from('<I',helper,0x3c)[0]
        assert helper[pos:pos+4]==b'PE\0\0'
        # Check the CLI header for a managed, architecture-neutral assembly.
        pe=pos+24
        directory=pe+(96 if struct.unpack_from('<H',helper,pe)[0]==0x10b else 112)
        rva=struct.unpack_from('<I',helper,directory+14*8)[0]
        first=pe+struct.unpack_from('<H',helper,pos+20)[0]
        flags=None
        for j in range(struct.unpack_from('<H',helper,pos+6)[0]):
            size,base,rawsize,offset=struct.unpack_from('<IIII',helper,first+j*40+8)
            if base<=rva<base+size:
                flags=struct.unpack_from('<I',helper,offset+rva-base+16)[0]
        assert flags is not None and flags&1 and not flags&2
        for platform,cpu in [('osx-arm64',0x100000c),('osx-x64',0x1000007)]:
            path='Layer1/.bundled/'+platform+'/'
            for n in ['CodeCards.Roslyn','libcoreclr.dylib']:
                header=struct.unpack_from('<II',mac.read(path+n))
                assert header==(0xfeedfacf,cpu),(n,header)
            assert helper==mac.read(path+'CodeCards.Roslyn.dll')
            assert mac.read(path+'Microsoft.CodeAnalysis.CSharp.dll')
            assert 'net10.0' in mac.read(path+'CodeCards.Roslyn.runtimeconfig.json').decode()
        print('Native Mac arm64/x64 launchers and runtimes, matching portable .NET 10 helper OK')
    offline=ROOT/'offline'
    h=hashlib.sha256()
    for item in (offline/'SHA256SUMS.txt').read_text().splitlines():
        expected,name=item.split()
        b=(offline/name).read_bytes()
        assert hashlib.sha256(b).hexdigest()==expected
        h.update(b)
    assert h.hexdigest()+'  '+names[1] in old
    assert h.hexdigest() in (offline/'install.sh').read_text()
    print('Release manifests, documents, shared payload, archives and split Ubuntu installer OK')
if __name__=='__main__':check()

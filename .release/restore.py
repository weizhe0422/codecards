"""Reassemble the reviewed binaries from v5.1.0 and release-only deltas.
Check all archive digests before using an installer or publishing anything."""
import json, lzma, hashlib, gzip, subprocess, zipfile
from pathlib import Path
PATCH=Path(__file__).parent
def verified(data,h):
    got=hashlib.sha256(data).hexdigest()
    if got!=h:raise ValueError(f'Digest {got}, expected {h}')
    return data
def reconstruct(key,base,path,extra=None):
    rows,data=lzma.decompress((PATCH/(key+'.xz')).read_bytes()).split(b'\n',1)
    pos=0
    with path.open('wb') as writer:
        for source,n in json.loads(rows):
            if source==-1:
                block=data[pos:pos+n];pos+=n
            elif source==-2:block=extra
            elif source>=0:block=base[source:source+n]
            else:raise ValueError('range')
            if len(block)!=n:raise ValueError('length')
            writer.write(block)
    assert len(data)==pos
    print('Reassembled',path,path.stat().st_size,flush=True)
dist=Path('dist')
dist.mkdir(exist_ok=True)
release={row.split()[1]:row.split()[0] for row in Path('docs/SHA256SUMS.txt').read_text().splitlines()}
for osname,key in [('Mac','b143c7658641a89b378348776bd8674ded61284f0e011263173f91c36be8fe02'),
                   ('Ubuntu','4444298e1b6535de133b5db0a064fa3e68d6accf53e65583d5f17091b63ad2fa')]:
    old=Path('prev')/('CodeCards-5.1.0-'+osname+'.zip')
    base=verified(old.read_bytes(),key)
    extra=None
    if osname=='Ubuntu':
        with zipfile.ZipFile(old) as z:raw=gzip.decompress(z.read('runtime.tar.gz'))
        unpacked=PATCH/'runtime.tar'
        reconstruct('runtime',raw,unpacked)
        del raw
        verified(unpacked.read_bytes(),'b40fa479a1843f9c8ecc40648a87daa32d118b466bafad5acb56b74eeb75d414')
        extra=verified(subprocess.check_output(['gzip','-6','-n','-c',unpacked]),
            '24d1df373463d474432f2950e3ebc38093d55fd0d131e4187f3be5efd5a4e8e6')
        unpacked.unlink()
    dest=dist/('CodeCards-6.0.0-'+osname+'.zip')
    reconstruct(osname,base,dest,extra)
    print(osname,'SHA256',hashlib.sha256(verified(dest.read_bytes(),release[dest.name])).hexdigest(),flush=True)
(dist/'SHA256SUMS.txt').write_bytes(Path('docs/SHA256SUMS.txt').read_bytes())

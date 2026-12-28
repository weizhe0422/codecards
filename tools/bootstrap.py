"""Render a shell installer that can bootstrap a verified ZIP without unzip."""
import hashlib
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def script(version, runtime, fullsha=None):
    src = (ROOT / 'templates/ubuntu.sh').read_text()
    env = (ROOT / 'templates/env.sh').read_text().strip()
    # The archive starts with a ZIP_STORED entry, no extra fields or data descriptor.
    end = 30 + len('runtime.tar.gz') + len(runtime)
    for key, value in dict(ENV=env, VERSION=version, RUNTIME=hashlib.sha256(runtime).hexdigest(),
                           SIZE=len(runtime), END=end, FULLSHA=fullsha or 'extract-first').items():
        src = src.replace('@' + key + '@', str(value))
    return src


def for_zip(path, version, sha):
    with zipfile.ZipFile(path) as z:
        info = z.getinfo('runtime.tar.gz')
        if info.header_offset or info.compress_type != zipfile.ZIP_STORED or info.extra:
            raise ValueError('Unexpected runtime ZIP layout')
        runtime = z.read(info)
    with path.open('rb') as f:
        f.seek(30 + len(info.filename))
        if f.read(len(runtime)) != runtime:
            raise ValueError('Runtime offset mismatch')
    return script(version, runtime, sha)

"""Mirror the latest stable Ubuntu installer without executing release code."""
import hashlib
import json
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

REPO = 'weizhe0422/codecards'
VERSION = r'(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)'
PACKAGE = re.compile(r'CodeCards-(' + VERSION + r')-Ubuntu\.zip', re.ASCII)
SUMS = 'SHA256SUMS.txt'
LIMIT = 100 * 1024 * 1024


def latest():
    meta = json.loads(subprocess.check_output(
        ['gh', 'api', 'repos/' + REPO + '/releases/latest']))
    tag = meta['tag_name']
    if meta['draft'] or meta['prerelease'] or not re.fullmatch('v' + VERSION, tag, re.ASCII):
        raise ValueError('Expected a stable vX.Y.Z release')
    return tag


def download(url, dest, limit):
    subprocess.run(['curl', '--proto', '=https', '-fsSL', '--retry', '4',
                    '--retry-all-errors', '--max-time', '120', '--max-filesize',
                    str(limit), '-o', str(dest), url], check=True)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def checksum(path, name):
    matches = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        sha, file = line.split()
        if file == name:
            matches.append(sha)
    if len(matches) != 1 or not re.fullmatch('[0-9a-f]{64}', matches[0]):
        raise ValueError(f'Missing or ambiguous SHA-256 for {name} in {path.name}')
    return matches[0]


def version(value):
    return tuple(map(int, value.split('.')))


def sync(root):
    tag = latest()
    name = f'CodeCards-{tag[1:]}-Ubuntu.zip'
    folder = root / 'offline'
    if folder.is_symlink():
        raise ValueError('Unexpected offline symlink')
    previous = [p for p in folder.glob('CodeCards-*-Ubuntu.zip') if PACKAGE.fullmatch(p.name)]
    if any(version(PACKAGE.fullmatch(p.name)[1]) > version(tag[1:]) for p in previous):
        raise ValueError('Refusing to downgrade offline installer')
    base = f'https://github.com/{REPO}/releases/download/{tag}/'
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)
        archive = stage / name
        # main may already be preparing the next version. Check the release tag.
        download(f'https://raw.githubusercontent.com/{REPO}/{tag}/docs/{SUMS}',
                 stage / 'tag.txt', 65536)
        download(base + SUMS, stage / SUMS, 65536)
        expected = checksum(stage / 'tag.txt', name)
        if checksum(stage / SUMS, name) != expected:
            raise ValueError('Release SHA-256 differs from the tagged checksum')
        download(base + name, archive, LIMIT)
        if archive.stat().st_size > LIMIT or digest(archive) != expected:
            raise ValueError('Installer exceeds 100 MiB or SHA-256 does not match')
        with zipfile.ZipFile(archive) as z:
            if ('__main__.py' not in z.namelist() or
                    json.loads(z.read('manifest.json'))['os'] != 'Ubuntu' or z.testzip()):
                raise ValueError('Invalid Ubuntu installer')
        if latest() != tag:
            raise RuntimeError('Latest release changed during verification. Retry sync.')
        (stage / SUMS).write_text(f'{expected}  {name}\n', encoding='ascii')
        folder.mkdir(exist_ok=True)
        archive.replace(folder / name)
        (stage / SUMS).replace(folder / SUMS)
        for old in previous:
            if old.name != name:
                old.unlink()
        print(f'Verified {name}  SHA-256 {expected}', flush=True)


if __name__ == '__main__':
    sync(Path(__file__).resolve().parents[1])

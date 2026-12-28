"""Exercise offline updates using small in-memory release assets."""
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync_ubuntu as mirror


class SyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / 'offline'
        self.folder.mkdir()
        (self.folder / 'README.md').write_text('keep')
        (self.folder / 'CodeCards-2.9.0-Ubuntu.zip').write_bytes(b'previous')
        (self.folder / mirror.SUMS).write_text('previous checksum')
        self.tag = 'v2.10.0'
        self.name = 'CodeCards-2.10.0-Ubuntu.zip'
        self.meta = dict(tag_name=self.tag, draft=False, prerelease=False)
        self.package()
        self.initial = self.snapshot()

    def package(self, system='Ubuntu'):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('__main__.py', 'raise AssertionError')
            z.writestr('manifest.json', json.dumps(dict(os=system)))
        self.data = buf.getvalue()
        self.line = hashlib.sha256(self.data).hexdigest() + '  ' + self.name + '\n'
        self.release = self.tagged = '0' * 64 + '  Mac.zip\n' + self.line

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.folder.iterdir()}

    def download(self, url, dest, limit):
        if url == f'https://raw.githubusercontent.com/{mirror.REPO}/{self.tag}/docs/{mirror.SUMS}':
            dest.write_text(self.tagged)
        else:
            self.assertEqual(url, f'https://github.com/{mirror.REPO}/releases/download/{self.tag}/{dest.name}')
            if dest.name == mirror.SUMS:
                dest.write_text(self.release)
            else:
                self.assertEqual(dest.name, self.name)
                dest.write_bytes(self.data)

    def update(self, *responses):
        with patch.object(mirror, 'download', self.download), patch.object(
                mirror.subprocess, 'check_output', side_effect=[
                    json.dumps(r) for r in (responses or (self.meta, self.meta))]):
            mirror.sync(self.root)

    def reject(self, *responses):
        with self.assertRaises((ValueError, RuntimeError)):
            self.update(*responses)
        self.assertEqual(self.snapshot(), self.initial)

    def test_upgrade_and_replay(self):
        for _ in range(2):
            self.update()
            self.assertEqual(self.snapshot(), {
                self.name: self.data, mirror.SUMS: self.line.encode(), 'README.md': b'keep'})

    def test_wrong_platform(self):
        self.package('Mac')
        self.reject()

    def test_damaged_asset(self):
        self.data += b'damaged'
        self.reject()

    def test_checksum_disagreement(self):
        self.tagged = 'f' * 64 + self.line[64:]
        self.reject()

    def test_missing_or_duplicate_checksum(self):
        for self.release in ('', self.line * 2):
            self.reject()

    def test_version_guard(self):
        for update in (dict(draft=True), dict(prerelease=True), dict(tag_name='v2.8.9'),
                       dict(tag_name='v2.10.1-beta'), dict(tag_name='v2.10.0/extra')):
            self.reject(dict(self.meta, **update))

    def test_release_changed(self):
        self.reject(self.meta, dict(self.meta, tag_name='v2.10.1'))

    def test_size_guard(self):
        with patch.object(mirror, 'LIMIT', len(self.data) - 1):
            self.reject()


if __name__ == '__main__':
    unittest.main()

"""Generate the public Studio preview with the bundled demo on Linux x86-64."""
import json
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
L = ROOT / 'Layer1'
sys.path.insert(0, str(L))
from jobs import Manager
import studio_config


def preview():
    parsers = ['builtin', 'ast', 'tree']
    with tempfile.TemporaryDirectory() as tmp:
        manager = Manager(Path(tmp) / 'runs')
        key = manager.start(dict(demo=True, mixedDemo=True, parsers=parsers, auto=True, cards_only=True))
        for _ in range(600):
            if manager.active is None:
                break
            time.sleep(.1)
        row = manager.items[key]
        if row['state'] != 'done':
            raise RuntimeError(row.get('note'))
        fields = ('state', 'system', 'branch', 'commit', 'started', 'parsers', 'counts', 'coverage', 'work', 'language_files')
        job = {k: row[k] for k in fields}
        job['id'] = 'example'
        print(job)
        config = dict(studio_config.DEFAULT, name='範例工作區', parsers=parsers)
        with zipfile.ZipFile(manager.folder(key) / 'result.zip') as result:
            snap = dict(workspace=dict(ready=True, roslyn=True, private=False, model='', port=0, config=config),
                        job=job, cards=result.read('Cards.html').decode(),
                        parser=result.read('Parser.html').decode(),
                        semantic=(L / 'sem/demo.html').read_text(encoding='utf8'))
    data = json.dumps(snap, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    html = (L / 'studio.html').read_text(encoding='utf8')
    policy = ("default-src 'none'; frame-src 'self' about:; style-src 'unsafe-inline'; "
              "script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'")
    html = html.replace('<meta name="local-token" content="@TOKEN@">',
                        f'<meta http-equiv="Content-Security-Policy" content="{policy}">')
    html = html.replace('<title>', '<title>預覽 · ')
    html = html.replace('<div class="bottom">','<div class="bottom"><a href="./">← 安裝首頁</a>')
    html = html.replace('<link rel="stylesheet" href="/studio.css">',
                        '<style>' + (L / 'studio.css').read_text(encoding='utf8') + '</style>')
    html = html.replace('<link rel="stylesheet" href="/surface.css">',
                        '<style>' + (L / 'surface.css').read_text(encoding='utf8') + '</style>')
    html = html.replace('<script src="/studio.js"></script>',
                        '<script>' + (L / 'studio.js').read_text(encoding='utf8') + '</script>')
    html = html.replace('<!--snapshot-->', '<script type="application/json" id="snapshot">' + data + '</script>')
    if any(s in html for s in ('/workspace/', tmp, '/Users/', '/home/', '@TOKEN@')):
        raise ValueError('Local path or placeholder found')
    from team_preview import studio_link
    (ROOT / 'docs/studio.html').write_text(studio_link(html), encoding='utf8')


if __name__ == '__main__':
    preview()

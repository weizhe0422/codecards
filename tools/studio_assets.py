"""Regenerate first-party offline previews from Studio's templates."""
from pathlib import Path
import json
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LAYER = ROOT / 'Layer1'
sys.path.insert(0, str(LAYER))
import card_contract
import make_demo


def sync_assets():
    def read(name):
        return (LAYER / name).read_text(encoding='utf8')

    mark = (ROOT / 'docs/mark.svg').read_bytes()
    (LAYER / 'mark.svg').write_bytes(mark)
    doc = json.loads(read('sample/layer1.json'))
    card_contract.validate(doc)
    cards = card_contract.viewer(doc).encode('utf8')
    for dest in (LAYER / 'sample/Cards.html', ROOT / 'docs/demo.html'):
        dest.write_bytes(cards)
    make_demo.build(LAYER / 'CodeCards-Replay.html')
    data = json.loads(read('sem/demo.json'))
    page = read('semantic.html').replace('@TOKEN@', '')
    page = page.replace('<link rel="stylesheet" href="/semantic.css">',
                        '<style>' + read('semantic.css') + '\n' + read('toolbar.css') + '</style>')
    page = page.replace('<script src="/semantic.js"></script>',
                        '<script>' + read('semantic.js') + '</script>')
    page = page.replace('<script id="sample"', '<noscript>請啟用 JavaScript 以檢視圖書預約範例。</noscript><script id="sample"')
    page = page.replace('@EXAMPLE@', json.dumps(data, ensure_ascii=False).replace('<', r'\u003c'))
    (LAYER / 'sem/demo.html').write_bytes(page.encode('utf8'))
    with zipfile.ZipFile(ROOT / 'docs/codecards-demo.zip', 'w') as z:
        for name in ('PKG_BOOK.pkb', 'README.md', 'Reserve.dfm', 'Reserve.pas'):
            raw = (ROOT / 'demo' / name).read_bytes()
            if name != 'README.md' and raw != (LAYER / 'example' / name).read_bytes():
                raise ValueError('Sample differs from Studio: ' + name)
            z.writestr(zipfile.ZipInfo(name, (2026, 12, 28, 0, 0, 0)), raw,
                       compress_type=zipfile.ZIP_DEFLATED)


if __name__ == '__main__':
    sync_assets()

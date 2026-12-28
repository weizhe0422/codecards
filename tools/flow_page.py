"""Bundle the public flow viewer without changing the demo's source receipt."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / 'Layer1'))
import atlas

def render():
    doc = json.loads((ROOT / 'Layer1/sample/layer1.json').read_bytes())
    # Keep the Git receipt produced by the original scan. Do not invent a new one.
    current = (ROOT / 'docs/flow.html').read_text(encoding='utf8')
    start = '<script type="application/json" id="payload">'
    data = json.loads(current.split(start, 1)[1].split('</script>', 1)[0])
    if data['doc'] != doc:
        raise ValueError('Re-export the public flow from the updated sample first.')
    view = atlas.payload(doc, data.get('proof'), data.get('engine', ''))
    from team_preview import flow_link
    page = flow_link(atlas.page(view, offline=True))
    digest = hashlib.sha256(page.encode('utf8')).hexdigest()[:10]
    return page, 'flow.html?v=' + digest

if __name__ == '__main__':
    print(render()[1])

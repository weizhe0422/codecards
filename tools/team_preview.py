"""Build a static tour from the same public evidence as the flow viewer."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
def version():
    title = (ROOT / 'README.md').read_text(encoding='utf8').splitlines()[0]
    return re.fullmatch(r'# CodeCards Studio v(\d+\.\d+\.\d+)', title)[1]

def render(flow_url):
    sample = json.loads((ROOT / 'Layer1/sample/layer1.json').read_bytes())
    data = json.dumps(sample, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    page = (ROOT / 'templates/team.html').read_text(encoding='utf8')
    return page.replace('@VERSION@', version()).replace('@FlowURL@', flow_url).replace('@SAMPLE@', data)

def studio_link(html):
    # Only the public preview is patched. Never alter Studio's authenticated UI.
    marker = '<nav id="nav">'
    if marker not in html:
        raise ValueError('Studio navigation changed')
    return html.replace(marker, '<a class="tour" href="team.html">團隊工作區示範 ↗</a>'+marker, 1).replace(
        '</head>', '<style>.tour{display:block;font-size:14px;font-weight:650;color:#006d68;padding:10px 12px;background:#e4f6f2;border-radius:10px;text-decoration:none}</style></head>', 1)

def flow_link(html):
    marker = '<a hidden id="back"'
    if marker not in html:
        raise ValueError('Flow navigation changed')
    return html.replace(marker,'<a href="team.html">團隊工作區示範 ↗</a>'+marker,1)

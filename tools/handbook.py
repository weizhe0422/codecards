"""Render the project's constrained GUIDE.md format, offline and without dependencies."""
from pathlib import Path
from html import escape
import re

ROOT = Path(__file__).resolve().parents[1]
SLUGS = {
    '從程式碼追到欄位與規則': 'knowledge',
    '6.1 功能速查': 'overview',
    'C# SQL 解析與原文搜尋': 'sql',
    '影響追蹤與審核': 'lineage',
    '批次管理系統': 'fleet',
    'Expert Agent': 'expert',
    'Ubuntu 安裝與升級': 'ubuntu',
    'macOS 安裝': 'mac',
    '安全與接手': 'guard',
    '團隊工作區': 'team',
    '匯入快照或登錄分支': 'sources',
    '從 E042 查到文件': 'links',
    '工單回歸與模型問答': 'issues',
    '建卡品質與共用規則': 'quality',
    '本機帳號與權限': 'roles',
    'GitLab Push Hook': 'gitlab',
    'Roslyn': 'roslyn',
    '地端 LLM 驗證': 'llm',
    '無桌面的 Ubuntu': 'headless',
    'Studio 單次分析': 'single',
    '版本及資料': 'storage',
    '原始碼建置與回放': 'build',
}
SITE = 'https://weizhe0422.github.io/codecards/'

def inline(text):
    def replace(m):
        code,strong,label,url=m.groups()
        if code:return '<code>'+escape(code)+'</code>'
        if strong:return '<strong>'+escape(strong)+'</strong>'
        if not url.startswith(('https://','#')):raise ValueError('Unsupported link in guide')
        if url.startswith(SITE):url=url[len(SITE):] or './'
        return '<a href="'+escape(url)+'">'+escape(label)+'</a>'
    out=[]
    pos=0
    for match in re.finditer(r'`([^`]+)`|\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)]+)\)',text):
        out.extend([escape(text[pos:match.start()]),replace(match)])
        pos=match.end()
    return ''.join(out)+escape(text[pos:])

def blocks(body):
    lines=iter(body.strip().splitlines())
    out=[]
    for s in lines:
        if not s.strip():continue
        if s.startswith(('~~~','```')):
            code=[]
            for row in lines:
                if row.strip()==s[:3]:break
                code.append(row)
            else:raise ValueError('Unclosed guide code block')
            out.append('<div class="snippet"><button type="button">複製</button><pre><code>'+escape('\n'.join(code))+'</code></pre></div>')
        elif s.startswith('|'):
            def row(raw,cell):
                return '<tr>'+''.join(f'<{cell}>{inline(c.strip())}</{cell}>' for c in raw.strip('|').split('|'))+'</tr>'
            out.append('<div class="scroll"><table><thead>'+row(s,'th')+'</thead><tbody>')
            if not next(lines).startswith('|---'):raise ValueError('Expected table delimiter')
            for raw in lines:
                if not raw:break
                if not raw.startswith('|'):raise ValueError('Expected table row')
                out.append(row(raw,'td'))
            out.append('</tbody></table></div>')
        elif re.match(r'^(?:- |\d+\. )',s):
            kind='ul' if s.startswith('- ') else 'ol'
            out.append('<'+kind+'>')
            while s:
                out.append('<li>'+inline(re.sub(r'^(?:- |\d+\. )','',s))+'</li>')
                s=next(lines,'')
            out.append('</'+kind+'>')
        else:out.append('<p>'+inline(s)+'</p>')
    return '\n'.join(out)

def render(english=False):
    md=(ROOT/('GUIDE.en.md' if english else 'GUIDE.md')).read_text(encoding='utf8')
    if english:
        md=md.replace(SITE+'en/', SITE)
        anchors='overview knowledge sql lineage fleet expert ubuntu mac team sources links issues guard quality roles gitlab roslyn llm headless single storage build'.split()
        if set(anchors)!=set(SLUGS.values()):raise ValueError('Review English guide anchors')
    title=md.splitlines()[0].removeprefix('# ')
    source=re.split(r'^(#{2,3}) (.+)$',md,flags=re.M)
    toc=[]
    chapters=[]
    for level,title_text,body in zip(source[1::3],source[2::3],source[3::3]):
        slug=anchors[len(toc)] if english else SLUGS[title_text]
        depth=len(level)
        toc.append(f'<a class="h{depth}" href="#{slug}">{escape(title_text)}</a>')
        chapters.append(f'<section id="{slug}"><h{depth}>{escape(title_text)}</h{depth}>'+blocks(body)+'</section>')
    if len(set(toc))!=len(SLUGS) or len(toc)!=len(SLUGS):raise ValueError('Review guide anchors')
    template=(ROOT/'templates/guide.html').read_text(encoding='utf8')
    return (template.replace('@TITLE@',escape(title)).replace('@TOC@','\n'.join(toc))
            .replace('@INTRO@',blocks(source[0].split('\n',1)[1])).replace('@SECTIONS@','\n'.join(chapters)))

if __name__=='__main__':
    (ROOT/'docs/guide.html').write_text(render(),encoding='utf8')

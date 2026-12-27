"""Portable, script-contained change report and UTF-8 spreadsheets."""
from pathlib import Path
import csv,io,json,zipfile,re
HOME=Path(__file__).resolve().parent

def sheet(rows):
    f=io.StringIO(newline='')
    writer=csv.writer(f,quoting=csv.QUOTE_ALL)
    for row in rows:
        cells=['' if v is None else str(v) for v in row]
        writer.writerow(["'"+s if re.match(r'^[\s\ufeff]*[=+@-]',s) else s for s in cells])
    return f.getvalue().encode('utf-8-sig')

def package(report,path):
    refs=[r['sha'] for r in report['refs']]
    tests=[['測試','優先級','變更','物件','系統','站點','環境','入口','情境','條件','步驟','預期結果','證據','狀態','基準 SHA','目標 SHA','相依快照版本']]
    impacts=[['路徑','變更','物件','系統','站點','環境','資料庫','分支','相依版本','類別','操作','來源','條件','路徑證據','基準 SHA','目標 SHA']]
    names={c['id']:c['name'] for c in report['changes']}
    for t in report['tests']:
        tests.append([t['id'],t['priority'],t['change'],names[t['change']],t['system'],t['fab'],t['environment'],t['entry'],t['theme'],
                      ' / '.join(t['conditions']),t['action'],t['expect'],' '.join(t['paths']),t['status'],*refs,t['commit']])
    for c in report['changes']:
        for r in c['routes']:
            chain=' → '.join(f"{x['system']} / {x['name']} ({x['file']} L{x['line']} @ {x['commit']})" for x in r['chain'])
            if r.get('other_chain'):chain+=' / 目標版本 '+refs[1]
            impacts.append([r['id'],c['id'],c['name'],r['system'],r['fab'],r['environment'],r['db'],r['branch'],r['commit'],r['why'],r['op'],r['side'],' AND '.join(r['conditions']),chain,*refs])
    raw=json.dumps(report,ensure_ascii=False,separators=(',',':'))
    def read(f):return (HOME/f).read_text(encoding='utf8')
    page="""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>CodeCards · 變更影響報告</title><style>"""+read('ui.css')+read('change.css')+"""</style></head><body>
<header><div class="wrap row nav"><b class="brand">CodeCards</b><span class="divider">Change Impact 1.4</span><span class="push">離線報告</span></div></header>
<main class="wrap" id="viewer"></main><script type="application/json" id="snapshot">"""+raw.replace('<',r'\u003c')+"""</script><script>"""+read('change.js')+"""
mountChange(document.getElementById('viewer'),JSON.parse(document.getElementById('snapshot').textContent));</script></body></html>"""
    with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('report.json',raw)
        z.writestr('Change-Impact.html',page.encode())
        z.writestr('Regression.csv',sheet(tests))
        z.writestr('Impact.csv',sheet(impacts))

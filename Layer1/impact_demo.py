"""Real scans of small fictitious projects. No external repos or databases."""
import json,tempfile
from pathlib import Path
from build_cards import compile_cards
from impact import HOME,compact,Index

def fixtures():
    result=[]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        def scan(fab,system,files,db='LIBRARY.BOOK',env='TEST'):
            job='sample'+str(len(result)+1)
            src=root/job
            src.mkdir()
            for name,text in files.items():(src/name).write_text(text,encoding='utf8')
            cfg=json.loads((HOME/'flow_config.json').read_text(encoding='utf8'))
            cfg.update(system=system,revision='demo-'+job,environment=env,fab=fab,db_service=db)
            cfg['patterns'][0]['service']='LibraryGateway'
            config=root/'config.json'
            config.write_text(json.dumps(cfg),encoding='utf8')
            doc=compile_cards(src,config,root/(job+'-out'))
            result.append((job,'release/'+fab,compact(doc)))
        def example(name):return (HOME/'example'/name).read_text(encoding='utf8')
        for fab in ('SITE_A','SITE_B'):
            scan(fab,'圖書預約',{f:example(f) for f in ['Reserve.pas','Reserve.dfm']})
            scan(fab,'庫存程序庫',{'PKG_BOOK.pkb':example('PKG_BOOK.pkb')})
            scan(fab,'庫存看板',{'StockView.pas':"""unit StockView;
interface
uses SqlTransport;
implementation
procedure TStockView.Refresh;
begin
  SubmitSQL('select available_qty from BOOK_INVENTORY where book_id = :id');
end;
procedure TStockView.History;
begin
  SubmitSQL('select * from RESERVATION where book_id = :id');
end;
end.""",'SqlTransport.pas':(HOME/'flow_demo/SqlTransport.pas').read_text(encoding='utf8')})
        scan('SITE_B','跨區調撥',{'Move.pas':"""unit Move;
interface
implementation
procedure TMove.Submit(Approved:Boolean);
begin
  if Approved then
    CommonService.Execute('update BOOK_INVENTORY set available_qty = :qty where book_id = :id');
end;
end."""})
        return result

def generate(output):
    index=Index(fixtures())
    catalog=index.catalog()
    answers=[index.query(t['kind'],t['name']) for t in catalog['targets']]
    payload=json.dumps(dict(catalog=catalog,answers=answers),ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    def read(f):return (HOME/f).read_text(encoding='utf8')
    page="""<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<meta name="theme-color" content="#f5f8fa"><title>CodeCards · 影響分析</title><style>"""+read('ui.css')+read('impact.css')+"""</style>
<body><header><div class="wrap row nav"><svg width="34" height="34" viewBox="0 0 48 48" aria-hidden="true"><path fill="#00a995" d="M4 35.5 1 17.6a4.8 4.8 0 0 1 4-5.5L37 6.7a4.6 4.6 0 0 1 5.3 3.8l.6 3.5H10a6 6 0 0 0-6 6z"/>  <rect x="5" y="15" width="42" height="26.5" rx="5" fill="#102944"/>  <g fill="none" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round">    <path stroke="#fff" d="m19.1 23.6-6 4.8 6 4.8m13.8-9.6 6 4.8-6 4.8"/>    <path stroke="#58e3c5" d="m28.8 20.7-5.6 15.1"/>  </g></svg><div class="brand">CodeCards</div><span class="divider">Impact Analysis 1.3</span><small class="push" style="color:#006d68">離線範例</small></div></header>
<main class="wrap" id="impact"></main>
<script type="application/json" id="snapshot">"""+payload+"""</script><script>"""+read('impact.js')+"""
mountImpact(document.getElementById('impact'),JSON.parse(document.getElementById('snapshot').textContent));</script></body></html>"""
    output.write_text(page,encoding='utf8')
if __name__=='__main__':
    import sys
    generate(Path(sys.argv[1]))

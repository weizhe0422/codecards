"""Independent ranking tests against a real Git repo and team workspace. Default records observations, --strict is the acceptance test."""
import sys
from test_captions import Workspace, unit, form, button, codes
ctx=Workspace()
ctx.setUp()
errors=[]
def require(ok,message):
    if not ok:errors.append(message)
try:
    files={}
    def add(i,title):
        title=codes(title)
        cls='TScreen%d'%i
        files['U%d.pas'%i]=unit().replace('TfrmLot',cls).replace('uLot','U%d'%i)
        files['U%d.dfm'%i]=form(button(title),cls=cls)
    for i,t in enumerate(['機台(1)','機台(2)','版本1.0','版本10','查詢(&Q)','查 詢','查詢批號','查詢機台','查詢機台(A)','查詢機台(B)','產線(1)','產線(2)','R&&D','R','安裝(A)','安裝(B)','關閉(&C)','E&xit']):
        add(i,t)
    for i in range(30):add(50+i,'分站('+chr(65+i)+')' if i<26 else '分站('+str(i-25)+')')
    state=ctx.index(files)
    doc=ctx.doc(state['snap'])
    print('bindings',len(doc['binding']),'labels',len(doc['ui_label']),flush=True)
    assert len(doc['ui_label'])==48
    def search(q):
        return ctx.go('state',q=q)['cards']
    def same(cards):
        return [(c['name'],t['text']) for c in cards for t in c.get('titles',[]) if t['same']]
    for q in ['機台(1)','機台(2)','版本1.0','版本10','查詢','查詢機台','產線(2)','安裝(A)','關閉','Exit','R']:
        hits=same(search(q))
        print(q,'marked same:',hits)
        if q not in ['查詢','關閉','Exit']:
            require(len(hits)==1 and hits[0][1]==q,q+' exact-match set is incorrect')
        else:
            require(len(hits)==(2 if q=='查詢' else 1),q+' lost shortcuts')
    missed=[]
    not_first=[]
    for i in range(30):
        q='分站('+(chr(65+i) if i<26 else str(i-25))+')'
        result=search(q)
        if not result or result[0]['name']!='TScreen%d.One'%(i+50):not_first.append(q)
        if not any(c['name']=='TScreen%d.One'%(i+50) for c in result):missed.append(q)
    print('30 distinct titles. Not in top 20:',missed)
    print('30 distinct titles. Not first:',len(not_first))
    require(not missed,'Distinct station name not found')
    require(not not_first,'Distinct station method not first')
    q='查詢批號'
    before=search(q)
    print('Unique caption before linking docs:',same(before))
    assert same(before)==[('TScreen6.One',q)]
    ids=[c['id'] for c in state['cards'] if c['name']!='TScreen6.One'][:20]
    assert len(ids)==20
    ctx.go('docs',csv='title,url,card_id\n'+''.join(f'{q}操作說明{i},https://example.org/d/{i},{k}\n' for i,k in enumerate(ids)))
    after=search(q)
    print('20 partial document titles:',len(after),'cards. Exact caption:',same(after))
    require(any(c['name']=='TScreen6.One' for c in after),'partial document titles hid unique caption')
finally:
    ctx.doCleanups()
print('Findings:',errors)
if '--strict' in sys.argv:assert not errors,errors

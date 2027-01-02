"""Controlled comparison. Simulates a decoded ui_label in memory only, not a fix."""
from test_form_sql import pas,form
from build_cards import compile_cards
from pathlib import Path
from tempfile import TemporaryDirectory
import json,parser_port,card_contract
def build(files):
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        (root/'src').mkdir()
        for name,text in files.items():(root/'src'/name).write_text(text,encoding='utf-8')
        cfg=dict(system='S',fab='F1',environment='T',revision='r1',parser='builtin',preprocess=False,defines=[],
                 languages=['pas','sql'],wrappers=[],patterns=[],reviewed=[],engine='cards-2.1',
                 parser_version=parser_port.BUILD['builtin'],allow_empty=True,db_service=None)
        (root/'cfg.json').write_text(json.dumps(cfg))
        keep={}
        compile_cards(root/'src',root/'cfg.json',root/'out',cards_only=True,keep=keep)
        return keep['doc']

from dfm import _strings
from team import rank,frozen
unit=pas('procedure TfrmLot.Button1Click(Sender: TObject);\nbegin\n  Close;\nend;',
         fields='Button1: TButton;',methods='procedure Button1Click(Sender: TObject);')
for p,q in [('#26597#35426#25209#34399','查詢批號'),("'查詢'#25209#34399",'查詢批號'),
            ('#$67E5#$8A62#$6279#$865F','查詢批號'),('#26597#35426 +\n      #25209#34399','查詢批號'),
            ("'Release ' +\n      'Hold'",'Release Hold'),('#82#101#108#101#97#115#101#32#72#111#108#100','Release Hold')]:
    designer=form(f'  object Button1: TButton\n    Caption = {p}\n    OnClick = Button1Click\n  end')
    d=build({'uLot.pas':unit,'uLot.dfm':designer})
    cards,edges,_=frozen(d,True)
    def names():
        return [next(c['name'] for c in cards if c['id']==i) for i in rank(cards,edges,[],q,d)]
    before=names()
    lines=p.splitlines()
    values,last=_strings(lines,0,lines[0])
    assert values==[q] and last==len(lines)-1
    b,=d['binding']
    d['ui_label']=[dict(target=b['target'],caption=values[0],evidence_id=b['evidence_id'])]
    card_contract.validate(d)
    after=names()
    print(repr(p),values,'as indexed:',before,'simulated label:',after)
    assert not before and after==['TfrmLot.Button1Click']

"""Keep a nested button, its sibling, and their parent separate. --fixed expects numeric captions."""
from test_form_sql import build,pas,form
import sys
fields='''Panel1: TPanel;
    Button1: TButton;
    Button2: TButton;
    Button3: TButton;'''
names=['One','Two']
unit=pas('\n'.join(f'procedure TfrmLot.{n}(Sender: TObject);\nbegin\n  Close;\nend;' for n in names),
         fields=fields,methods='\n    '.join(f'procedure {n}(Sender: TObject);' for n in names))
designer=form("""  object Panel1: TPanel
    Caption = 'Panel'
    object Button1: TButton
      OnClick = One
      Caption = #26597#35426 +
        #25209#34399
    end
    object Button2: TButton
      Caption = 'Owner''s Choice'
      OnClick = Two
    end
    object Button3: TButton
      Caption = 'Unbound'
    end
  end""")
doc=build({'uLot.pas':unit,'uLot.dfm':designer})
handlers={v['id']:v['name'] for v in doc['cards']}
actual=sorted((v['caption'],handlers[v['target']].upper()) for v in doc['ui_label'])
print('bindings:',len(doc['binding']),'labels:',actual)
assert len(doc['binding'])==2
expected=[("Owner's Choice",'TFRMLOT.TWO')]
if '--fixed' in sys.argv:expected.append(('查詢批號','TFRMLOT.ONE'))
assert actual==sorted(expected)

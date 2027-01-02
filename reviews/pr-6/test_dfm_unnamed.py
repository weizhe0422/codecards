"""Regression cases for Delphi DFM event ownership. From a CodeCards checkout:
PYTHONPATH="$PWD/Layer1" python3 -B /path/to/test_dfm_unnamed.py

Synthetic only. Uses CodeCards test helpers and local temporary files. A passing
result requires both the correct component and the correct target method.
"""
import unittest
from test_form_sql import pas, form, build

METHOD = """procedure {cls}.{name}(Sender: TObject);
begin
end;"""

def fixture(where, collision):
    cls = 'TDeviceButton' if collision else 'TButton'
    name = 'B1: ' if where == 'named' else ''
    first = f"""  object {name}TButton
    Caption = '查詢批號'
    OnClick = One
  end"""
    second = f"""  object B2: {cls}
    Caption = '設備確認'
    OnClick = Two
  end"""
    if where == 'nested':
        first = '  object P: TPanel\n' + '\n'.join('  ' + line for line in first.splitlines()) + '\n  end'
    order = [second, first] if where == 'last' else [first, second]
    unit = pas('\n'.join(METHOD.format(cls='TfrmLot', name=m) for m in ('One','Two')),
               uses='Classes, Forms, StdCtrls, ExtCtrls' + (', uDevice' if collision else ''),
               fields=f'B2: {cls};' + (' B1: TButton;' if name else '') + (' P: TPanel;' if where == 'nested' else ''),
               methods='procedure One(Sender: TObject);\n    procedure Two(Sender: TObject);')
    files = {'uLot.pas':unit, 'uLot.dfm':form('\n'.join(order))}
    if collision:
        files['uDevice.pas'] = """unit uDevice;
interface
uses Classes, StdCtrls;
type
  TDeviceButton = class(TButton)
    procedure Two(Sender: TObject);
  end;
implementation
""" + METHOD.format(cls=cls,name='Two') + '\nend.\n'
    return files

class Ownership(unittest.TestCase):
    def check(self,where,collision=False):
        doc = build(fixture(where,collision))
        names = {c['id']:c['name'] for c in doc['cards']}
        bindings = [(b['event'],names[b['target']]) for b in doc['binding']]
        captions = {x['caption']:names[x['target']] for x in doc['ui_label']}
        print(where, 'collision' if collision else '', bindings, captions, [g['reason'] for g in doc['gap']])
        self.assertEqual(captions.get('設備確認'),'TfrmLot.Two')
        self.assertIn(('TfrmLot.B2.OnClick','TfrmLot.Two'),bindings)
        self.assertEqual(captions.get('查詢批號'),'TfrmLot.One')
        self.assertEqual(len(bindings),2)
        self.assertFalse(any(event in ('TfrmLot.OnClick','TfrmLot.P.OnClick') for event,_ in bindings),
                         'The unnamed button must not borrow a form or panel event identity.')

    def test_named_control(self): self.check('named')
    def test_unnamed_first(self): self.check('first')
    def test_unnamed_nested(self): self.check('nested')
    def test_unnamed_last(self): self.check('last')
    def test_same_method_name_on_component(self): self.check('first',True)

if __name__=='__main__':
    unittest.main(verbosity=2)

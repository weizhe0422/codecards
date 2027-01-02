import test_form_sql as f, team
from test_legacy_sql import build,data
for br in ('#13','#10','#13#10','#$0D','#13 +\n      #10'):
    for kind,component,call in [('SQL.Strings','TQuery','Q.Open;'),('CommandText','TADOCommand','Q.Execute;')]:
        text=f"'select * from LOT_T'{br}'WHERE ID=1'"
        if kind=='SQL.Strings': text='('+text+')'
        dfm=f.form(f'  object Q: {component}\n    {kind} = {text}\n  end')
        r=build({'uLot.pas':f.pas(f.a(call)),'uLot.dfm':dfm})
        print(repr(br),kind,sorted(data(r)))

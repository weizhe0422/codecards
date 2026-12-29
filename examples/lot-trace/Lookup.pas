unit Lookup;
interface
uses Forms, StdCtrls, Classes, DBTables;
type
  TLookupForm = class(TForm)
    btnFind: TButton;
    Q: TQuery;
    procedure btnFindClick(Sender: TObject);
  end;
implementation
{$R *.dfm}
procedure TLookupForm.btnFindClick(Sender: TObject);
begin
  Q.SQL.Clear;
  Q.SQL.Add('SELECT e.LOT_ID FROM PROD.ZX_LOT_EVT e');
  Q.SQL.Add('JOIN PROD.LOT l ON l.ID = e.LOT_ID');
  Q.Open;
end;
end.

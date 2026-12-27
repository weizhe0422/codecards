unit Reserve;

interface
uses Forms, StdCtrls, Classes, DbBridge;

type
  TReserveForm = class(TForm)
    btnReserve: TButton;
    procedure btnReserveClick(Sender: TObject);
  private
    procedure Submit(Qty: Integer);
  end;

implementation
{$R *.dfm}

procedure TReserveForm.btnReserveClick(Sender: TObject);
begin
  Submit(5);
end;

procedure TReserveForm.Submit(Qty: Integer);
begin
  Db.Call('PKG_BOOK.RESERVE', Qty);
end;

end.

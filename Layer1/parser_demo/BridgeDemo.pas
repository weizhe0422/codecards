unit BridgeDemo;
interface
type
  TInventory = class
    procedure Load;
    procedure Save;
    procedure Unknown;
  end;
implementation
procedure TInventory.Load;
var S: string;
begin
  S := 'select available_qty ' +
       'from book_inventory where book_id = :id';
  Bridge.Query('TEST', S);
end;
procedure TInventory.Save;
begin
  Bridge.ExecSQL('update book_inventory set available_qty = :qty where book_id = :id');
end;
procedure TInventory.Unknown;
begin
  OtherDB.Fetch('select qty from reservation');
  Bridge.Query('TEST', 'select * from ' + TableName);
end;
end.

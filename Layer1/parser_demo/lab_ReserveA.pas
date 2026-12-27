unit ReserveA;
interface
implementation
procedure TReserve.Load;
var SQL: string;
begin
  SQL := 'SELECT BOOK_ID FROM BOOK_INVENTORY WHERE SITE = :site';
  DBBridge.SendSQL('SITE_A', SQL);
  Logger.WriteLog('select BOOK_ID from BOOK_INVENTORY');
end;
procedure TReserve.Save;
begin
  DBBridge.SendSQL('SITE_A', 'update RESERVATION set QTY = :qty');
  Metrics.Record('select * from CHANGE_LOG');
end;
procedure TReserve.Dynamic;
begin
  DBBridge.SendSQL('SITE_A', 'select * from ' + TableName);
end;
end.

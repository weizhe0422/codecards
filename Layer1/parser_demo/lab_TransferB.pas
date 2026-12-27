unit TransferB;
interface
implementation
procedure TTransfer.Fetch;
begin
  Buffer.Clear;
  Buffer.Add('select LOAN_ID');
  Buffer.Add('from LOAN_ROUTE where STATE = :state');
  DBBridge.SendSQL('SITE_B', Buffer.Text);
  Logger.WriteLog('delete from PHANTOM');
end;
procedure TTransfer.Update;
begin
  DBBridge.SendSQL('SITE_B', 'insert into MOVE_LOG (ID)' + ' values (:id)');
end;
procedure TTransfer.Audit;
begin
  DBBridge.SendSQL('select * from OTHER_TABLE', 'PREVIEW', False);
end;
end.

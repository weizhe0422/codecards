unit MonitorC;
interface
implementation
procedure TMonitor.Load;
begin
  DBBridge.SendSQL('SELECT ID FROM MONITOR_JOB','SITE_C');
  Logger.WriteLog('SELECT PS_ID FROM PS_JOB');
end;
procedure TMonitor.Test;
begin
  OtherAPI.Fetch('select * from BOOKS');
end;
end.

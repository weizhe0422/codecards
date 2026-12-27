unit SqlTransport;
interface
procedure SubmitSQL(const Statement: string);
implementation
uses DbBridge;
procedure ForwardToDB(const Command: string);
begin
  CommonService.Execute(Command);
end;

procedure SubmitSQL(const Statement: string);
begin
  ForwardToDB(Statement);
end;
end.

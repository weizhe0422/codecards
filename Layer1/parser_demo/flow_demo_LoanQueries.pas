unit LoanQueries;
interface
function BuildQuery(const ID: string): string;
function BuildUpdate: string;
function BuildDynamic(Target: string): string;
implementation
uses SysUtils;
function SelectBase: string;
begin
  Result := 'select LOAN_ID, STATUS from LOAN_INFO ';
end;

function BuildQuery(const ID: string): string;
begin
  Result := SelectBase + 'where LOAN_ID = ' + QuotedStr(ID);
end;

function BuildUpdate: string;
begin
  Result := 'update LOAN_INFO set STATUS = :state where LOAN_ID = :id';
end;

function BuildDynamic(Target: string): string;
begin
  Result := 'select * from ' + Target;
end;
end.

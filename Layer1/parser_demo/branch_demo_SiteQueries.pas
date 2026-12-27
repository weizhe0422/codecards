unit SiteQueries;
interface
function BuildQuery(Site: Char; CustomTable: string): string;
implementation

function BuildSiteAQuery: string;
begin
  Result := 'select LOAN_ID, STATUS from LOAN_A where LOAN_ID = :id';
end;

function BuildSiteBQuery: string;
begin
  Result := 'select LOAN_ID, STATUS from LOAN_B where LOAN_ID = :id';
end;

function BuildQuery(Site: Char; CustomTable: string): string;
begin
  if Site = 'A' then
    Result := BuildSiteAQuery
  else if Site = 'B' then
  begin
    Result := BuildSiteBQuery;
  end
  else
    Result := 'select * from ' + CustomTable;
end;
end.

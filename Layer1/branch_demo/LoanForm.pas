unit LoanForm;
interface
uses SiteQueries, SqlTransport;
type
  TLoanForm = class
    procedure LoadLoan(Site: Char; CustomTable: string);
    procedure SaveLoan(Site: Char);
    procedure Preview(Site: Char);
  end;
implementation

procedure TLoanForm.LoadLoan(Site: Char; CustomTable: string);
var SQL: string;
begin
  SQL := BuildQuery(Site, CustomTable);
  SubmitSQL(SQL);
end;

procedure TLoanForm.SaveLoan(Site: Char);
var SQL: string;
begin
  case Site of
    'A': SQL := 'update LOAN_A set STATUS = :status where LOAN_ID = :id';
    'B': SQL := 'update LOAN_B set STATUS = :status where LOAN_ID = :id';
  else
    Exit;
  end;
  SubmitSQL(SQL);
end;

procedure TLoanForm.Preview(Site: Char);
begin
  if Site = 'A' then
    Logger.WriteLog('update LOAN_A set STATUS = :status');
end;
end.

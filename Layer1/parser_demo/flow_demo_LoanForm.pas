unit LoanForm;
interface
uses LoanQueries, SqlTransport;
type
  TLoanForm = class
    procedure LoadLoan(LoanID: string);
    procedure SaveLoan;
    procedure Preview;
    procedure Unknown(TableName: string);
  end;
implementation

procedure TLoanForm.LoadLoan(LoanID: string);
var SQL: string;
begin
  SQL := BuildQuery(LoanID);
  SubmitSQL(SQL);
end;

procedure TLoanForm.SaveLoan;
begin
  SubmitSQL(LoanQueries.BuildUpdate());
end;

procedure TLoanForm.Preview;
begin
  Logger.WriteLog(BuildUpdate());
end;

procedure TLoanForm.Unknown(TableName: string);
begin
  SubmitSQL(BuildDynamic(TableName));
end;
end.

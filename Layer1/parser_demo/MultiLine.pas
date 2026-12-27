unit MultiLine;
interface 
implementation
function Load(
  const Loan: String;
  var Count: Integer
): Boolean;
begin
  Result := Count > 0;
end;
end.

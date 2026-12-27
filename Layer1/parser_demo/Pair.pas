unit Pair;
interface 
implementation
function Count(const A, B: Integer; var V: string): Boolean;
  function Inner(X: Integer): Boolean;
  begin Result:=X>0; end;
begin Result := Inner(A); end;
procedure After;
begin end;
end.

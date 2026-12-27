unit Fake;
interface
implementation
(* procedure Ghost; begin end; *)
procedure RealOne;
begin
  WriteLn('procedure X; begin end;');
end;

initialization
  RealOne;
finalization
  WriteLn('Close');
end.

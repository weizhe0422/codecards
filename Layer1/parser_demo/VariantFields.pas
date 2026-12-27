unit VariantFields;
interface 
implementation
procedure Run;
type TState = record
  case Boolean of
    True: (A: Integer);
    False: (B: Char);
end;
var S: TState;
begin S.A:=1; end;
end.

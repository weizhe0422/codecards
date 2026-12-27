unit Flow;
interface 
implementation
procedure Run(A: Integer);
begin
  try
    case A of
      1: begin Inc(A); end;
      else Dec(A);
    end;
  finally
    A := 0;
  end;
end;
end.

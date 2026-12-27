unit ASMProc;
interface 
implementation
function Value: Integer;
asm
  MOV EAX, 1
end;
end.

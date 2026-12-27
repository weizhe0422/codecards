unit TargetVER150;
interface
implementation
{$IFDEF VER150}
procedure ForTarget;
begin end;
{$ELSE}
procedure ForOther;
begin end;
{$ENDIF}
end.

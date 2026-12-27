unit TargetWIN32;
interface
implementation
{$IFDEF WIN32}
procedure ForTarget;
begin end;
{$ELSE}
procedure ForOther;
begin end;
{$ENDIF}
end.

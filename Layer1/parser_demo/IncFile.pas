unit IncFile;
interface 
implementation
{$I SelectSite.inc}
{$IFDEF SITE_A}
procedure ActiveA;
begin end;
{$ELSE}
procedure ActiveB;
begin end;
{$ENDIF}
end.

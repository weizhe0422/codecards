unit SiteA;
interface 
implementation
{$DEFINE SITE_A}
{$IFDEF SITE_A}
procedure ActiveA;
begin end;
{$ELSE}
procedure ActiveB;
begin end;
{$ENDIF}
end.

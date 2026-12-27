unit Life;
interface type TBox=class constructor Create; destructor Destroy; override; class function Size:Integer; end;
implementation
constructor TBox.Create;
begin inherited Create; end;
destructor TBox.Destroy;
begin inherited Destroy; end;
class function TBox.Size: Integer;
begin Result := 1; end;
end.

unit Evt;
interface 
implementation
procedure Handle(Sender: TObject);
begin end;
procedure Link;
var CB: procedure(Sender: TObject);
begin CB := Handle; end;
end.

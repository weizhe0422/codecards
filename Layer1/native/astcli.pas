program astcli;
{$mode delphi}
uses {$ifdef unix}cwstring,{$endif} SysUtils,Classes,DelphiAST,DelphiAST.Classes,DelphiAST.Writer;
var parser:TPasSyntaxTreeBuilder; src:TStringStream; root:TSyntaxNode;
begin
  parser:=TPasSyntaxTreeBuilder.Create;
  src:=TStringStream.Create('');
  try
    parser.ClearDefines;
    src.LoadFromFile('input.pas');
    try
      root:=parser.Run(src);
      try writeln(TSyntaxTreeWriter.ToXML(root,false)) finally root.Free end;
    except
      on e:ESyntaxTreeException do begin
        writeln(stderr,e.Message);
        writeln(TSyntaxTreeWriter.ToXML(e.SyntaxTree,false));
      end;
      on e:Exception do begin writeln(stderr,e.Message); Halt(2) end
    end;
  finally
    src.Free;
    parser.Free;
  end;
end.

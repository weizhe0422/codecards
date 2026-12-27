from pathlib import Path
p=Path('DelphiAST-master/Source/SimpleParser/SimpleParser.pas')
raw=p.read_bytes()
if b'GetAstDataString' not in raw:
 raw=raw.replace(b'GetDataString',b'GetAstDataString')
 # The CLI supplies UTF-8 with no BOM. Only edit the FPC branch.
 a=raw.index(b'{$ELSE}',raw.index(b'function TStringStreamHelper.GetAstDataString'))
 b=raw.index(b'{$ENDIF}',a)
 raw=raw[:a]+b'{$ELSE}\r\nbegin\r\n  Result := DataString;\r\n'+raw[b:]
 p.write_bytes(raw)

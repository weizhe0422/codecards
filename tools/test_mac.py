from pathlib import Path
import tempfile
from unittest.mock import patch
import installer as mod
for mode in ['clang','fpc','alt-sdk','fail','tree']:
    seen=[]
    def tool(args,cwd,env):
        seen.append((args[0],env['SDKROOT']))
        if args[0]=='fpc' and '-Cn' in args:
            (cwd/'linkfiles123.res').write_text('main.o\n')
        elif args[0]=='fpc':
            assert '-FD/Tools/bin' in args and '-XR'+env['SDKROOT'] in args
            if mode!='fpc':raise ValueError('unknown architecture arm64e.x1')
        elif '-filelist' in args:
            assert args[-3:]==['-liconv','-o','astcli']
            if mode=='fpc' or mode=='fail' or (mode=='alt-sdk' and env['SDKROOT']=='sdk27'):raise ValueError('SDK mismatch')
        return ''
    with tempfile.TemporaryDirectory() as tmp,patch.object(mod,'apple_tools',return_value=[('clang','/Tools/bin/ld',v,{'SDKROOT':v}) for v in ['sdk27','sdk26']]),patch.object(mod,'verify_binary'),patch.object(mod,'verify_ast'),patch.object(mod,'path',return_value='fpc'),patch.object(mod,'cmd',return_value='aarch64'),patch.object(mod,'run_tool',side_effect=tool):
        try:mod.build(Path(tmp),mode=='tree')
        except ValueError as e:assert mode=='fail' and '--tree-only' in str(e)
        else:assert mode!='fail'
        assert (mode in ['fail','alt-sdk'])==any(x[1]=='sdk26' for x in seen)
        if mode=='tree':assert seen==[('clang','sdk27')]
        print(mode,'PASS')

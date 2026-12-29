import argparse,contextlib,fcntl,hashlib,json,os,platform,shlex,shutil,subprocess,sys,tempfile,zipfile
from pathlib import Path,PurePosixPath
VERSION='4.2.0'
MARK='# managed by CodeCards Studio'
BASE=Path.home()/'.local/share/codecards/releases'
BIN=Path.home()/'.local/bin/codecards'

def require(test,msg):
    if not test: raise ValueError(msg)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def launcher(folder):
    if (folder/'.runtime/bin/python3').is_file():
        return ('#!/bin/sh\n'+MARK+'\nset -eu\numask 077\nrt='+shlex.quote(str(folder/'.runtime'))+
                '\n. "$rt/env.sh"\nexec "$rt/bin/python3" -EsB -X utf8 '+
                shlex.quote(str(folder/'studio_cli.py'))+' "$@"\n').encode()
    return ('#!/bin/sh\n'+MARK+'\numask 077\nexec python3 -EsB -X utf8 '+
            shlex.quote(str(folder/'studio_cli.py'))+' "$@"\n').encode()

def cmd(args,cwd):
    p=subprocess.run([str(a) for a in args],cwd=cwd,text=True,errors='replace',
                     stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    if p.returncode:
        print(p.stdout[-3000:],file=sys.stderr)
        raise ValueError('執行失敗 '+str(args[0]))
    return p.stdout.strip()

def path(name):
    for folder in [None,'/opt/homebrew/bin','/usr/local/bin']:
        found=shutil.which(name,path=folder)
        if found:return found
    raise ValueError('找不到 '+name+'。若缺少 fpc，請先執行 brew install fpc。')

def sources(stage,work,tree_only):
    native=stage/'native'
    names=['tree-sitter-0.25.2.zip','tree-sitter-pascal.zip']
    files=['tscli.c']
    if not tree_only:
        names+=['DelphiAST-fpc.zip']
        files+=['astcli.pas','StringBuilderUnit.pas']
    for f in files:shutil.copyfile(native/f,work/f)
    for name in names:
        with zipfile.ZipFile(native/'source'/name) as z:
            for item in z.infolist():
                p=Path(item.filename)
                require(not p.is_absolute() and '..' not in p.parts,'不合法的壓縮檔路徑')
                if not item.is_dir() and (p.parts[1:2] in [('lib',),('src',),('Source',)]):
                    z.extract(item,work)

def tree_command(cc):
    lib='tree-sitter-0.25.2/lib'
    grammar='tree-sitter-pascal-master/src'
    return cc+['-O2','-I'+lib+'/include','-I'+lib+'/src','-I'+grammar,
              'tscli.c',lib+'/src/lib.c',grammar+'/parser.c','-o','tscli']

def run_tool(args,work,env):
    p=subprocess.run([str(x) for x in args],cwd=work,env=env,stdout=subprocess.PIPE,
                     stderr=subprocess.STDOUT,text=True,errors='replace')
    if p.returncode:raise ValueError(p.stdout.strip()[-2100:] or str(args[0])+' 未成功')
    return p.stdout.strip()

def apple_tools(work):
    initial=os.environ.copy()
    for v in ['SDKROOT','LIBRARY_PATH','COMPILER_PATH','CPATH','C_INCLUDE_PATH',
              'TOOLCHAINS','MACOSX_DEPLOYMENT_TARGET']:
        initial.pop(v,None)
    selected=initial.get('DEVELOPER_DIR') or cmd(['/usr/bin/xcode-select','-p'],work)
    roots=[selected,'/Applications/Xcode.app/Contents/Developer','/Library/Developer/CommandLineTools']
    seen=set()
    for root in dict.fromkeys(roots):
        if not Path(root).is_dir():continue
        env=dict(initial,DEVELOPER_DIR=root)
        def xr(*args):
            return run_tool(['/usr/bin/xcrun','--sdk','macosx',*args],work,env).splitlines()[-1]
        try:
            cc=xr('--find','clang')
            ld=xr('--find','ld')
            default=Path(xr('--show-sdk-path'))
        except (ValueError,OSError,IndexError):continue
        for sdk in [default]+sorted(default.parent.glob('MacOSX*.sdk'),reverse=True):
            if not (sdk/'usr/lib/libSystem.tbd').is_file():continue
            key=(cc,ld,str(sdk.resolve()))
            if key in seen:continue
            seen.add(key)
            yield cc,ld,str(sdk),dict(env,SDKROOT=str(sdk),PATH=str(Path(ld).parent)+os.pathsep+env.get('PATH',''))

def verify_binary(work,name):
    arch=cmd(['/usr/bin/lipo','-archs',name],work)
    require('arm64' in arch.split(),'輸出並非 Apple Silicon '+name)
    if subprocess.run(['/usr/bin/codesign','--verify',name],cwd=work,capture_output=True).returncode:
        cmd(['/usr/bin/codesign','--sign','-','--force',name],work)
    cmd(['/usr/bin/codesign','--verify',name],work)

def verify_ast(work):
    verify_binary(work,'astcli')
    (work/'input.pas').write_text('unit Tiny;\ninterface\nimplementation\nprocedure Check;\nbegin end;\nend.\n')
    xml=cmd([work/'astcli'],work)
    require('Check' in xml,'DelphiAST 無法讀取測試程式。')

def clang_link(work,cc,env):
    # Darwin FPC -Cn emits one filelist containing the user objects and RTL.
    # Clang supplies the platform version and system linker, just as for tscli.
    files=list(work.glob('linkfiles*.res'))+list((work/'build').glob('linkfiles*.res'))
    require(len(files)==1 and files[0].stat().st_size,'找不到唯一的 Free Pascal 物件清單。')
    run_tool(cc+['-Xlinker','-filelist','-Xlinker',str(files[0]),'-liconv','-o','astcli'],work,env)
    verify_ast(work)

def build(work,tree_only):
    tools=list(apple_tools(work))
    require(tools,'沒有找到可用的 macOS 工具鏈。請確認 xcrun --sdk macosx --show-sdk-path。')
    print('  1/3  編譯 Tree-sitter Pascal …',flush=True)
    for compiler,ld,sdk,env in tools:
        try:
            run_tool(tree_command([compiler,'-arch','arm64','-isysroot',sdk]),work,env)
            verify_binary(work,'tscli')
            print('  ✓ Tree-sitter Pascal  '+sdk)
            break
        except (OSError,ValueError) as e:print(str(e)[-750:])
    else:raise ValueError('Tree-sitter 編譯未通過。')
    if tree_only:return
    print('  2/3  編譯 DelphiAST，交由 Apple Clang 連結 …',flush=True)
    fpc=path('fpc')
    target=cmd([fpc,'-iTP'],work)
    require(target.lower() in ('aarch64','arm64'),'需要原生 ARM64 Free Pascal，目前為 '+target)
    src='DelphiAST-master/Source'
    (work/'build').mkdir()
    for compiler,ld,sdk,env in tools:
        print('  SDK   '+sdk+'\n  Clang '+compiler+'\n  ld    '+ld,flush=True)
        cc=[compiler,'-arch','arm64','-isysroot',sdk]
        args=[fpc,'-Mdelphi','-B','-O2','-XR'+sdk,'-FD'+str(Path(ld).parent),
              '-Fu'+src,'-Fu'+src+'/SimpleParser','-Fi'+src+'/SimpleParser',
              '-Fu'+src+'/FreePascalSupport','-FUbuild','-FE.']
        for method in ('clang','fpc'):
            try:
                (work/'astcli').unlink(missing_ok=True)
                for folder in [work,work/'build']:
                    for p in folder.glob('linkfiles*.res'):p.unlink()
                if method=='clang':
                    run_tool(args+['-Cn','astcli.pas'],work,env)
                    clang_link(work,cc,env)
                else:
                    run_tool(args+['astcli.pas'],work,env)
                    verify_ast(work)
                print('  ✓ DelphiAST  '+method,flush=True)
                return
            except (ValueError,OSError) as e:
                print('  '+method+' 未通過  '+str(e)[-1150:],flush=True)
    raise ValueError('本機可用的 SDK 均未通過 DelphiAST 連結或試跑。可加 --tree-only 先啟用 Tree-sitter。')


def current():
    if not BIN.exists() and not BIN.is_symlink():return None
    require(BIN.is_file() and not BIN.is_symlink(),'codecards 不是受管理的指令，未修改。')
    raw=BIN.read_bytes()
    folder=Path(shlex.split(raw.decode().splitlines()[-1])[-2]).parent
    require(folder.parent==BASE and folder.name not in ('.','..') and folder.is_dir()
            and not folder.is_symlink() and launcher(folder)==raw,'既有安裝無法辨識，未修改。')
    return folder

def switch(old,new):
    require(current()==old and (new/'studio_cli.py').is_file() and not new.is_symlink(),'版本已變更，請檢查後再試。')
    with tempfile.NamedTemporaryFile(dir=BIN.parent,delete=False) as f:
        f.write(launcher(new))
    try:
        os.chmod(f.name,0o700)
        os.replace(f.name,BIN)
    finally:Path(f.name).unlink(missing_ok=True)

def reuse(old,target):
    if not old:return False
    prev=old/'native/darwin-arm64'
    if not (prev/'SHA256SUMS').is_file():return False
    hashes={line.split()[1]:line.split()[0] for line in (prev/'SHA256SUMS').read_text().splitlines()}
    if not all((prev/k).is_file() and not (prev/k).is_symlink() and hashes.get(k)==digest(prev/k)
               for k in ('tscli','astcli')):return False
    for k in ('tscli','astcli'):
        shutil.copy2(prev/k,target/k)
        verify_binary(target,k)
    print('沿用既有的 Apple Silicon 解析器。')
    return True

def mac(stage,work,old,args):
    target=stage/'native'/('darwin-'+platform.machine().lower())
    target.mkdir()
    names=[]
    if platform.machine().lower()=='arm64':
        if not args.rebuild and reuse(old,target):
            names=['tscli','astcli']
        else:
            sources(stage,work,False)
            try:build(work,False)
            except (ValueError,OSError) as exc:
                print('外部解析器未全部完成。',exc)
                if args.require_all:raise
                if (work/'tscli').is_file():
                    verify_binary(work,'tscli')
                    names=['tscli']
            else:names=['tscli','astcli']
            for k in names:shutil.copy2(work/k,target/k)
    (target/'SHA256SUMS').write_text(''.join(digest(target/k)+'  '+k+'\n' for k in names))
    return names

def probe(stage):
    program="""import sys,json
sys.path.insert(0,sys.argv[1])
import app,parser_port
print(json.dumps(parser_port.check_native()))"""
    return json.loads(cmd([sys.executable,'-IB','-X','utf8','-c',program,stage],stage))

def install():
    parser=argparse.ArgumentParser(description='CodeCards Studio 4.2.0')
    parser.add_argument('--no-setup',action='store_true')
    parser.add_argument('--rebuild',action='store_true',help='重新編譯 Mac 解析器')
    parser.add_argument('--require-all',action='store_true',help='三套解析器均就緒才安裝')
    parser.add_argument('--undo',action='store_true',help='切回上次版本')
    args=parser.parse_args()
    runtime = None
    if platform.system() == 'Linux':
        runtime = Path(sys.executable).resolve().parents[1]
        require((runtime/'env.sh').is_file() and (runtime/'python-origin.txt').is_file(),
                '請使用 sh offline/install.sh，或解壓 Ubuntu ZIP 後執行 sh install.sh。')
    require(sys.version_info>=(3,9) and shutil.which('git'),'需要 Python 3.9 以上與 Git。')
    import sqlite3,ssl,zlib
    os.umask(0o077)
    BASE.mkdir(parents=True,exist_ok=True)
    BIN.parent.mkdir(parents=True,exist_ok=True)
    root=Path(os.getenv('CODECARDS_HOME','~/.codecards-layer1')).expanduser().resolve()
    root.mkdir(parents=True,exist_ok=True)
    with contextlib.ExitStack() as ctx:
        for p in [BASE/'.install.lock',root/'.instance']:
            handle=ctx.enter_context(p.open('a+b'))
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise ValueError('請先停止 Studio 或等另一個安裝完成。')
        old=current()
        saved=BASE/'.previous-4.2.0'
        if args.undo:
            require(old and saved.is_file(),'沒有復原紀錄。')
            a,b=saved.read_text().splitlines()
            require(old.name==a and old.name.startswith('4.2.0-') and Path(b).name==b and b not in ('','.','..'),'復原版本不符。')
            switch(old,BASE/b)
            print('已切回',b)
            return
        entry=Path(sys.argv[0]).resolve()
        z=ctx.enter_context(zipfile.ZipFile(entry)) if entry.is_file() and zipfile.is_zipfile(entry) else None
        source=entry if entry.is_dir() else entry.parent
        def read(name):
            if z:return z.read(name)
            p=source/name
            require(p.resolve()==p and p.is_file(),'安裝來源不完整 '+name)
            return p.read_bytes()
        manifest=json.loads(read('manifest.json'))
        ismac=platform.system()=='Darwin'
        require((ismac and manifest['os']=='Mac') or
            (platform.system()=='Linux' and platform.machine().lower() in ('amd64','x86_64') and manifest['os']=='Ubuntu'),
            '請選擇適用於 macOS 或 Ubuntu x86-64 的 ZIP。')
        print('CodeCards Studio',VERSION,manifest['os'],flush=True)
        temp=Path(ctx.enter_context(tempfile.TemporaryDirectory(dir=BASE)))
        stage=temp/'staging'
        stage.mkdir()
        rid={'arm64':'osx-arm64','x86_64':'osx-x64'}.get(platform.machine().lower())
        if ismac:require(rid,'不支援此 Mac 架構。')
        for name,sha in manifest['files'].items():
            rel=PurePosixPath(name)
            require(not rel.is_absolute() and '..' not in rel.parts and rel.as_posix()==name and '\\' not in name,'安裝路徑異常。')
            if rel.parts[0]=='.bundled':
                if not ismac or rel.parts[1]!=rid:continue
                rel=PurePosixPath('.runtime/roslyn',*rel.parts[2:])
            data=read('Layer1/'+name)
            require(hashlib.sha256(data).hexdigest()==sha,'檔案核對失敗 '+name)
            p=stage/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(data)
            p.chmod(0o700 if rel.name=='CodeCards.Roslyn' or name in ('native/astcli','native/tscli','Start-Ubuntu.sh','Start.command') else 0o600)
        names=mac(stage,temp,old,args) if ismac else []
        if runtime:
            # Materialize the packaged in-tree aliases so reinstall checks reject any new symlink.
            for link in runtime.rglob('*'):
                if link.is_symlink():
                    require(link.resolve(strict=True).is_relative_to(runtime),'執行環境連結超出目錄。')
            shutil.copytree(runtime,stage/'.runtime')
        tool=stage/'.runtime/roslyn/CodeCards.Roslyn'
        result=subprocess.run([str(tool)],input=b'class A {void Ping(){Db.Call("PKG.PING");}}',
            capture_output=True,timeout=45,check=True)
        require(json.loads(result.stdout)['rows'][0]['sites'][0]['value']=='PKG.PING','Roslyn 測試未通過')
        print('C# · Roslyn PASS',flush=True)
        status=probe(stage)
        print('Parser',status)
        require(all(status[k] for k,f in [('ast','astcli'),('tree','tscli')] if f in names),'Mac 解析器驗證失敗。')
        if old:
            before=probe(old)
            require(all(status[k] for k,enabled in before.items() if enabled),'有解析器無法沿用，保留既有版本。')
        if not all(status.values()):
            require(not args.require_all,'部分解析器未就緒。')
            print('部分外部解析器未就緒，可使用內建 CodeCards。')
        content={p.relative_to(stage).as_posix():digest(p) for p in stage.rglob('*') if p.is_file()}
        dest=BASE/(VERSION+'-'+hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()[:16])
        require(not dest.is_symlink(),'版本目錄異常。')
        if dest.exists():
            require(not any(p.is_symlink() for p in dest.rglob('*')) and
                    {p.relative_to(dest).as_posix():digest(p) for p in dest.rglob('*') if p.is_file()}==content,'已安裝的檔案有異動，未覆寫。')
        else:stage.rename(dest)
        if old and old!=dest:
            (temp/'previous').write_text(dest.name+'\n'+old.name+'\n')
            os.replace(temp/'previous',saved)
        switch(old,dest)
    print('安裝完成。啟動 ~/.local/bin/codecards start')
    if not args.no_setup and sys.stdin.isatty() and not (root/'workspace.json').exists():
        os.execv(str(BIN),[str(BIN),'setup'])
if __name__=='__main__':
    try:install()
    except (ImportError,OSError,ValueError,IndexError,KeyError,zipfile.BadZipFile,subprocess.SubprocessError) as exc:
        raise SystemExit('安裝停止。'+str(exc))

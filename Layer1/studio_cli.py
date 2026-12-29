"""Local installation entry point. No system service is registered."""
import sys, os, argparse, json, threading, webbrowser, shutil, signal, socket
from pathlib import Path
import app, studio_config as cfg, parser_port
from jobs import InputError

def rich():
    return sys.stdin.isatty() and sys.stdout.isatty() and os.getenv('TERM')!='dumb' and os.name=='posix' and not os.getenv('CODECARDS_PLAIN')

def ink(t,color='0;166;149'):
    return '\033[1;38;2;'+color+'m'+t+'\033[0m' if rich() and 'NO_COLOR' not in os.environ else t

def title(n=0):
    if rich():print('\033[2J\033[H',end='')
    print('\n  '+ink('  ╭────╮')+'    CodeCards  /  STUDIO 5.0.0\n  '+ink('  ╰─</>╯','82;203;182')+'     程式碼卡片工作台\n')
    if n:print('   '.join(ink('▸ '+s) if i==n else ('✓ ' if i<n else '  ')+s for i,s in enumerate(['01 工作區','02 解析器','03 服務','04 確認'],1))+'\n')

def ask(label,value):
    s=input('  '+label+'  ['+str(value)+']  ').strip()
    if s in ('\x1b',':q'):raise KeyboardInterrupt
    return s or value

def key():
    import tty,termios,select
    fd=sys.stdin.fileno()
    old=termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        k=os.read(fd,1)
        if k==b'\x1b' and select.select([fd],[],[],.08)[0]:
            k+=os.read(fd,2)
        if k in (b'\x03',b'\x1b'):raise KeyboardInterrupt
        return k
    finally:termios.tcsetattr(fd,termios.TCSADRAIN,old)

def choose(step,label,choices,initial,multi=False):
    keys=list(choices)
    selected=[x for x in initial if x in keys] or keys[:1]
    pos=keys.index(selected[0])
    while True:
        title(step)
        print('  '+label+'\n')
        for i,k in enumerate(keys):
            row='  ['+str(i+1)+']  '+('✓ ' if multi and k in selected else '  ')+choices[k]
            print(ink('▸'+row) if i==pos else ' '+row)
        if multi:print('\n  主卡優先    '+' → '.join(choices[k] for k in selected))
        if not rich():
            ans=ask('序號'+('，多選用逗號分隔' if multi else ''),','.join(str(keys.index(x)+1) for x in selected))
            if all(x.strip() in [str(i+1) for i in range(len(keys))] for x in ans.split(',')):
                result=list(dict.fromkeys(keys[int(i)-1] for i in ans.split(',')))
                if multi:return result
                if len(result)==1:return result[0]
            continue
        print('\n  ↑ ↓ 移動   '+('Space 勾選   ' if multi else '')+'Enter 確認   Esc 離開',flush=True)
        k=key()
        if k==b'\x1b[A':pos=(pos-1)%len(keys)
        elif k==b'\x1b[B':pos=(pos+1)%len(keys)
        elif k in (b'\r',b'\n'):
            if not multi:return keys[pos]
            if selected:return selected
        elif k==b' ' or (k.isdigit() and 1<=int(k)<=len(keys)):
            if k!=b' ':pos=int(k)-1
            x=keys[pos]
            if multi:
                if x in selected:selected.remove(x)
                else:selected.append(x)

def setup(root,defaults=False):
    with app.single_instance(root):
        if defaults:
            if (root/'workspace.json').exists():raise InputError('已有設定，請使用 setup 編輯')
            cfg.write(root,cfg.DEFAULT)
        else:
            c=cfg.read(root)
            status=parser_port.check_native()
            while True:
                title(1)
                print('  '+str(root)+'    ·    輸入 :q 取消\n')
                c['name']=ask('工作區名稱',c['name'])
                c['branch']=ask('預設分支',c['branch'])
                c['mode']=choose(1,'首次建卡來源',{'demo':'內建圖書範例','git':'Git 儲存庫'},[c['mode']])
                c['parsers']=choose(2,'選擇解析器，第一個產生主卡片',{k:v for k,v in parser_port.LABEL.items() if status[k]},c['parsers'],True)
                c['auto']=choose(3,'建卡完成後的暫存目錄',{True:'自動清除 clone，保留結果',False:'保留至手動清除'},[c['auto']])
                title(3)
                print('  僅限 127.0.0.1  ·  地端模型可稍後在 Studio 設定')
                try:
                    c['port']=int(ask('連接埠，0 自動分配',c['port']))
                    c=cfg.validate(c)
                    with socket.socket() as sock:sock.bind(('127.0.0.1',c['port']))
                except (ValueError,OSError) as e:
                    input('  請確認欄位或連接埠。'+str(e)+'  Enter 重填')
                    continue
                summary='\n  '.join([c['name']+'  /  '+c['branch']+'  /  '+c['mode'],' → '.join(parser_port.LABEL[k] for k in c['parsers']),'127.0.0.1  ·  '+str(c['port'])+'  ·  '+('清除暫存' if c['auto'] else '保留暫存')])
                choice=choose(4,summary,{'save':'儲存設定','back':'重新填寫','cancel':'取消'},['save'])
                if choice=='back':continue
                if choice=='cancel':raise KeyboardInterrupt
                cfg.write(root,c)
                break
    print('  ✓ 已建立工作區    ~/.local/bin/codecards start')

def running(root):
    try:
        s=json.loads((root/'.studio.json').read_text())
        os.kill(s['pid'],0)
        return s
    except (OSError,ValueError,KeyError):return {}

def serve(root,port=None,no_browser=False):
    with app.single_instance(root):
        c=cfg.read(root)
        if port is None:port=c['port']
        if not 0<=port<=65535:raise InputError('連接埠格式錯誤')
        try:s=app.start_server(root/'runs',port,private=True)
        except OSError as exc:raise InputError('無法啟動，請檢查連接埠或改用 start --port 0。'+str(exc))
        state=root/'.studio.json'
        with s:
            try:
                state.unlink(missing_ok=True)
                with state.open('x',encoding='utf8') as f:
                    json.dump(dict(pid=os.getpid(),url=s.url,token=s.login),f)
                title()
                print('  '+c['name']+'    ·    工作紀錄 '+str(len(s.manager.list())))
                print('  Studio    '+s.url+'\n  登入碼    '+s.login+'\n  Ctrl+C 停止服務',flush=True)
                if not no_browser:threading.Timer(.3,lambda:webbrowser.open(s.url)).start()
                if threading.current_thread()==threading.main_thread():signal.signal(signal.SIGTERM,signal.default_int_handler)
                try:s.serve_forever()
                except KeyboardInterrupt:pass
            finally:state.unlink(missing_ok=True)

def main():
    os.umask(0o077)
    cli=argparse.ArgumentParser(prog='codecards')
    cli.add_argument('--version',action='version',version='CodeCards Studio 5.0.0')
    cmds=cli.add_subparsers(dest='command')
    cmds.add_parser('setup').add_argument('--defaults',action='store_true')
    run=cmds.add_parser('start',aliases=['serve'])
    run.add_argument('--port',type=int)
    run.add_argument('--no-browser',action='store_true')
    for keyname in ['console','status','token','doctor','mcp']:cmds.add_parser(keyname)
    a=cli.parse_args()
    root=cfg.home()
    cmd=a.command
    if cmd=='mcp':
        import expert_mcp
        return expert_mcp.serve()
    if cmd in ('console',None):
        cmd=choose(0,'工作區  '+str(root),dict(start='啟動 Studio',setup='工作區設定',status='查看狀態',doctor='環境檢查',exit='離開'),['start'])
    if cmd=='setup':setup(root,getattr(a,'defaults',False))
    elif cmd in ('start','serve'):serve(root,getattr(a,'port',None),getattr(a,'no_browser',False))
    elif cmd=='doctor':
        import check_ubuntu
        check_ubuntu.check()
        if not all(parser_port.check_native().values()):raise SystemExit(2)
    elif cmd in ('status','token'):
        live=running(root)
        if cmd=='token':
            if not live:raise InputError('Studio 尚未啟動')
            print(live['token'])
        else:
            print(root, '已設定' if (root/'workspace.json').exists() else '待設定',live.get('url','尚未啟動'))
            print('安裝位置',Path(__file__).parent)

if __name__=='__main__':
    try:main()
    except (EOFError,KeyboardInterrupt):raise SystemExit('已取消')
    except (OSError,ValueError) as e:raise SystemExit(str(e))

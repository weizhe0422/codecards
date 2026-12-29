"""Offline checks using only installed system libraries and the bundled samples."""
import sys,platform,os,subprocess,hashlib,tempfile
from pathlib import Path
def check():
    if sys.version_info<(3,9):raise SystemExit('需要 Python 3.9+。')
    try:import sqlite3,ssl
    except ImportError:raise SystemExit('請檢查 Python 的 sqlite3 和 ssl 模組。')
    from parser_port import check_native
    if (Path(__file__).resolve().parent/'.runtime/bin/python3').is_file():
        print('Bundled Python',sys.executable)
    print(platform.system(),platform.machine(),platform.mac_ver()[0] if platform.system()=="Darwin" else platform.libc_ver(),'Python',platform.python_version(),'SQLite',sqlite3.sqlite_version,ssl.OPENSSL_VERSION)
    print(subprocess.check_output(['git','--version'],text=True).strip())
    with tempfile.TemporaryDirectory() as d:
        db=sqlite3.connect(str(Path(d)/'check.db'))
        try:
            db.execute('CREATE TABLE t(x TEXT)')
            try:db.execute('CREATE VIRTUAL TABLE f USING fts5(x)')
            except sqlite3.OperationalError:print('SQLite 未提供 FTS5，部分搜尋功能不可用。')
        finally:db.close()
    native=Path(__file__).resolve().parent/'native'
    if platform.system()=='Darwin':
        native=native/('darwin-'+platform.machine().lower())
    for line in (native/'SHA256SUMS').read_text().splitlines():
        sha,name=line.split()
        if name not in ('astcli','tscli'):continue
        p=native/name
        if p.is_symlink() or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:
            raise SystemExit('原生程式不完整，請重新解壓完整發行包。')
        if not os.access(p,os.X_OK):
            try:p.chmod(p.stat().st_mode|0o100)
            except OSError:pass
    ok=check_native()
    import polyglot
    print('Parser',ok,'PL/SQL: built-in', 'Roslyn:',polyglot.ready(),flush=True)
    if not all(ok.values()):
        if platform.system()=='Darwin':print('Mac 外部解析器未全部啟用。Apple Silicon 請備妥 Xcode 命令列工具與 ARM64 Free Pascal 後再執行安裝包。')
        else:print('部分外部解析器未就緒。請檢查 x86-64、glibc 2.34+、執行權限及 noexec 掛載。仍可使用內建解析器。')
        if sys.argv[1:] and sys.argv[1] in ('--check','--self-test'):raise SystemExit(2)
if __name__=='__main__':check()

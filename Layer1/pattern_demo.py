"""Create two small independent Git repositories and scan them in an isolated data directory."""
from pathlib import Path
import tempfile,time,os
from jobs import Manager,git
IDS=['builtin','ast','tree']
def fixture(root,name,call):
    repo=root/name
    repo.mkdir()
    git(repo,'init','-q')
    git(repo,'symbolic-ref','HEAD','refs/heads/main')
    (repo/(name+'.pas')).write_text(f"""unit {name};
interface
implementation
procedure Ping;
begin
  WriteLn('initialization');
end;
{{$IFDEF DISABLED}}
initialization
  Off();
{{$ENDIF}}
initialization
  {call}();
finalization
  CloseApp();
end.
""",encoding='utf8')
    commit(repo)
    return repo
def commit(repo):
    git(repo,'add','.')
    git(repo,'-c','user.name=CodeCards','-c','user.email=example@localhost','-c','commit.gpgSign=false','commit','-qm','fixture')
def scan(m,repo,ids=IDS,flags='VER150, WIN32'):
    j=m.start(dict(repo=str(repo),branch='main',parsers=ids,defines=flags,cards_only=True))
    for _ in range(2400):
        if not m.active:break
        time.sleep(.025)
    if m.items[j]['state']!='done':raise RuntimeError(m.items[j]['note'])
    return j
if __name__=='__main__':
    os.umask(0o077)
    root=Path(tempfile.mkdtemp(prefix='CodeCards-Practice-',dir=Path.home()))
    m=Manager(root/'data'/'runs')
    for name,call in [('Alpha','StartA'),('Beta','StartB')]:
        repo=fixture(root,name,call)
        print(repo,scan(m,repo),flush=True)
    print('練習資料夾',root,flush=True)
    import subprocess,sys
    subprocess.run([sys.executable,'-Es','-X','utf8','app.py','--data',str(root/'data'),*sys.argv[1:]],check=True)

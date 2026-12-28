"""Publish only this release, using the authenticated owner's GitHub CLI."""
from pathlib import Path
import os,sys,shutil,tempfile,subprocess,json,time,zipfile,hashlib
repo='weizhe0422/codecards'
tag='v4.0.0'
site='https://weizhe0422.github.io/codecards/'
api='repos/'+repo
host='https://github.com/'+repo
def need(ok,why):
    if not ok:raise SystemExit(why)
def call(*args,quiet=False,missing=False,stdin=None):
    p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,input=stdin)
    if missing and p.returncode and 'HTTP 404' in p.stderr:return None
    if p.returncode:raise SystemExit(p.stderr.strip() or '執行失敗 '+args[0])
    if not quiet and p.stdout.strip():print(p.stdout.strip(),flush=True)
    return p.stdout.strip()
def get(path,missing=False):
    raw=call('gh','api',path,missing=missing,quiet=True)
    return json.loads(raw) if raw else None
def check(path,sha):
    need(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==sha,'檔案核對失敗 '+str(path))
def publish(root,check_only):
    os.chdir(root)
    call(sys.executable,'-IB','tools/check_release.py')
    commit=call('git','rev-parse','HEAD',quiet=True)
    need(call('git','rev-parse',tag+'^{commit}',quiet=True)==commit and not call('git','status','--porcelain',quiet=True),'標籤或來源有異動，請使用原始發行包。')
    hashes={line.split()[1]:line.split()[0] for line in Path('docs/SHA256SUMS.txt').read_text().splitlines()}
    hashes['SHA256SUMS.txt']=hashlib.sha256(Path('docs/SHA256SUMS.txt').read_bytes()).hexdigest()
    for f,h in hashes.items():check(Path('dist')/f,h)
    if check_only:print('離線核對完成。未連線 GitHub。');return
    need(shutil.which('gh') and shutil.which('curl'),'請先安裝 GitHub CLI (gh) 和 curl。')
    os.environ['GH_HOST']='github.com'
    who=get('user')
    need(who['login'].lower()=='weizhe0422' and who['id']==17548901,'請使用 weizhe0422 的 GitHub 帳號。')
    info=get(api,True)
    if not info:
        call('gh','repo','create',repo,'--public','--homepage',site,'--description','CodeCards Studio · Offline Delphi and PL/SQL code intelligence, evidence and interactive flow maps')
        info=get(api)
    need(info['owner']['id']==who['id'] and info['visibility']=='public' and not info['fork'] and not info['archived'],'Repo 擁有者、可見性或內容不符，停止。')
    def git(*args):
        return call('git','-c','credential.helper=','-c','credential.helper=!gh auth git-credential',*args,quiet=True)
    refs=git('ls-remote','--refs',host+'.git')
    remotes={k:h for h,k in (s.split() for s in refs.splitlines())}
    need(not refs or remotes.get('refs/heads/main')==commit,'已有不同版本的同名 Repo，未覆寫。')
    need(remotes.get('refs/tags/'+tag,commit)==commit,'已有不同版本的標籤，未覆寫。')
    git('push','--atomic',host+'.git','HEAD:refs/heads/main','refs/tags/'+tag)
    need(get(api+'/commits/main')['sha']==commit and get(api+'/commits/'+tag)['sha']==commit,'提交或標籤驗證失敗。')
    print('✓',host,commit,flush=True)
    def release():
        return next((x for x in get(api+'/releases') if x['tag_name']==tag),None)
    r=release()
    if not r:
        call('gh','release','create',tag,'-R',repo,'--verify-tag','--draft','--title','CodeCards Studio v4.0.0','--notes-file','RELEASE.md')
        r=release()
    need(r,'無法讀取 Release')
    rel=api+'/releases/'+str(r['id'])
    assets={a['name']:a for a in get(rel)['assets']}
    for name,sha in hashes.items():
        if name in assets:
            meta=assets[name]
            if meta.get('digest')=='sha256:'+sha:continue
            with tempfile.TemporaryDirectory() as tmp:
                call('gh','release','download',tag,'-R',repo,'--pattern',name,'--dir',tmp)
                check(Path(tmp)/name,sha)
        else:
            need(r['draft'],'公開 Release 缺少檔案，未變動。')
            call('gh','release','upload',tag,'-R',repo,'dist/'+name)
    uploaded={a['name']:a for a in get(rel)['assets']}
    for name,sha in hashes.items():
        a=uploaded[name]
        need(a['state']=='uploaded' and a['size']==(Path('dist')/name).stat().st_size and (not a.get('digest') or a['digest']=='sha256:'+sha),'上傳驗證失敗 '+name)
    if r['draft']:call('gh','release','edit',tag,'-R',repo,'--draft=false')
    need(not get(rel)['draft'],'Release 仍是草稿')
    print('✓',host+'/releases/tag/'+tag,flush=True)
    pages=get(api+'/pages',True)
    if not pages:
        call('gh','api','-X','POST',api+'/pages','--input','-',stdin=json.dumps({'source':{'branch':'main','path':'/docs'},'build_type':'legacy'}),quiet=True)
    else:need(pages.get('source',{}).get('branch')=='main' and pages['source']['path']=='/docs','已有不同 Pages 設定，未覆寫。')
    for attempt in range(36):
        result=subprocess.run(['curl','-fsSL','--max-time','12',site+'install.sh'],capture_output=True)
        if result.returncode==0 and result.stdout==Path('docs/install.sh').read_bytes():break
        if not attempt:print('等待 Pages 完成部署…',flush=True)
        time.sleep(5)
    else:raise SystemExit('已提交 Pages 設定，請檢查 '+host+'/settings/pages')
    with tempfile.TemporaryDirectory() as tmp:
        for name,sha in hashes.items():
            p=Path(tmp)/name
            call('curl','-fsSL','--retry','3','-o',str(p),host+'/releases/download/'+tag+'/'+name)
            check(p,sha)
        for path in ('index.html','flow.html','SHA256SUMS.txt'):
            p=Path(tmp)/path
            call('curl','-fsSL','--retry','3','-o',str(p),site+path)
            need(p.read_bytes()==Path('docs',path).read_bytes(),'Pages 內容不符 '+path)
    print('✓ Release 下載及 Pages 驗證完成',site)
if __name__=='__main__':
    need(sys.argv[1:] in ([],['--check']),'參數只接受 --check')
    need(shutil.which('git'),'需要 Git。')
    with tempfile.TemporaryDirectory(prefix='CodeCards-publish-') as tmp:
        here=Path(tmp);entry=Path(sys.argv[0]).absolute()
        if entry.name=='publish.py' and entry.parent.name=='tools':
            root=entry.parent.parent
        else:
            root=here/'repo'
            folder=entry if entry.is_dir() else entry.parent
            archive=zipfile.ZipFile(entry) if entry.is_file() and zipfile.is_zipfile(entry) else None
            def read(name):return archive.read(name) if archive else (folder/name).read_bytes()
            b=here/'repo.bundle';b.write_bytes(read('repo.bundle'))
            call('git','clone','--quiet','-b','main',str(b),str(root))
            (root/'dist').mkdir()
            for asset in ['CodeCards-4.0.0-Mac.zip','CodeCards-4.0.0-Ubuntu.zip','SHA256SUMS.txt']:
                (root/'dist'/asset).write_bytes(read('dist/'+asset))
        try:publish(root,'--check' in sys.argv)
        finally:os.chdir(here.parent)

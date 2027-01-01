"""Local-only UI for the Layer 1 scanner. Run python app.py."""
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
import argparse,studio_config,team,expert
from http.cookies import SimpleCookie
import card_contract
import ai_review, gap_review, pp_library, pilot, source_view
import impact
from compare import Comparisons
from discovery import ReviewError
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import threading
import webbrowser
import zipfile
from jobs import Manager, InputError, HOME, common_patterns

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,data,kind='application/json',status=200):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(data)))
        if hasattr(self,'cookie_header'):self.send_header('Set-Cookie',self.cookie_header)
        if hasattr(self,'encoding'):self.send_header('Content-Encoding',self.encoding)
        self.end_headers()
        self.wfile.write(data)
    def send_page(self,z,prefix,html,download=''):
        """Send a page whose JSON files go out as they are in the result, piece by piece.
        To read a large one into objects first would take ten times its size in this process."""
        parts=source_view.parts(lambda name:z.open(prefix+name),html)
        self.send_response(200)
        self.send_header('Content-Type','application/octet-stream' if download else 'text/html; charset=utf-8')
        self.send_header('Content-Length',str(sum(map(len,parts()))))
        if download:self.send_header('Content-Disposition','attachment; filename="'+download+'"')
        self.end_headers()
        for part in parts():self.wfile.write(part)
    def end_headers(self):
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
        super().end_headers()
    def allowed(self):
        return (self.headers.get('Host')==self.server.authority and self.headers.get('Sec-Fetch-Site','none') in ('same-origin','none')
                and self.headers.get('Origin',self.server.url)==self.server.url)
    def signed_in(self):
        if not self.server.login:return True
        jar=SimpleCookie()
        try:jar.load(self.headers.get('Cookie',''))
        except Exception:return False
        key=jar.get(self.server.cookie_name)
        return bool(key and key.value and secrets.compare_digest(key.value.encode(),self.server.session.encode()))
    def tool_asset(self):
        css=self.path.endswith('.css')
        data=(HOME/self.path[1:]).read_bytes()
        if self.path in ('/desk.css','/atlas.css','/theme.css','/parser.css','/library.css','/gap.css',
                          '/semantic.css','/retrieval.css','/bench.css','/neural.css'):
            data+=b'\n'+(HOME/'toolbar.css').read_bytes()
        return self.send(data,('text/css' if css else 'text/javascript')+'; charset=utf-8')
    def do_GET(self):
        if not self.allowed():return self.send({},status=403)
        if self.path in ('/hub','/hub/insights.js','/hub/ui.js','/hub/ui.css'):
            name,kind={'/hub/insights.js':('insights.js','text/javascript'),'/hub':('index.html','text/html'),'/hub/ui.js':('ui.js','text/javascript'),'/hub/ui.css':('ui.css','text/css')}[self.path]
            return self.send((HOME/'hub'/name).read_bytes().replace(b'@HUB@',self.server.hub.csrf.encode()),kind+'; charset=utf-8')
        if self.path in ('/favicon.ico','/mark.svg'):
            return self.send((HOME/'mark.svg').read_bytes(),'image/svg+xml')
        if self.path in ('/studio.css','/surface.css','/login.js','/knowledge.css','/knowledge.js'):
            return self.send((HOME/self.path[1:]).read_bytes(),('text/javascript' if self.path.endswith('.js') else 'text/css')+'; charset=utf-8')
        if not self.signed_in():
            if self.path=='/':return self.send((HOME/'login.html').read_bytes(),'text/html; charset=utf-8')
            return self.send({'error':'請回首頁登入 Studio。'},status=401)
        if self.path in ('/source.js','/source.css'):
            return self.send((HOME/self.path[1:]).read_bytes(),('text/javascript' if self.path.endswith('js') else 'text/css')+'; charset=utf-8')
        if self.path=='/studio.js':return self.send((HOME/'studio.js').read_bytes(),'text/javascript; charset=utf-8')
        if self.path=='/api/workspace':
            root=self.server.manager.root.parent
            import polyglot
            if not hasattr(self.server,'roslyn_ready'):self.server.roslyn_ready=polyglot.ready()
            return self.send(dict(roslyn=self.server.roslyn_ready,config=studio_config.read(root),ready=(root/'workspace.json').exists(),
                port=self.server.server_port,private=bool(self.server.login),model=self.server.gaps.settings()['config']['model']))
        if self.path=='/semantic':
            return self.send((HOME/'semantic.html').read_text(encoding='utf8').replace('@TOKEN@',self.server.token).replace('@EXAMPLE@','null').encode(),'text/html; charset=utf-8')
        if self.path in ('/library.html','/gap.html'):
            return self.send((HOME/self.path[1:]).read_bytes().replace(b'@TOKEN@',self.server.token.encode()),'text/html; charset=utf-8')
        if self.path in ('/','/advanced'):
            return self.send((HOME/('studio.html' if self.path=='/' else 'index.html')).read_bytes().replace(b'@TOKEN@',self.server.token.encode()),'text/html; charset=utf-8')
        if self.path=='/neural':
            return self.send((HOME/'validation/report.html').read_bytes().replace(b'<script src="../neural.js"></script>',b'<script src="/neural.js"></script>').replace(b'<link rel="stylesheet" href="../neural.css">',b'<link rel="stylesheet" href="/neural.css">'),'text/html; charset=utf-8')
        if self.path=='/retrieval':
            import issue_search
            data=issue_search.b.read(HOME/'retrieval'/'results.json')
            return self.send(issue_search.screen(data,self.server.token).encode(),'text/html; charset=utf-8')
        if self.path=='/bench':
            import issue_bench
            page=issue_bench.screen(issue_bench.read(HOME/'benchmark'/'results.json'),True)
            return self.send(page.replace('@TOKEN@',self.server.token,1).encode(),'text/html; charset=utf-8')
        if self.path in ('/semantic.js','/semantic.css','/neural.js','/neural.css','/bench.js','/bench.css','/retrieval.js','/retrieval.css'):
            return self.tool_asset()
        if self.path=='/regression-1557':
            import issue_report
            return self.send(issue_report.render(False).encode(),'text/html; charset=utf-8')
        if self.path=='/sample':
            doc=json.loads((HOME/'sample'/'layer1.json').read_text(encoding='utf8'))
            return self.send(card_contract.viewer(doc,False).encode(),'text/html; charset=utf-8')
        if self.path in ('/classic-parser.css','/desk.js','/desk.css','/theme.css','/library.js','/library.css','/gap.js','/gap.css','/parser.css','/parser.js','/change.js','/change.css','/comparison.js','/impact.js','/impact.css','/ui.js','/ui.css','/flow.css','/flow.js','/discovery.js','/discovery.css'):
            return self.tool_asset()
        m=self.server.manager
        if self.path=='/parser.html':
            return self.send((HOME/'parser.html').read_bytes(),'text/html; charset=utf-8')
        if self.path in ('/atlas.css','/atlas.js'):
            return self.tool_asset()
        if self.path=='/map-demo':
            import atlas
            return self.send(atlas.page(atlas.payload(json.loads((HOME/'sample/layer1.json').read_bytes())),False).encode(),'text/html; charset=utf-8')
        viz=re.fullmatch(r'/api/([0-9a-f]{32})/(map|map-html)(?:/(primary|tree|ast|builtin))?',self.path)
        if viz:
            import atlas
            try:
                j,view,k=viz.groups()
                data,primary=atlas.read(m,j,k)
                standalone=view=='map-html'
                with zipfile.ZipFile(m.folder(j)/'result.zip') as z:
                    return self.send_page(z,'' if primary else 'parsers/'+data['engine']+'/',atlas.page(data,standalone,j,primary),
                        'FlowMap-'+j[:8]+'-'+data['engine']+'.html' if standalone else '')
            except (ValueError,KeyError,OSError,zipfile.BadZipFile,InputError):
                return self.send({'error':'無法讀取此版本的流程圖。'},status=404)
        if self.path=='/api/parser-options':
            import parser_port
            if not hasattr(self.server,'parser_check'):self.server.parser_check=parser_port.check_native()
            return self.send(self.server.parser_check)
        if self.path=='/api/comparisons':return self.send(self.server.comparisons.list())
        diff=re.fullmatch(r'/api/compare/([0-9a-f]{32})/(report|download)',self.path)
        if diff:
            j,action=diff.groups()
            try:
                store=self.server.comparisons
                result=store.report(j)
                if action=='report':
                    with zipfile.ZipFile(result) as z:data=json.loads(z.read('report.json'))
                    data['progress']=store.progress(j)
                    return self.send(data)
                with result.open('rb') as f:
                    self.send_response(200)
                    self.send_header('Content-Type','application/zip')
                    self.send_header('Content-Length',str(result.stat().st_size))
                    self.send_header('Content-Disposition','attachment; filename="CodeCards-Change-'+j[:10]+'.zip"')
                    self.end_headers();shutil.copyfileobj(f,self.wfile)
                    return
            except (ValueError,OSError,KeyError,zipfile.BadZipFile):return self.send({'error':'無法讀取比較結果。'},status=404)
        if self.path in ('/api/discover','/api/lab'):
            return self.send(m.registry.view(self.path=='/api/lab'))
        if self.path=='/api/patterns':return self.send(common_patterns(m))
        if self.path=='/api/jobs':
            return self.send(dict(jobs=m.list(),git=bool(shutil.which('git')),folder=str(m.root)))
        other=re.fullmatch(r'/api/([0-9a-f]{32})/study/(tree|ast|builtin)',self.path)
        if other:
            j,k=other.groups()
            try:
                with m.lock:
                    p=m.folder(j)/'result.zip'
                    job=m.items[j]
                    if job['state']!='done' or k not in job['parsers'][1:] or p.is_symlink():raise InputError()
                with zipfile.ZipFile(p) as z:
                    return self.send_page(z,'parsers/'+k+'/',card_contract.viewer(source_view.CARDS,False,source_view.search_in(z,'parsers/'+k+'/')))
            except (OSError,KeyError,ValueError,InputError,zipfile.BadZipFile):
                return self.send({'error':'無法讀取快照。'},status=404)
        match=re.fullmatch(r'/api/([0-9a-f]{32})/(download|cards|layer1|viewer|parser|offline|study)',self.path)
        if match:
            j,action=match.groups()
            try:
                with m.lock:
                    p=m.folder(j)/'result.zip'
                    if m.items[j]['state']!='done' or p.is_symlink():raise InputError()
                if action=='study':
                    with zipfile.ZipFile(p) as z:
                        return self.send_page(z,'',card_contract.viewer(source_view.CARDS,False,source_view.search_in(z)))
                if action=='parser':
                    with zipfile.ZipFile(p) as z:return self.send(z.read('Parser.json'))
                if action in ('layer1','viewer','offline'):
                    name='Parser.html' if action=='offline' else 'layer1.json'
                    with zipfile.ZipFile(p) as z:
                        if action=='viewer':return self.send_page(z,'',card_contract.viewer(source_view.CARDS,search=source_view.search_in(z)),'Cards.html')
                        content=z.read(name)
                    self.send_response(200)
                    self.send_header('Content-Disposition','attachment; filename="'+name+'"')
                    self.send_header('Content-Type','application/octet-stream')
                    self.send_header('Content-Length',str(len(content)))
                    self.end_headers()
                    self.wfile.write(content)
                    return
                if action=='cards':
                    with zipfile.ZipFile(p) as z:
                        return self.send(z.read('cards.json'))
                with p.open('rb') as f:
                    self.send_response(200)
                    self.send_header('Content-Type','application/zip')
                    self.send_header('Content-Length',str(p.stat().st_size))
                    self.send_header('Content-Disposition','attachment; filename="CodeCards-'+j[:10]+'.zip"')
                    self.end_headers()
                    shutil.copyfileobj(f,self.wfile)
                return
            except (InputError,OSError,zipfile.BadZipFile,KeyError):pass
        self.send({'error':'找不到結果檔。'},status=404)
    def do_POST(self):
        if self.path==expert.ROUTE:return expert.post(self)
        if self.path=="/api/hub" or self.path.startswith("/api/gitlab/"):return team.post(self)
        if self.path=='/api/login' and self.allowed() and self.server.login and self.headers.get_content_type()=='application/json':
            try:
                n=int(self.headers.get('Content-Length',0))
                if not 0<n<=512:raise ValueError
                code=json.loads(self.rfile.read(n))['code']
                if not isinstance(code,str) or not secrets.compare_digest(code.encode(),self.server.login.encode()):raise ValueError
            except (TypeError,KeyError,ValueError):return self.send({'error':'登入碼無效'},status=403)
            self.cookie_header=self.server.cookie_name+'='+self.server.session+'; HttpOnly; SameSite=Strict; Path=/'
            return self.send({'ok':True})
        if not self.signed_in() or not self.allowed() or self.headers.get('X-Local-Token')!=self.server.token or self.headers.get_content_type()!='application/json':
            return self.send({'error':'請重新整理本機頁面後再操作。'},status=403)
        try:
            n=int(self.headers.get('Content-Length',0))
            if not 0<n<=16384:raise InputError('表單大小不符。')
            obj=json.loads(self.rfile.read(n))
            if not isinstance(obj,dict):raise InputError('表單格式不符。')
            m=self.server.manager
            if self.path=='/api/logout':
                self.server.session=secrets.token_urlsafe(32)
                self.cookie_header=self.server.cookie_name+'=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/'
                return self.send({'ok':True})
            if self.path=='/api/workspace':
                with m.lock:return self.send(studio_config.write(m.root.parent,obj))
            if self.path=='/api/semantic':return self.send(self.server.semantic.dispatch(obj))
            if self.path=='/api/retrieve':
                import issue_search
                d=issue_search.search(m,self.server.gaps,obj)
                d['uid']=self.server.pilot.issue(d)
                return self.send(d)
            if self.path=='/api/search-review':return self.send(self.server.pilot.action(obj))
            if self.path=='/api/bench':
                import issue_bench
                return self.send(issue_bench.job_test(m,obj))
            if self.path=='/api/library':return self.send(self.server.library.dispatch(obj))
            if self.path=='/api/gap':return self.send(self.server.gaps.dispatch(obj))
            if self.path=='/api/compare':return self.send(dict(id=self.server.comparisons.start(obj)),status=202)
            match=re.fullmatch('/api/compare/([0-9a-f]{32})/(progress|clean)',self.path)
            if match:
                j,action=match.groups()
                if action=='clean':return self.send(dict(work=self.server.comparisons.retry(j)))
                return self.send(self.server.comparisons.progress(j,obj))
            if self.path in ('/api/impact-index','/api/impact'):
                index=self.server.impact.get(obj.get('lab') is True)
                if self.path=='/api/impact-index':return self.send(index.catalog())
                if obj.get('version')!=index.version:
                    raise InputError('分析快照有變更，請更新清單後再查詢。')
                kind=obj.get('kind')
                name=obj.get('name')
                if kind not in ('procedure','component','table') or not isinstance(name,str) or not name.strip():
                    raise InputError('請指定查詢類型及完整名稱。')
                return self.send(index.query(kind,name.strip()))
            if self.path=='/api/trial':return self.send(m.registry.preview(obj))
            if self.path=='/api/publish':return self.send(m.registry.publish(obj))
            if self.path=='/api/inspect':return self.send(ai_review.inspect(m.registry.locate(obj)))
            if self.path=='/api/advice':return self.send(ai_review.analyze(m.registry.locate(obj),obj.get('model_token')))
            if self.path=='/api/start':return self.send({'id':m.start(obj)},status=202)
            match=re.fullmatch(r'/api/([0-9a-f]{32})/clean',self.path)
            if match:
                m.clean(match[1])
                return self.send({'ok':True})
            self.send({'error':'無此操作。'},status=404)
        except (InputError,ReviewError) as e:self.send({'error':str(e)},status=400)
        except (ValueError,OSError,RuntimeError):self.send({'error':'請確認輸入、檔案權限及剩餘空間。'},status=400)

def start_server(root,port=0,private=False):
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.authority='127.0.0.1:'+str(server.server_port)
    server.url='http://'+server.authority
    server.login=secrets.token_urlsafe(18) if private else ''
    server.session=secrets.token_urlsafe(32)
    server.cookie_name='ccstudio_'+str(server.server_port)
    server.token=secrets.token_urlsafe(32)
    server.manager=Manager(root)
    server.pilot=pilot.Review(server.manager.root)
    server.gaps=gap_review.Desk(server.manager)
    server.hub=team.Hub(server.manager,server.gaps)
    import sem_review
    server.semantic=sem_review.Desk(server.manager,server.gaps)
    server.manager.semantic=server.semantic
    server.library=pp_library.Library(server.manager,server.gaps)
    server.impact=impact.Store(server.manager)
    server.comparisons=Comparisons(server.manager,server.impact)
    return server

def single_instance(root):
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    f=(root/'.instance').open('a+b')
    try:
        if os.name=='nt':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise SystemExit('此工作目錄已有執行中的服務。請回到原視窗，或先停止原服務。')
    return f

if __name__=='__main__':
    from studio_cli import serve
    cli=argparse.ArgumentParser()
    cli.add_argument('--data',type=Path,default=studio_config.home())
    cli.add_argument('--port',type=int,default=None)
    cli.add_argument('--no-browser',action='store_true')
    args=cli.parse_args()
    if os.name!='nt':os.umask(0o077)
    serve(args.data,args.port,args.no_browser)

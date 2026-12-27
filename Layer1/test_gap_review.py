"""Local HTTP protocol fixture only. No model weights, network downloads or code execution."""
import unittest,tempfile,json,threading,time,ssl,shutil,subprocess
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from jobs import Manager
from gap_review import Desk,validate,Problem,group_patterns
import gap_model

class Stub(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        req=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        user=json.loads(req['messages'][1]['content'])
        self.server.seen.append((self.path,self.headers.get('Authorization'),user))
        if self.path=='/redirect':
            self.send_response(302);self.send_header('Location','/other');self.end_headers();return
        if isinstance(user,list):
            ans=dict(decision='PROPOSE',title='初始化',reason='模擬跨 Repo 樣本',exclude='註解',test='回歸',members=[dict(id=x['id'],start=x['start'],end=x['start']+1) for x in user])
        elif 'samples' in user and 'common_identifiers' in user:
            ans=dict(decision='PROPOSE',fixed=[],title='區段',reason='模擬歸納',exclude='註解',test='上下界')
        elif 'test' in user:ans={'status':'ok'}
        else:
            lines=user['focus']
            ans=dict(cause='SYNTAX',reason='測試用，宣告不完整',anchor=lines[0]['text'].strip(),rule='保留下一個方法的起點',test='缺少結尾時報警',cards=[])
            if 'initialization' in ans['anchor']:
                ans.update(cause='LIFECYCLE',reason='測試用，未對初始化區建卡',rule='辨識生命週期區段',test='驗證兩個區段的邊界',
                    cards=[dict(type='CODE',name=lines[i]['text'].strip(),start=lines[i]['line'],end=lines[i+1]['line'],summary='模擬輸出') for i in (0,2)])
                if self.path=='/bad':ans['cards'][0]['end']=999
        raw=json.dumps({'choices':[{'message':{'content':json.dumps(ans)}}]}).encode()
        self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers()
        self.wfile.write(raw)

def stub():
    srv=ThreadingHTTPServer(('127.0.0.1',0),Stub);srv.seen=[]
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    return srv,'http://127.0.0.1:'+str(srv.server_port)

class Network(unittest.TestCase):
    def test_protected(self):
        for url in ('https://user:pass@host/api','http://10.0.0.2/api?key=x','file:///tmp/a','https://x:123456/v1'):
            with self.assertRaises(Problem):gap_model.parse(dict(url=url,model='foo'))
        for url in ('http://192.168.1.1/a','https://203.0.113.1/api','http://169.254.169.254/api'):
            with self.assertRaises(Problem):gap_model.addresses(urlsplit(url),False)
        self.assertTrue(gap_model.addresses(urlsplit('https://10.1.2.3/a'),False))
    @unittest.skipUnless(shutil.which('openssl'),'optional TLS integration test needs openssl')
    def test_ca_tls(self):
        with tempfile.TemporaryDirectory() as tmp:
            ca=Path(tmp)/'local.pem';key=Path(tmp)/'key.pem'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',str(key),
                '-out',str(ca),'-subj','/CN=localhost','-days','1','-addext','subjectAltName=IP:127.0.0.1'],
                check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(ca,key)
            srv=ThreadingHTTPServer(('127.0.0.1',0),Stub);srv.seen=[]
            srv.socket=ctx.wrap_socket(srv.socket,server_side=True)
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                cfg=gap_model.parse(dict(url='https://127.0.0.1:'+str(srv.server_port)+'/v1/chat/completions',model='fixture'))
                with self.assertRaises(Problem):gap_model.ask(cfg,'secret','ping',dict(test='ping'))
                self.assertEqual(srv.seen,[])
                self.assertEqual(gap_model.ask(dict(cfg,ca=str(ca)),'secret','ping',dict(test='ping')),{'status':'ok'})
                self.assertEqual(srv.seen[0][1],'Bearer secret')
            finally:srv.shutdown();srv.server_close()
    def test_redirect(self):
        srv,url=stub()
        try:
            with self.assertRaisesRegex(Problem,'302'):
                gap_model.ask(gap_model.parse(dict(url=url+'/redirect',model='local')),'','',dict(test='ping'))
            self.assertEqual(len(srv.seen),1)
        finally:srv.shutdown();srv.server_close()
    def test_group(self):
        def item(path,name,state='pending'):
            return dict(id=path,start=2,path=path,snippet='procedure '+name+';',language='Delphi',
             answer=dict(review=state,cause='NESTED',rule='x',test='a',anchor='procedure'))
        g=group_patterns([item('a.pas','Foo'),item('b.pas','Bar'),item('c.pas','Test','rejected')])[0]
        self.assertEqual(g['files'],2);self.assertIn('procedure ID ; × 2',g['shared'])
    def test_evidence(self):
        r=dict(id='id',snippet='begin\nend;',start=3,end=4,path='a',blob='x')
        obj=dict(cause='LIFECYCLE',reason='a',rule='b',test='c',anchor='begin',
          cards=[dict(type='CODE',start=3,end=4,name='invented',summary='b')])
        with self.assertRaises(Problem):validate(obj,r,'test')
        obj['cards'][0]['name']='begin'
        self.assertEqual(validate(obj,r,'test')['cards'][0]['evidence']['snippet'],r['snippet'])
        obj['cause']='UNKNOWN'
        with self.assertRaises(Problem):validate(obj,r,'test')

class Live(unittest.TestCase):
    def test_end_to_end(self):
        srv,url=stub()
        self.addCleanup(srv.server_close);self.addCleanup(srv.shutdown)
        with tempfile.TemporaryDirectory() as tmp:
            m=Manager(Path(tmp)/'runs')
            j=m.start(dict(demo=True,parserDemo=True,parsers=['builtin','ast','tree'],cards_only=True))
            for _ in range(1600):
                if not m.active:break
                time.sleep(.025)
            self.assertEqual(m.items[j]['state'],'done')
            self.assertEqual(m.items[j]['work'],'cleaned')
            z=m.folder(j)/'result.zip';original=z.read_bytes()
            desk=Desk(m)
            def config(path,key=''):
                return desk.dispatch(dict(action='configure',url=url+path,key=key,model='test',version=desk.version,keep=True))
            config('/bad','first-key')
            desk.dispatch(dict(action='test',version=desk.version))
            self.assertEqual(srv.seen[-1][1:],('Bearer first-key',{'test':'ping'}))
            self.assertNotIn('first-key',desk.path.read_text())
            r=next(v for v in desk.report(j)['rows'] if v['path']=='Fake.pas')
            req=dict(action='analyze',job=j,id=r['id'],version=desk.version)
            with self.assertRaises(Problem):desk.dispatch(req)
            self.assertFalse(config('/v1/chat/completions')['hasKey'])
            with self.assertRaises(Problem):desk.dispatch(req)
            req.update(version=desk.version)
            a=desk.dispatch(req)
            self.assertEqual(len(a['cards']),2)
            self.assertIsNone(srv.seen[-1][1])
            self.assertEqual(set(srv.seen[-1][2]),{'focus','language','before','after'})
            self.assertTrue(srv.seen[-1][2]['before'])
            self.assertEqual(a['cards'][1]['evidence']['start_line'],12)
            self.assertEqual(a['review'],'pending')
            accepted=desk.dispatch(dict(action='review',decision='accepted',job=j,id=r['id'],revision=a['revision']))
            self.assertEqual(accepted['review'],'accepted')
            with self.assertRaises(Problem):desk.dispatch(req)
            other=Desk(Manager(m.root))
            self.assertEqual(other.report(j)['patterns'][0]['accepted'],1)
            self.assertEqual(other.settings()['config']['model'],'test')
            self.assertFalse(other.settings()['hasKey'])
            self.assertEqual(z.read_bytes(),original)

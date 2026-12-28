"""Exercise both auth modes with a loopback-only Chat Completions stub."""
import json,os,tempfile,threading,unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import ai_review,gap_model,gap_review

class Stub(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        msg=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.requests.append((self.headers.get_all('Authorization'),self.headers.get_all('api-key'),
            json.loads(msg['messages'][-1]['content'])))
        result={'status':'ok'} if self.path!='/review' else dict(decision='REVIEW',pos=None,reason='test',verify='test')
        self.send_response(401 if self.path=='/denied' else 200)
        self.end_headers()
        self.wfile.write(json.dumps(dict(choices=[dict(message=dict(content=json.dumps(result)))])).encode())

class Auth(unittest.TestCase):
    def setUp(self):
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Stub)
        self.server.requests=[]
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url='http://127.0.0.1:'+str(self.server.server_port)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.manager=SimpleNamespace(root=Path(tmp.name),list=lambda:[])
        self.d=gap_review.Desk(self.manager)

    def configure(self,mode='bearer',key='',path='/test'):
        return self.d.dispatch(dict(action='configure',url=self.url+path,model='stub',auth=mode,
            keep=True,key=key,version=self.d.version))

    def ping(self):
        return self.d.dispatch(dict(action='test',version=self.d.version))

    def test_exclusive_headers_and_restart(self):
        for mode,expected in [('bearer',(['Bearer dummy-A'],None)),('api-key',(None,['dummy-B']))]:
            value='dummy-A' if mode=='bearer' else 'dummy-B'
            config=self.configure(mode,value)
            self.assertTrue(config['hasKey'])
            self.assertTrue(self.configure(mode)['hasKey'])
            self.assertTrue(self.ping()['ok'])
            self.assertEqual(self.server.requests[-1],(*expected,{'test':'ping'}))
            self.assertNotIn(value,json.dumps(config)+self.d.path.read_text())
            new=gap_review.Desk(self.manager).settings()
            self.assertFalse(new['hasKey'])
            self.assertEqual(new['config']['auth'],mode)

    def test_legacy_and_switch(self):
        self.assertEqual(gap_model.parse(dict(url=self.url+'/test',model='m'))['auth'],'bearer')
        self.configure(key='dummy')
        self.assertFalse(self.configure('api-key')['hasKey'])
        self.ping()
        self.assertEqual(self.server.requests[-1][:2],(None,None))
        self.configure('api-key','dummy')
        self.assertFalse(self.configure('api-key',path='/other')['hasKey'])

    def test_invalid_and_denied(self):
        for mode,value in [('unknown','xyz'),('api-key','key\r\ninvalid'),('bearer','Bearer key')]:
            with self.assertRaises(gap_model.Problem):self.configure(mode,value)
        self.configure('api-key','dummy','/denied')
        with self.assertRaisesRegex(gap_model.Problem,'401'):self.ping()
        self.assertEqual(len(self.server.requests),1)

    def test_discovery(self):
        group=dict(call='foo',arity=0,scopes=[])
        with patch.dict(os.environ,dict(CODECARDS_URL=self.url+'/review',CODECARDS_MODEL='stub',
                CODECARDS_AUTH_MODE='api-key',CODECARDS_KEY='dummy-B')):
            view=ai_review.inspect(group)
            self.assertNotIn('dummy-B',json.dumps(view))
            ai_review.analyze(group,view['token'])
            self.assertEqual(self.server.requests[-1][:2],(None,['dummy-B']))

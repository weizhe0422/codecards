import unittest,tempfile,json,threading,http.client
from pathlib import Path
import app,studio_config as cfg
class Studio(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.s=app.start_server(self.root/'runs',private=True)
        threading.Thread(target=self.s.serve_forever,daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
    def req(self,path,body=None,cookie='',token=''):
        c=http.client.HTTPConnection(self.s.authority,timeout=3)
        c.request('GET' if body is None else 'POST',path,json.dumps(body) if body is not None else None,headers={'Content-Type':'application/json','Cookie':cookie,'X-Local-Token':token})
        r=c.getresponse()
        data=r.read()
        c.close()
        return r.status,data,r.headers
    def test_auth(self):
        self.assertNotIn(self.s.token.encode(),self.req('/')[1])
        for path in ['/api/jobs','/advanced','/api/workspace','/semantic']:self.assertEqual(401,self.req(path)[0])
        self.assertEqual(403,self.req('/api/login',dict(code='wrong'))[0])
        cookie=self.req('/api/login',dict(code=self.s.login))[2]['Set-Cookie'].split(';')[0]
        self.assertIn(self.s.token.encode(),self.req('/',cookie=cookie)[1])
        self.assertEqual(403,self.req('/api/workspace',cfg.DEFAULT,cookie)[0])
        self.assertEqual(200,self.req('/api/workspace',cfg.DEFAULT,cookie,self.s.token)[0])
        self.assertEqual(cfg.read(self.root),cfg.DEFAULT)
        self.assertEqual(200,self.req('/api/logout',{},cookie,self.s.token)[0])
        self.assertEqual(401,self.req('/api/jobs',cookie=cookie)[0])
    def test_workspace(self):
        cfg.write(self.root,cfg.DEFAULT)
        for bad in [dict(port=True),dict(branch='--bad'),dict(name=''),dict(auto='False'),dict(mode='bad'),dict(parsers=[]),dict(token='bad')]:
            with self.assertRaises(ValueError):cfg.write(self.root,dict(cfg.DEFAULT,**bad))
            self.assertEqual(cfg.read(self.root),cfg.DEFAULT)

    def test_foreground_shutdown(self):
        import studio_cli,os,signal,contextlib,io
        from unittest.mock import patch
        old=signal.getsignal(signal.SIGTERM)
        self.addCleanup(signal.signal,signal.SIGTERM,old)
        with patch.object(app.ThreadingHTTPServer,'serve_forever',side_effect=KeyboardInterrupt),contextlib.redirect_stdout(io.StringIO()):
            studio_cli.serve(self.root,0,True)
        self.assertFalse((self.root/'.studio.json').exists())

import base64
import http.client
import json
import threading
import unittest
from unittest.mock import patch
import server

class ServerTest(unittest.TestCase):
    def setUp(self):
        self.server=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        server.REQUESTS.clear()
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
    def request(self,path,headers=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        try:
            conn.request('GET',path,headers=headers or {}); r=conn.getresponse()
            return r.status,r.read()
        finally: conn.close()
    def test_health(self):
        self.assertEqual(self.request('/healthz')[0],200)
    def test_password_protects_ui_and_apis(self):
        with patch.object(server,'HOSTED',True),patch.object(server,'PASSWORD','fake-test-password'):
            self.assertEqual(self.request('/')[0],401)
            self.assertEqual(self.request('/api/openalex/works')[0],401)
            self.assertEqual(self.request('/api/ndl?title=foo')[0],401)
            auth={'Authorization':'Basic '+base64.b64encode(b'research:fake-test-password').decode()}
            self.assertEqual(self.request('/',auth)[0],200)
            self.assertEqual(self.request('/.env',auth)[0],404)
    def test_openalex_proxy(self):
        with patch.object(server,'HOSTED',False),patch.object(server,'load_key',return_value='fake-test-key'),patch.object(server,'get',return_value=b'{"results":[]}') as mock:
            code,body=self.request('/api/openalex/works?search=library&evil=test')
            self.assertEqual(code,200); self.assertEqual(json.loads(body),{'results':[]})
            self.assertEqual(mock.call_args.args[0],'https://api.openalex.org/works?search=library')
            self.assertEqual(mock.call_args.args[1],{'Authorization':'Bearer fake-test-key'})
    def test_rate_limit(self):
        with patch.object(server,'HOSTED',False),patch.object(server,'RATE',1),patch.object(server,'get',return_value=b'{}'):
            self.assertEqual(self.request('/api/openalex/works')[0],200)
            self.assertEqual(self.request('/api/openalex/works')[0],429)
    def test_invalid_endpoint(self):
        with patch.object(server,'HOSTED',False):
            self.assertEqual(self.request('/api/openalex/unknown')[0],404)
if __name__=='__main__': unittest.main()

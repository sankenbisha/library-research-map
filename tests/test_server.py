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

    def test_jstage_xml(self):
        raw=b'''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:p="http://prismstandard.org/namespaces/basic/2.0/" xmlns:o="http://a9.com/-/spec/opensearch/1.1/"><result><status>0</status></result><o:totalResults>1</o:totalResults><entry><article_title><ja>Sample</ja></article_title><author><ja><name>A</name><name>B</name></ja></author><pubyear>2024</pubyear><p:doi>10.1234/test</p:doi><article_link><ja>https://www.jstage.jst.go.jp/article/sample</ja></article_link></entry></feed>'''
        result=server.parse_jstage(raw)
        self.assertEqual(result['total'],1)
        self.assertEqual(result['results'][0]['authors'],['A','B'])
        self.assertEqual(result['results'][0]['doi'],'10.1234/test')
        self.assertEqual(result['results'][0]['year'],2024)
    def test_jstage_api_error(self):
        with self.assertRaises(ValueError):
            server.parse_jstage(b'<feed xmlns="http://www.w3.org/2005/Atom"><result><status>1</status><message>invalid query</message></result></feed>')
    def test_jstage_bad_issn(self):
        with self.assertRaises(ValueError):
            server.jstage({'issn':['bad']})


    def test_ndl_discovery_xml(self):
        raw=b'''<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"><numberOfRecords>1</numberOfRecords><records><record><recordData><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:dct="http://purl.org/dc/terms/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcndl="http://ndl.go.jp/dcndl/terms/"><dcndl:BibliographicResource rdf:about="https://ndlsearch.ndl.go.jp/books/example"><dct:title>Article</dct:title><dc:creator>Author</dc:creator><dct:issued>2024</dct:issued><dct:identifier rdf:datatype="http://ndl.go.jp/dcndl/terms/DOI">10.1234/a</dct:identifier></dcndl:BibliographicResource></rdf:RDF></recordData></record></records></searchRetrieveResponse>'''
        r=server.parse_ndl_discovery(raw)
        self.assertEqual(r['total'],1)
        self.assertEqual(r['results'][0]['authors'],['Author'])
        self.assertEqual(r['results'][0]['doi'],'10.1234/a')
    def test_ndl_discovery_requires_search(self):
        with self.assertRaises(ValueError):
            server.ndl_discover({'scope':['zassaku']})


    def test_storage_revision_and_conflict(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.sqlite3'
            data={'version':1,'archive':{'version':1,'records':[],'history':[]},'db':{'people':[],'works':[],'demo':False}}
            self.assertEqual(server.store_read(path)['revision'],0)
            self.assertEqual(server.store_write(path,0,data)['revision'],1)
            self.assertTrue(server.store_write(path,0,data)['conflict'])
            self.assertEqual(server.store_read(path)['data'],data)
            data['db']['demo']=True
            with self.assertRaises(ValueError): server.store_write(path,1,data)


    def test_neon_snapshot_revision(self):
        data={'version':1,'archive':{'version':1,'records':[],'history':[]},'db':{'people':[],'works':[],'demo':False}}
        with patch.object(server,'neon_sql',side_effect=[[],[{'revision':'1'}]]) as sql:
            self.assertEqual(server.neon_write(0,data)['revision'],1)
            self.assertIn('ON CONFLICT',sql.call_args.args[0])
        with patch.object(server,'neon_sql',side_effect=[[],[]]) as sql:
            self.assertTrue(server.neon_write(1,data)['conflict'])
            self.assertIn('revision=$1::integer',sql.call_args.args[0])
        with patch.object(server,'neon_sql',side_effect=[[],[{'revision':'1','body':json.dumps(data)}]]):
            self.assertEqual(server.neon_read()['data'],data)
    def test_neon_rejects_other_hosts(self):
        with patch.dict(server.os.environ,{'DATABASE_URL':'postgresql://user:secret@example.com/db'}):
            with self.assertRaises(RuntimeError): server.neon_sql('SELECT 1')

if __name__=='__main__': unittest.main()

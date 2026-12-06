#!/usr/bin/env python3
"""Local server and password-protected hosted beta. No dependencies."""
import os, json, re, urllib.request, urllib.parse, urllib.error, xml.etree.ElementTree as ET
import base64, hmac, time, threading
from collections import deque
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
ROOT=Path(__file__).resolve().parent
HOSTED=os.getenv('HOSTED','0')=='1'
PASSWORD=os.getenv('SITE_PASSWORD','')
USER=os.getenv('SITE_USER','research')
REQUESTS=deque()
LOCK=threading.Lock()
SLOTS=threading.BoundedSemaphore(4)
RATE=30

def authorized(value):
    if not HOSTED: return True
    expected='Basic '+base64.b64encode((USER+':'+PASSWORD).encode()).decode()
    return bool(PASSWORD) and hmac.compare_digest(value.encode(),expected.encode())

def take_request():
    now=time.monotonic()
    with LOCK:
        while REQUESTS and now-REQUESTS[0]>=60: REQUESTS.popleft()
        if len(REQUESTS)>=RATE: return False
        REQUESTS.append(now); return True


def load_key():
    key=os.getenv('OPENALEX_API_KEY','').strip()
    if not key and (ROOT/'.env').exists():
        for line in (ROOT/'.env').read_text(encoding='utf-8').splitlines():
            if line.startswith('OPENALEX_API_KEY='): key=line.split('=',1)[1].strip().strip('"\'')
    return key

def get(url,headers=None):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'LibraryResearchMap/0.1',**(headers or {})}),timeout=35) as r:
        return r.read(25_000_000)

def ndl(params):
    def quoted(s): return '"'+s.replace('"',' ').replace('\\',' ')+'"'
    clauses=[k+'='+quoted(params[k][0][:200]) for k in ('title','author') if params.get(k) and params[k][0]]
    if not clauses: raise ValueError('検索語が必要です。')
    # NDL SRU uses creator as an index; OpenSearch uses creator as well.
    query=' AND '.join(c.replace('author=','creator=',1) if c.startswith('author=') else c for c in clauses)
    url='https://ndlsearch.ndl.go.jp/api/sru?'+urllib.parse.urlencode({'operation':'searchRetrieve','version':'1.2','recordSchema':'dcndl','recordPacking':'xml','maximumRecords':30,'query':query})
    root=ET.fromstring(get(url)); ns={'s':'http://www.loc.gov/zing/srw/','dc':'http://purl.org/dc/elements/1.1/','dct':'http://purl.org/dc/terms/','rdf':'http://www.w3.org/1999/02/22-rdf-syntax-ns#','dcndl':'http://ndl.go.jp/dcndl/terms/','foaf':'http://xmlns.com/foaf/0.1/'}
    total=root.findtext('.//s:numberOfRecords',default='0',namespaces=ns); results=[]
    diag=root.find('.//{http://www.loc.gov/zing/srw/diagnostic/}message')
    if diag is not None: raise ValueError('NDL SRU: '+str(diag.text))
    def texts(node,paths):
        vals=[]
        for path in paths:
            for e in node.findall(path,ns):
                t=' '.join(' '.join(e.itertext()).split());
                if t and t not in vals: vals.append(t)
        return vals
    for rec in root.findall('.//s:record',ns):
        data=rec.find('s:recordData',ns)
        if data is None: continue
        title=next(iter(texts(data,['.//dct:title','.//dc:title'])),'(無題)')
        author=' / '.join(texts(data,['.//dc:creator','.//dct:creator','.//dct:creator//foaf:name']))
        date=' / '.join(texts(data,['.//dct:issued','.//dc:date'])); y=re.search(r'\b(1[89]\d{2}|20\d{2})\b',date)
        ident=rec.findtext('s:recordIdentifier',default='',namespaces=ns)
        candidates=[v for e in data.iter() for v in [e.get('{'+ns['rdf']+'}about',''),e.get('{'+ns['rdf']+'}resource','')] if v.startswith('https://ndlsearch.ndl.go.jp/books/')]
        url=next(iter(candidates),'https://ndlsearch.ndl.go.jp/search?'+urllib.parse.urlencode({'keyword':title}))
        results.append({'external':ident or next(iter(candidates),title+'|'+author+'|'+date),'source':'NDL','title':title,'author':author,'date':date,'year':int(y[0]) if y else None,'url':url,'citations':None})
    return {'total':int(total or 0),'results':results}


def parse_jstage(raw):
    root=ET.fromstring(raw)
    ns={'a':'http://www.w3.org/2005/Atom','p':'http://prismstandard.org/namespaces/basic/2.0/','o':'http://a9.com/-/spec/opensearch/1.1/'}
    def t(node,path):
        el=node.find(path,ns)
        return ' '.join(' '.join(el.itertext()).split()) if el is not None else ''
    def lang(node,field):
        return t(node,'a:'+field+'/a:ja') or t(node,'a:'+field+'/a:en')
    if t(root,'a:result/a:status')!='0':
        raise ValueError('J-STAGE API: '+(t(root,'a:result/a:message') or 'status missing or nonzero'))
    total=int(t(root,'o:totalResults'))
    rows=[]
    for e in root.findall('a:entry',ns):
        names=[t(n,'.') for n in e.findall('a:author/a:ja/a:name',ns)]
        if not any(names): names=[t(n,'.') for n in e.findall('a:author/a:en/a:name',ns)]
        doi=t(e,'p:doi')
        url=lang(e,'article_link') or t(e,'a:id')
        if urllib.parse.urlsplit(url).hostname!='www.jstage.jst.go.jp':
            url='https://doi.org/'+doi if doi else ''
        date=t(e,'a:pubyear')
        rows.append({'external':doi or t(e,'a:id'),'source':'J-STAGE','title':lang(e,'article_title') or t(e,'a:title'),'authors':[n for n in names if n],'year':int(date) if re.fullmatch(r'\d{4}',date) else None,'date':date,'doi':doi,'url':url,'venue':lang(e,'material_title'),'volume':t(e,'p:volume'),'issue':t(e,'p:number'),'citations':None})
    return {'total':total,'results':rows}

def jstage(params):
    def first(k,default=''): return params.get(k,[default])[0]
    issn=first('issn').upper()
    if not re.fullmatch(r'\d{4}-\d{3}[\dX]',issn): raise ValueError('ISSNは XXXX-XXXX 形式で入力してください。')
    start=int(first('start','1')); f=int(first('from','2020')); t=int(first('to','2026'))
    if not 1<=start<=1000 or not 1800<=f<=t<=2100: raise ValueError('検索範囲が不正です。')
    query={'service':3,'issn':issn,'pubyearfrom':f,'pubyearto':t,'start':start,'count':min(50,1001-start),'sortflg':2}
    for k in ('affil','article','author'):
        if first(k): query[k]=first(k)[:150]
    url='https://api.jstage.jst.go.jp/searchapi/do?'+urllib.parse.urlencode(query)
    return parse_jstage(get(url))


def ndl_discover(params):
    def first(k,default=''): return params.get(k,[default])[0].strip()
    def quote(s): return '"'+s.replace('"',' ').replace('\\',' ')+'"'
    clauses=[]
    issn=first('issn').upper()
    if issn:
        if not re.fullmatch(r'\d{4}-\d{3}[\dX]',issn): raise ValueError('ISSNの形式を確認してください。')
        clauses.append('issn = '+quote(issn))
    for k,idx in [('title','title'),('author','creator'),('keyword','anywhere')]:
        if first(k): clauses.append(idx+' = '+quote(first(k)[:200]))
    if not clauses: raise ValueError('ISSN、タイトル、著者、キーワードのいずれかが必要です。')
    scope=first('scope','zassaku')
    if scope not in ('zassaku','zassaku-online','all'): raise ValueError('検索対象が不正です。')
    if scope!='all': clauses.append('dpid = '+quote(scope))
    start=int(first('start','1')); f=int(first('from','2020')); t=int(first('to','2026'))
    if not 1<=start<=1000 or not 1800<=f<=t<=2100: raise ValueError('検索範囲が不正です。')
    clauses.extend(['from = '+str(f),'until = '+str(t)])
    q={'operation':'searchRetrieve','version':'1.2','recordSchema':'dcndl','recordPacking':'xml','startRecord':start,'maximumRecords':min(50,1001-start),'query':' AND '.join(clauses)}
    return parse_ndl_discovery(get('https://ndlsearch.ndl.go.jp/api/sru?'+urllib.parse.urlencode(q)))

def parse_ndl_discovery(raw):
    root=ET.fromstring(raw)
    ns={'s':'http://www.loc.gov/zing/srw/','dc':'http://purl.org/dc/elements/1.1/','dct':'http://purl.org/dc/terms/','rdf':'http://www.w3.org/1999/02/22-rdf-syntax-ns#','dcndl':'http://ndl.go.jp/dcndl/terms/','foaf':'http://xmlns.com/foaf/0.1/','rdfs':'http://www.w3.org/2000/01/rdf-schema#'}
    diag=root.find('.//{http://www.loc.gov/zing/srw/diagnostic/}message')
    if diag is not None: raise ValueError('NDL SRU: '+str(diag.text))
    total=root.findtext('.//s:numberOfRecords',namespaces=ns)
    if total is None: raise ValueError('NDL SRU: numberOfRecords missing')
    def txt(e):
        return ' '.join(' '.join(e.itertext()).split()) if e is not None else ''
    def first(node,*paths):
        for path in paths:
            e=node.find(path,ns)
            if txt(e): return txt(e)
        return ''
    def author_names(node):
        names=[]
        for path in ('dc:creator','dct:creator'):
            for e in node.findall(path,ns):
                value=first(e,'.//foaf:name','.//rdfs:label') or txt(e)
                if value and value not in names: names.append(value)
        return names
    rows=[]
    for rec in root.findall('.//s:record',ns):
        data=rec.find('s:recordData',ns)
        if data is None: continue
        # Use the primary bibliographic resource, not the nested journal or parent record.
        nodes=[e for e in data.iter() if e.tag.endswith('BibliographicResource') and first(e,'dct:title','dc:title')]
        if not nodes: nodes=[e for e in data.iter() if first(e,'dct:title','dc:title')]
        if not nodes: continue
        n=nodes[0]
        title=first(n,'dct:title/rdf:Description/rdf:value','dct:title/rdf:Description/rdfs:label','dct:title','dc:title')
        date=first(n,'dct:issued','dc:date','dct:date')
        y=re.search(r'(?:18|19|20)\d{2}',date)
        doi=''
        for e in list(n.findall('dct:identifier',ns))+list(n.findall('dc:identifier',ns)):
            typ=e.get('{'+ns['rdf']+'}datatype','')
            value=txt(e)
            if typ.endswith('DOI') or value.startswith(('https://doi.org/','http://doi.org/')):
                m=re.search(r'10\.\d{4,9}/\S+',value,re.I)
                if m: doi=m[0];break
        ident=rec.findtext('s:recordIdentifier',default='',namespaces=ns) or n.get('{'+ns['rdf']+'}about','')
        uri=n.get('{'+ns['rdf']+'}about','')
        if not uri.startswith('https://ndlsearch.ndl.go.jp/books/'):
            uri='https://ndlsearch.ndl.go.jp/search?'+urllib.parse.urlencode({'keyword':title})
        venue=first(n,'dct:isPartOf/rdf:Description/dct:title','dct:isPartOf/rdf:Description/dc:title','dcndl:publicationName','dc:source')
        rows.append({'external':ident or uri,'source':'NDL','title':title,'authors':author_names(n),'year':int(y[0]) if y else None,'date':date,'doi':doi,'url':uri,'venue':venue,'citations':None})
    return {'total':int(total),'results':rows}

class Handler(BaseHTTPRequestHandler):
    def send(self,status,body,typ='application/json; charset=utf-8'):
        if not isinstance(body,bytes): body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type',typ); self.send_header('Content-Length',str(len(body))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Frame-Options','DENY'); self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        u=urllib.parse.urlsplit(self.path); params=urllib.parse.parse_qs(u.query)
        if u.path=='/healthz': return self.send(200,{'status':'ok'})
        if not authorized(self.headers.get('Authorization','')):
            self.send_response(401); self.send_header('WWW-Authenticate','Basic realm="Library Research Map", charset="UTF-8"'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length','0'); self.end_headers(); return
        is_api=u.path.startswith('/api/')
        if is_api and len(self.path)>8192: return self.send(414,{'error':'Request too long'})
        if is_api and (not take_request() or not SLOTS.acquire(blocking=False)):
            return self.send(429,{'error':'API request limit; retry later'})
        try:
            if u.path in ('/','/index.html'): return self.send(200,(ROOT/'index.html').read_bytes(),'text/html; charset=utf-8')
            if u.path=='/api/ndl': return self.send(200,ndl(params))
            if u.path=='/api/ndl/discover': return self.send(200,ndl_discover(params))
            if u.path=='/api/jstage': return self.send(200,jstage(params))
            if u.path.startswith('/api/openalex/'):
                endpoint=u.path.rsplit('/',1)[-1]
                if endpoint not in ('authors','works'): return self.send(404,{'error':'Unknown endpoint'})
                allowed={'search','filter','per_page','page','cursor','group_by','sort'}
                query={k:v[0] for k,v in params.items() if k in allowed}
                key=load_key() or self.headers.get('X-OpenAlex-Key','').strip()
                headers={'Authorization':'Bearer '+key} if key else {}
                return self.send(200,get('https://api.openalex.org/'+endpoint+'?'+urllib.parse.urlencode(query),headers))
            return self.send(404,{'error':'Not found'})
        except urllib.error.HTTPError as e: return self.send(e.code,{'error':'External API returned HTTP '+str(e.code)})
        except (ValueError,ET.ParseError) as e: return self.send(400,{'error':str(e)})
        except Exception as e: return self.send(502,{'error':'External connection failed: '+type(e).__name__})
        finally:
            if is_api: SLOTS.release()
    def log_message(self,format,*args): pass

if __name__=='__main__':
    if HOSTED and len(PASSWORD)<16: raise SystemExit('Hosted mode requires SITE_PASSWORD (16+ characters).')
    host='0.0.0.0' if HOSTED else '127.0.0.1'
    port=int(os.getenv('PORT','8765')) if HOSTED else 8765
    print(f'Library Research Map: {host}:{port}',flush=True)
    ThreadingHTTPServer((host,port),Handler).serve_forever()

"""Private, append-only NDL 雑誌記事索引 weekly import. No raw records in logs.
Manifest and MARC definitions: https://www.ndl.go.jp/data/sakuin/product
Newest first. Never apply a deletion or overwrite bibliographic evidence.
"""
import io
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

BASE = 'https://www.ndl.go.jp/file/data/sakuin/product/'
WEEKS = {47:6987, 46:15299, 45:14008, 44:10465, 43:17060,
         42:14302, 41:21495, 40:14093, 39:18592, 38:14906}
NS = '{http://www.loc.gov/MARC21/slim}'
TARGET = 100000

def parse(data, expected, archive):
    rows = []
    seen = set()
    deleted = 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        members = [m for m in z.infolist() if m.filename.lower().endswith('.xml')]
        if not members or sum(m.file_size for m in members) > 150_000_000:
            raise ValueError('Unexpected archive')
        for m in members:
            with z.open(m) as stream:
                for _, rec in ET.iterparse(stream, events=('end',)):
                    if rec.tag != NS+'record':
                        continue
                    ident = rec.findtext(NS+'controlfield[@tag="001"]', '').strip()
                    if not re.fullmatch('[0-9]{1,12}',ident) or ident in seen:
                        raise ValueError('Invalid or duplicate 001')
                    seen.add(ident)
                    leader = rec.findtext(NS+'leader','')
                    if len(leader)<6:
                        raise ValueError('Missing leader')
                    if leader[5]=='d':
                        deleted += 1
                        rec.clear()
                        continue
                    fields = {}
                    for f in rec.findall(NS+'datafield'):
                        for s in f.findall(NS+'subfield'):
                            v = (s.text or '').strip()
                            if v:
                                fields.setdefault(f.get('tag')+s.get('code'),[]).append(v)
                    def first(k):
                        return fields.get(k,[''])[0]
                    if not first('245a') or not first('773t'):
                        raise ValueError('Missing title or venue')
                    year = first('363i')
                    names = [' '.join(re.split(r'//|@@',n)).strip() for n in fields.get('720a',[])]
                    url = 'https://ndlsearch.ndl.go.jp/books/R000000004-I'+ident
                    rows.append(dict(external=url+'#material', url=url, source='NDL',
                        title=first('245a'), venue=first('773t'), issue=first('773g'),
                        volume=first('363a'), number=first('363b'), pages=first('300a'),
                        issn=first('022a'), authors=[n for n in names if n],
                        year=int(year) if re.fullmatch(r'(18|19|20)\d\d',year) else None,
                        doi=None, citations=None, archive=archive))
                    rec.clear()
    if len(seen)!=expected or not rows:
        raise ValueError('Official count mismatch or empty archive')
    print(archive, 'verified:',len(seen),'deletion notices skipped:',deleted,flush=True)
    return rows

def self_test():
    rec = ('<record><leader>00000n</leader><controlfield tag="001">012345678</controlfield>'
           '<datafield tag="245"><subfield code="a">試験</subfield></datafield>'
           '<datafield tag="363"><subfield code="i">2021</subfield></datafield>'
           '<datafield tag="720"><subfield code="a">甲//乙</subfield></datafield>'
           '<datafield tag="720"><subfield code="a">A@@B</subfield></datafield>'
           '<datafield tag="773"><subfield code="t">誌</subfield><subfield code="g">1(2)</subfield></datafield></record>')
    def fixture(body):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            z.writestr('a.xml','<collection xmlns="http://www.loc.gov/MARC21/slim">'+body+'</collection>')
        return buf.getvalue()
    result=parse(fixture(rec+rec.replace('00000n','00000d').replace('012345678','012345679')),2,'test')
    assert len(result)==1 and result[0]['external'].endswith('I012345678#material')
    assert result[0]['authors']==['甲 乙','A B'] and result[0]['year']==2021
    assert result[0]['issue']=='1(2)' and result[0]['citations'] is None
    for body in (rec+rec,rec,rec.replace('245','246')):
        try:
            parse(fixture(body),2,'test')
        except ValueError:
            continue
        raise AssertionError('Invalid input accepted')

# Insert author links exclusively for records created by this transaction.
INSERT = """
WITH new AS (
 INSERT INTO library_research_map.ndl_records(source_id,title,publication_year,venue,metadata)
 SELECT j->>'external', j->>'title', (j->>'year')::integer, j->>'venue', j
 FROM jsonb_array_elements(%s::jsonb) AS x(j)
 ON CONFLICT(source_id) DO NOTHING RETURNING source_id, metadata
), links AS (
 INSERT INTO library_research_map.ndl_authors(source_id,ordinal,name)
 SELECT source_id, pos::integer, name FROM new
 CROSS JOIN LATERAL jsonb_array_elements_text(metadata->'authors') WITH ORDINALITY AS a(name,pos)
 RETURNING 1
)
SELECT (SELECT count(*) FROM new), (SELECT count(*) FROM links)
"""
CHECK = "SELECT next_start FROM library_research_map.collection_checkpoints WHERE query_key=%s"
STATS = """SELECT count(*),count(*)-count(distinct source_id),
 (SELECT count(distinct name) FROM library_research_map.ndl_authors),
 pg_database_size(current_database()) FROM library_research_map.ndl_records"""

def run():
    import psycopg
    from psycopg.types.json import Jsonb
    def connect():
        return psycopg.connect(os.environ['LRM_DATABASE_URL'],connect_timeout=15,sslmode='require')
    fetched = 0
    for week, expected in WEEKS.items():
        archive = f'zasshikiji-2026-{week}.xml.zip'
        key = 'weekly:'+archive
        with connect() as db:
            if db.execute(CHECK,(key,)).fetchone()==(0,):
                print(archive,'already committed',flush=True)
                continue
            total,dup,_,size=db.execute(STATS).fetchone()
            if dup or size > 300_000_000:
                raise RuntimeError('Database guard')
            if total>=TARGET:
                break
        if fetched:
            time.sleep(30)
        print('Fetching',archive,flush=True)
        req=urllib.request.Request(BASE+archive,headers={'User-Agent':'LibraryResearchMap/0.2'})
        with urllib.request.urlopen(req,timeout=60) as r:
            data=r.read(8_000_001)
        fetched += 1
        if len(data)>8_000_000:
            raise ValueError('Archive too large')
        rows=parse(data,expected,archive)
        added=links=0
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(key,))
            if db.execute(CHECK,(key,)).fetchone()==(0,):
                continue
            for i in range(0,len(rows),500):
                a,b=db.execute(INSERT,(Jsonb(rows[i:i+500]),)).fetchone()
                added+=a
                links+=b
            db.execute("""INSERT INTO library_research_map.collection_checkpoints(query_key,next_start)
                          VALUES (%s,0)""",(key,))
        with connect() as db:
            stored,dups,names,size=db.execute(STATS).fetchone()
            if dups or stored<total+added or db.execute(CHECK,(key,)).fetchone()!=(0,):
                raise RuntimeError('Persistence verification failed')
        print(archive,'added:',added,'existing:',len(rows)-added,'links:',links,
              'stored:',stored,'duplicate IDs:',dups,'distinct names:',names,'db bytes:',size,flush=True)
        if stored>=TARGET:
            break

if __name__=='__main__':
    try:
        self_test()
        if sys.argv[1:]==['--import-weekly']:
            run()
    except urllib.error.HTTPError as e:
        print('HTTP status:',e.code,'Retry-After:',e.headers.get('Retry-After','unspecified'))
        sys.exit(75 if e.code==429 else 1)
    except Exception as e:
        print('Stopped:',type(e).__name__,'SQLSTATE:',getattr(e,'sqlstate',None),
              'line:',__import__('traceback').extract_tb(e.__traceback__)[-1].lineno)
        sys.exit(1)

"""One resumable NDL SRU batch into private Neon Postgres.
Requires psycopg 3 and LRM_DATABASE_URL in the environment.
Never print credentials, raw records or author candidates.
"""
import argparse
import json
import os
import urllib.error
import time
import psycopg
from psycopg.types.json import Jsonb
from server import ndl_discover

def discover_with_retry(params):
    for attempt in range(2):
        try:
            return ndl_discover(params)
        except urllib.error.HTTPError:
            raise
        except (TimeoutError, urllib.error.URLError) as e:
            if attempt == 1:
                raise
            print('Transient transport failure; retry in 30 seconds:', type(e).__name__, flush=True)
            time.sleep(30)

def main():
    p = argparse.ArgumentParser()
    q = p.add_mutually_exclusive_group(required=True)
    for field in ('author', 'issn', 'keyword', 'title'):
        q.add_argument('--'+field)
    p.add_argument('--year', type=int, required=True)
    p.add_argument('--scope', choices=['all','zassaku','zassaku-online'], default='all')
    a = p.parse_args()
    field = next(k for k in ('author','issn','keyword','title') if getattr(a,k))
    key = json.dumps([field,getattr(a,field),a.year,a.scope],ensure_ascii=False)
    print('Stage: database connection', flush=True)
    with psycopg.connect(os.environ['LRM_DATABASE_URL'], connect_timeout=15, sslmode='require') as db:
        print('Stage: database connected', flush=True)
        with db.cursor() as c:
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(key,))
            c.execute("SELECT next_start FROM library_research_map.collection_checkpoints WHERE query_key=%s",(key,))
            row = c.fetchone()
            start = row[0] if row else 1
            if start == 0:
                print('Query complete')
                return
            if start > 1000:
                raise ValueError('SRU window exhausted; refine query')
            try:
                print('Stage: NDL request', flush=True)
                result = discover_with_retry({field:[getattr(a,field)],'scope':[a.scope],'from':[str(a.year)],'to':[str(a.year)],'start':[str(start)]})
            except ValueError as e:
                msg = str(e)
                if msg.startswith('NDL SRU:'):
                    print('NDL diagnostic:', msg[:300].replace('\n',' '), flush=True)
                else:
                    print('NDL validation failed', flush=True)
                raise
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    print('Rate limited; stop. Retry-After:',e.headers.get('Retry-After','unspecified'))
                    raise SystemExit(75) from None
                raise
            print('Stage: NDL response parsed', flush=True)
            rows = result['results']
            expected = min(50,1001-start,max(0,result['total']-start+1))
            if len(rows) != expected or any(not r.get('external') or not r.get('title') or not isinstance(r.get('authors'),list) for r in rows):
                print('Invalid page: expected',expected,'parsed',len(rows), flush=True)
                raise ValueError('Incomplete page; checkpoint unchanged')
            print('Stage: database insert', flush=True)
            added = 0
            for r in rows:
                c.execute("""INSERT INTO library_research_map.ndl_records
                    (source_id,title,publication_year,doi,venue,metadata)
                    VALUES (%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(source_id) DO NOTHING""",
                    (r['external'],r['title'],r['year'],r['doi'].lower().strip() or None,r['venue'],Jsonb(r)))
                if c.rowcount:
                    added += 1
                    for i,name in enumerate(r['authors'],1):
                        c.execute("INSERT INTO library_research_map.ndl_authors VALUES (%s,%s,%s)",(r['external'],i,name))
            nxt = start+len(rows) if start+len(rows)<=result['total'] else 0
            c.execute("""INSERT INTO library_research_map.collection_checkpoints(query_key,next_start)
                VALUES (%s,%s) ON CONFLICT(query_key) DO UPDATE SET next_start=excluded.next_start,updated_at=now()""",(key,nxt))
            c.execute("SELECT count(*) FROM library_research_map.ndl_records")
            stored = c.fetchone()[0]
        db.commit()
    print('Fetched:',len(rows),'Added:',added,'Stored:',stored,'Next:',nxt)

if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print('Collection failed:',type(e).__name__)
        raise SystemExit(1) from None

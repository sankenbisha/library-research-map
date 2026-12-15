"""Private, resumable NDL collection using existing SRU client.
Run only on an approved persistent private volume; never publish the DB.
"""
import argparse, json, os, sqlite3, urllib.error
from pathlib import Path
from server import ndl_discover

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--author', required=True)
    p.add_argument('--year', required=True,type=int)
    p.add_argument('--scope', choices=['all','zassaku','zassaku-online'],default='all')
    a=p.parse_args()
    root=Path(os.environ['LRM_DATA_DIR']).resolve(strict=True)
    if not root.is_dir() or root.is_relative_to(Path(__file__).resolve().parent):
        raise ValueError('Use a private persistent directory outside the repository')
    os.umask(0o077)
    key=json.dumps([a.author,a.year,a.scope],ensure_ascii=False)
    with sqlite3.connect(root/'ndl_batches_v1.sqlite3',timeout=30) as db:
        db.execute('CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, body TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS checkpoints (query TEXT PRIMARY KEY, next_start INTEGER NOT NULL)')
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT next_start FROM checkpoints WHERE query=?',(key,)).fetchone()
        start=row[0] if row else 1
        if start==0:
            print('Query complete'); return
        if start>1000:
            raise ValueError('SRU window exhausted; refine query before continuing')
        try:
            result=ndl_discover({'author':[a.author],'scope':[a.scope],'from':[str(a.year)],'to':[str(a.year)],'start':[str(start)]})
        except urllib.error.HTTPError as e:
            if e.code==429:
                print('Rate limited; stop. Retry-After:',e.headers.get('Retry-After','unspecified'))
                raise SystemExit(75) from None
            raise
        rows=result['results']
        expected=min(50,1001-start,max(0,result['total']-start+1))
        if len(rows)!=expected or any(not r.get('external') or not r.get('title') for r in rows):
            raise ValueError('Incomplete or invalid page; checkpoint unchanged')
        before=db.execute('SELECT count(*) FROM records').fetchone()[0]
        for r in rows:
            db.execute('INSERT OR IGNORE INTO records VALUES (?,?)',(r['external'],json.dumps(r,ensure_ascii=False)))
        after=db.execute('SELECT count(*) FROM records').fetchone()[0]
        nxt=start+len(rows) if start+len(rows)<=result['total'] else 0
        db.execute('INSERT INTO checkpoints VALUES (?,?) ON CONFLICT(query) DO UPDATE SET next_start=excluded.next_start',(key,nxt))
        db.commit()
        print('Fetched:',len(rows),'Added:',after-before,'Stored:',after,'Next:',nxt)
if __name__=='__main__':
    main()

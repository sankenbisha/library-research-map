"""Local-only index. Input JSONL: ndl_id, year, title, doi (optional),
authors: [{name, authority_id (optional)}]. No network or public export.
Use a private working directory outside the repository.
"""
import argparse
import json
import sqlite3
import unicodedata
import hashlib
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS work(
 ndl_id TEXT PRIMARY KEY, year INTEGER NOT NULL, title TEXT NOT NULL, doi TEXT);
CREATE INDEX IF NOT EXISTS work_doi ON work(doi);
CREATE TABLE IF NOT EXISTS mention(
 ndl_id TEXT REFERENCES work(ndl_id), ordinal INTEGER, name TEXT NOT NULL,
 name_key TEXT NOT NULL, authority_id TEXT, PRIMARY KEY(ndl_id,ordinal));
CREATE INDEX IF NOT EXISTS mention_name ON mention(name_key);
CREATE INDEX IF NOT EXISTS mention_authority ON mention(authority_id);
CREATE TABLE IF NOT EXISTS evidence(
 ndl_id TEXT, ordinal INTEGER, source_url TEXT, institution TEXT,
 role TEXT, publication_year INTEGER, status TEXT DEFAULT 'pending',
 PRIMARY KEY(ndl_id,ordinal,source_url),
 FOREIGN KEY(ndl_id,ordinal) REFERENCES mention(ndl_id,ordinal));
CREATE TABLE IF NOT EXISTS checkpoint(digest TEXT PRIMARY KEY, line INTEGER);
"""
def ingest(db, source, batch=500):
    if batch < 1:
        raise ValueError("batch must be positive")
    db.executescript(SCHEMA)
    digest = hashlib.sha256()
    with open(source, 'rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            digest.update(chunk)
    key = digest.hexdigest()
    row = db.execute("SELECT line FROM checkpoint WHERE digest=?", (key,)).fetchone()
    start = row[0] if row else 0
    processed = 0
    with open(source, encoding='utf-8') as f:
        for n, line in enumerate(f, 1):
            if n <= start:
                continue
            r = json.loads(line)
            year = int(r['year'])
            if year >= 2010:
                ident = str(r['ndl_id']).strip()
                if not ident:
                    raise ValueError("empty NDL identifier")
                doi = (r.get('doi') or '').strip().lower().removeprefix('https://doi.org/') or None
                # Preserve previously indexed mentions and evidence; changed records need review.
                cur = db.execute("INSERT OR IGNORE INTO work VALUES(?,?,?,?)",
                                 (ident,year,r['title'],doi))
                if cur.rowcount:
                    for i,a in enumerate(r['authors']):
                        name = a['name'].strip()
                        if not name:
                            continue
                        normalized = ''.join(unicodedata.normalize('NFKC',name).casefold().split())
                        db.execute("INSERT INTO mention VALUES(?,?,?,?,?)",
                                   (ident,i,name,normalized,a.get('authority_id') or None))
                processed += 1
            db.execute("INSERT OR REPLACE INTO checkpoint VALUES(?,?)",(key,n))
            if n % batch == 0:
                db.commit()
        db.commit()
    return processed

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('database',type=Path)
    args=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    if args.database.resolve().is_relative_to(root):
        p.error("database must be outside repository")
    with sqlite3.connect(args.database) as db:
        print("processed eligible records:",ingest(db,args.source))
        for table in ('work','mention'):
            print(table,db.execute("SELECT count(*) FROM "+table).fetchone()[0])
        print("repeated name keys (not identified people):",db.execute(
            "SELECT count(*) FROM (SELECT name_key FROM mention GROUP BY name_key HAVING count(*)>1)").fetchone()[0])
if __name__=='__main__':
    main()

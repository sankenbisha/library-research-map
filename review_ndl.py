"""Read-only reconciliation for the private NDL database. Run python review_ndl.py.
Only aggregate statistics are printed. Names trigger human review, never attribution.
Re-run after either an NDL import or an update to docs/data/pilot-works.json.
"""
from collections import Counter
import json
from pathlib import Path
import os
import re
import sys
import unicodedata

SQL = """WITH works AS (
  SELECT w FROM jsonb_array_elements(%s::jsonb) w
), roster AS (
  SELECT DISTINCT regexp_replace(normalize(a->>'name',NFKC),'[[:space:]　]+','','g') nm
  FROM works CROSS JOIN LATERAL jsonb_array_elements(w->'authors') a
  WHERE btrim(a->>'name') <> ''
), hits AS (
  SELECT a.source_id, count(distinct r.nm) matched_names
  FROM library_research_map.ndl_authors a
  JOIN roster r ON regexp_replace(normalize(a.name,NFKC),'[[:space:]　]+','','g')=r.nm
  GROUP BY a.source_id
), identifiers AS (
  SELECT b.source_id
  FROM works JOIN library_research_map.ndl_records b
    ON b.source_id = 'https://ndlsearch.ndl.go.jp/books/R000000004-I' || (w->>'ndl_id') || '#material'
  WHERE coalesce(w->>'ndl_id','') ~ '^[0-9]+$'
  UNION
  SELECT b.source_id
  FROM works JOIN library_research_map.ndl_records b
    ON lower(btrim(b.doi)) = lower(btrim(w->>'doi'))
  WHERE coalesce(btrim(w->>'doi'),'') <> ''
), candidates AS (
  SELECT source_id FROM hits UNION SELECT source_id FROM identifiers
)
SELECT b.source_id,b.title,b.venue,b.publication_year,b.doi,coalesce(h.matched_names,0) AS matched_names
FROM candidates c JOIN library_research_map.ndl_records b USING(source_id)
LEFT JOIN hits h USING(source_id)
ORDER BY b.source_id"""


def norm(value):
    return ''.join(c for c in unicodedata.normalize('NFKC',value or '').casefold()
                   if c.isalnum())


def partition(works, rows):
    ids = {w['ndl_id'] for w in works if w.get('ndl_id')}
    dois = {w['doi'].lower().strip() for w in works if w.get('doi')}
    titles = {(norm(w['title']), w['year']) for w in works}
    buckets = Counter()
    for sid,title,venue,year,doi,matched in rows:
        ident = re.search(r'R000000004-I(\d+)(?:#material)?$',sid)
        if ident and ident[1] in ids or doi and doi.strip().lower() in dois:
            label = 'linked_identifier'
        elif (norm(title),year) in titles:
            label = 'review_title_year'
        elif matched > 1:
            label = 'review_multiple_names'
        elif re.search('図書館|リポジトリ|オープンアクセス|書誌|情報の科学と技術',
                       (venue or '')+' '+title):
            label = 'review_library_terms'
        else:
            label = 'review_name_only'
        buckets[label] += 1
    return dict(total=sum(buckets.values()), **buckets)


def check():
    w = [dict(ndl_id='001',doi='10.1111/example',title='ABC：題',year=2026)]
    rows = [('R000000004-I001#material','A','',None,None,0),
            ('b','B','',None,'10.1111/EXAMPLE',0),
            ('c','ＡＢＣ 題','',2026,None,1), ('d','D','',2025,None,2),
            ('e','E','図書館',2025,None,1), ('f','F','',2025,None,1)]
    assert partition(w,rows)==dict(total=6,linked_identifier=2,review_title_year=1,
        review_multiple_names=1,review_library_terms=1,review_name_only=1)


def main():
    check()
    if sys.argv[1:]==['--test']:
        print('Reconciliation tests passed')
        return
    import psycopg
    from psycopg.types.json import Jsonb
    path=Path(__file__).resolve().parent/'docs/data/pilot-works.json'
    works=json.loads(path.read_text(encoding='utf-8'))['records']
    with psycopg.connect(os.environ['LRM_DATABASE_URL'],sslmode='require',connect_timeout=15) as db:
        db.execute('SET TRANSACTION READ ONLY')
        db.execute("SET LOCAL statement_timeout = '45s'")
        rows=db.execute(SQL,(Jsonb(works),)).fetchall()
        print(json.dumps(partition(works,rows),sort_keys=True))


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print('Review failed:',type(exc).__name__,getattr(exc,'sqlstate',None))
        sys.exit(1)

  UNION
  SELECT b.source_id
  FROM works JOIN library_research_map.ndl_records b
    ON lower(btrim(b.doi)) = lower(btrim(w->>'doi'))
  WHERE coalesce(btrim(w->>'doi'),'') <> ''
), candidates AS (
  SELECT source_id FROM hits UNION SELECT source_id FROM identifiers
)
SELECT b.source_id,b.title,b.venue,b.publication_year,b.doi,coalesce(h.matched_names,0)
FROM candidates c JOIN library_research_map.ndl_records b USING(source_id)
LEFT JOIN hits h USING(source_id)
ORDER BY b.source_id"""


def norm(value):
    return ''.join(c for c in unicodedata.normalize('NFKC',value or '').casefold()
                   if c.isalnum())


def partition(works, rows):
    ids = {w['ndl_id'] for w in works if w.get('ndl_id')}
    dois = {w['doi'].lower().strip() for w in works if w.get('doi')}
    titles = {(norm(w['title']), w['year']) for w in works}
    buckets = Counter()
    for sid,title,venue,year,doi,matched in rows:
        ident = re.search(r'R000000004-I(\d+)(?:#material)?$',sid)
        if ident and ident[1] in ids or doi and doi.strip().lower() in dois:
            label = 'linked_identifier'
        elif (norm(title),year) in titles:
            label = 'review_title_year'
        elif matched > 1:
            label = 'review_multiple_names'
        elif re.search('図書館|リポジトリ|オープンアクセス|書誌|情報の科学と技術',
                       (venue or '')+' '+title):
            label = 'review_library_terms'
        else:
            label = 'review_name_only'
        buckets[label] += 1
    return dict(total=sum(buckets.values()), **buckets)


def check():
    w = [dict(ndl_id='001',doi='10.1111/example',title='ABC：題',year=2026)]
    rows = [('R000000004-I001#material','A','',None,None,1),
            ('b','B','',None,'10.1111/EXAMPLE',1),
            ('c','ＡＢＣ 題','',2026,None,1), ('d','D','',2025,None,2),
            ('e','E','図書館',2025,None,1), ('f','F','',2025,None,1)]
    assert partition(w,rows)==dict(total=6,linked_identifier=2,review_title_year=1,
        review_multiple_names=1,review_library_terms=1,review_name_only=1)


def main():
    check()
    if sys.argv[1:]==['--test']:
        print('Reconciliation tests passed')
        return
    import psycopg
    from psycopg.types.json import Jsonb
    path=Path(__file__).resolve().parent/'docs/data/pilot-works.json'
    works=json.loads(path.read_text(encoding='utf-8'))['records']
    with psycopg.connect(os.environ['LRM_DATABASE_URL'],sslmode='require',connect_timeout=15) as db:
        db.execute('SET TRANSACTION READ ONLY')
        db.execute("SET LOCAL statement_timeout = '45s'")
        rows=db.execute(SQL,(Jsonb(works),)).fetchall()
        print(json.dumps(partition(works,rows),sort_keys=True))


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print('Review failed:',type(exc).__name__,getattr(exc,'sqlstate',None))
        sys.exit(1)

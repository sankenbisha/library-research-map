#!/usr/bin/env python3
"""Bounded, explicitly initiated NDL collection. No service or database required."""
import argparse, datetime, json, os, time
from pathlib import Path
from server import ndl_discover, get
import urllib.parse
import urllib.error

def read_data(path):
    if not path.exists(): return {'version':1,'records':[],'runs':[]}
    return json.loads(path.read_text(encoding='utf-8'))

def doi_key(value):
    s=str(value or '').strip().lower()
    for prefix in ('https://doi.org/','http://doi.org/','https://dx.doi.org/'):
        if s.startswith(prefix): return s[len(prefix):]
    return s

def enrich(rows,key):
    dois=sorted({doi_key(w.get('doi')) for w in rows if doi_key(w.get('doi'))})
    if not key or not dois: return
    for i in range(0,len(dois),20):
        batch=dois[i:i+20]
        q=urllib.parse.urlencode({'filter':'doi:'+'|'.join('https://doi.org/'+d for d in batch),'per_page':100})
        raw=get('https://api.openalex.org/works?'+q,{'Authorization':'Bearer '+key})
        matches={doi_key(w.get('doi')):w for w in json.loads(raw).get('results',[])}
        for w in rows:
            d=doi_key(w.get('doi'))
            if d not in batch: continue
            hit=matches.get(d)
            w.update({'openalex_status':'doi_match' if hit else 'doi_not_found','openalex_id':hit.get('id') if hit else None,'citations':hit.get('cited_by_count') if hit else None,'citation_checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat()})
        if i+20<len(dois): time.sleep(1.5)

def collect(args):
    path=Path(args.output)
    data=read_data(path)
    params={'issn':[args.issn],'scope':[args.scope],'from':[str(args.year)],'to':[str(args.year)],'start':[str(args.start)]}
    try:
        response=ndl_discover(params)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            retry=exc.headers.get('Retry-After','not provided') if exc.headers else 'not provided'
            print('NDL returned 429; collection stopped without retry. Retry-After:',retry)
            raise SystemExit(75) from None
        raise
    rows=response['results']
    if response['total'] and not rows: raise ValueError('NDL returned a positive count but no parseable records; inspect parser or start position.')
    if any(not w.get('external') or not w.get('title') for w in rows): raise ValueError('Missing identifier or title; no write performed.')
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    existing={w['external']:w for w in data['records']}
    for w in rows:
        old=existing.get(w['external'],{})
        for field in ('openalex_status','openalex_id','citations','citation_checked_at'):
            if field in old: w[field]=old[field]
        w['first_collected_at']=old.get('first_collected_at',now)
        w['last_collected_at']=now
        w['collection_scope']=args.scope
        w['metadata_provider']='National Diet Library'
        w['metadata_license']='https://creativecommons.org/licenses/by/4.0/'
        w['metadata_source']='https://ndlsearch.ndl.go.jp/help/api/provider'
        w['query_issn']=args.issn
        existing[w['external']]=w
    # An unavailable OpenAlex API must not discard the NDL collection.
    try: enrich(rows,os.getenv('OPENALEX_API_KEY',''))
    except Exception as e: print('Optional citation enrichment incomplete:',type(e).__name__)
    data['records']=list(existing.values())
    data['runs'].append({'at':now,'issn':args.issn,'scope':args.scope,'year':args.year,'start':args.start,'returned':len(rows),'total':response['total']})
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(path)
    print('NDL records returned:',len(rows),'query total:',response['total'],'stored:',len(existing))

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--issn',required=True)
    ap.add_argument('--scope',choices=['zassaku','zassaku-online'],default='zassaku')
    ap.add_argument('--year',type=int,required=True)
    ap.add_argument('--start',type=int,default=1)
    ap.add_argument('--output',default='research-data/ndl.json')
    collect(ap.parse_args())

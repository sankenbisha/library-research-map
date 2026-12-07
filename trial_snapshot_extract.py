#!/usr/bin/env python3
"""Bounded validation of the new snapshot parser against three real shards."""
import re, tempfile, time, json, urllib.error
from pathlib import Path
from inspect_ndl_snapshot import fetch, MANIFEST, BASE, URL
from extract_ndl_snapshot import extract
def main():
    try:
        urls=[s.strip() for s in fetch(MANIFEST,10_000_000).decode('utf-8-sig').splitlines() if re.fullmatch(re.escape(BASE)+r'dcndl_all_\d{8}_[0-9a-f-]+\.gz',s.strip())]
        if URL not in urls:raise ValueError('Sample snapshot has changed')
        idx=urls.index(URL)
        selected=urls[idx:idx+3]
        with tempfile.TemporaryDirectory() as tmp:
            paths=[]
            for i,url in enumerate(selected):
                if i:time.sleep(3)
                p=Path(tmp)/url.rsplit('/',1)[1]
                p.write_bytes(fetch(url,40_000_000));paths.append(p)
            d=extract(paths)
        d['source_urls']=selected
        Path('snapshot-extracted.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print('Files:',len(selected),'Counts:',d['counts'],'Journal counts:',d['journal_counts'],'Candidates:',len(d['records']))
        print('Top observed NDL journal titles:',d['top_observed_journals'])
    except urllib.error.HTTPError as e:
        if e.code==429:raise SystemExit('NDL returned 429; stopping without retry') from None
        raise
if __name__=='__main__':main()

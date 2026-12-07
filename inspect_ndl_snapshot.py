#!/usr/bin/env python3
"""Inspect one official monthly snapshot shard; do not harvest thousands of files."""
import argparse, collections, gzip, json, re, urllib.request, urllib.error, tempfile
from pathlib import Path
import xml.etree.ElementTree as ET
from collect_ndl_weekly import JOURNALS
MANIFEST='https://ndlsearch.ndl.go.jp/files/oaipmhAllData/xmlList.txt'
URL='https://ndlsearch.ndl.go.jp/files/oaipmhAllData/dcndl_all_20261205_4b8b12e3-14bf-40fc-a4da-152d99971b00.gz'
BASE='https://ndlsearch.ndl.go.jp/files/oaipmhAllData/'
OAI='{http://www.openarchives.org/OAI/2.0/}'
def fetch(url,limit):
    req=urllib.request.Request(url,headers={'User-Agent':'LibraryResearchMap/1.0 (research metadata snapshot sample)'})
    with urllib.request.urlopen(req,timeout=60) as r:
        if not r.geturl().startswith(BASE):raise ValueError('Unexpected download location')
        b=r.read(limit+1)
    if len(b)>limit:raise ValueError('Download exceeded sample size cap')
    return b
def local(tag):return tag.rsplit('}',1)[-1]
def inspect(path):
    counts=collections.Counter(); tags=collections.Counter(); n=0; deleted=0; candidates=0
    with gzip.open(path,'rb') as f:
        for event,r in ET.iterparse(f,events=('end',)):
            if r.tag!=OAI+'record':continue
            n+=1
            hdr=r.find(OAI+'header')
            if hdr is None:r.clear();continue
            sets={e.text for e in hdr.findall(OAI+'setSpec') if e.text}
            counts.update(sets)
            if hdr.get('status')=='deleted':deleted+=1
            elif sets.intersection({'zassaku','zassaku-online'}):
                meta=r.find(OAI+'metadata')
                if meta is not None:
                    tags.update({local(e.tag) for e in meta.iter()})
                    text={str(e.text or '').strip() for e in meta.iter()}
                    if text.intersection(JOURNALS) or text.intersection(JOURNALS.values()):candidates+=1
            r.clear()
    if not n:raise ValueError('No OAI-PMH records parsed')
    return {'records':n,'deleted':deleted,'setSpec_counts':dict(counts),'zassaku_metadata_tags':dict(tags),'possible_target_records':candidates}
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--local-gz',type=Path);args=ap.parse_args()
    try:
        if args.local_gz:
            result=inspect(args.local_gz)
        else:
            lines=fetch(MANIFEST,10_000_000).decode('utf-8-sig').splitlines()
            urls=[s.strip() for s in lines if re.fullmatch(re.escape(BASE)+r'dcndl_all_\d{8}_[0-9a-f-]+\.gz',s.strip())]
            if URL not in urls:raise ValueError('Selected snapshot shard is no longer listed')
            print('Manifest entries:',len(urls))
            with tempfile.TemporaryDirectory() as t:
                p=Path(t)/'sample.gz';p.write_bytes(fetch(URL,40_000_000))
                result=inspect(p)
                result['compressed_bytes']=p.stat().st_size
            result['manifest_entries']=len(urls)
            result['source_url']=URL
        print(json.dumps(result,ensure_ascii=False))
        Path('snapshot-inspection.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    except urllib.error.HTTPError as e:
        if e.code==429:raise SystemExit('NDL returned 429; stopping without retry') from None
        raise
if __name__=='__main__':main()

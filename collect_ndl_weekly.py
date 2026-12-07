#!/usr/bin/env python3
"""One-shot extraction from official NDL weekly MARCXML ZIP. No SRU calls."""
import argparse, datetime, io, json, re, unicodedata, urllib.request, urllib.error, zipfile
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET

NS='{http://www.loc.gov/MARC21/slim}'
SOURCE='https://www.ndl.go.jp/file/data/sakuin/product/zasshikiji-2026-44.xml.zip'
PROVIDER='国立国会図書館雑誌記事索引'
JOURNALS={
 '0386-0507':'大学図書館研究',
 '0913-3801':'情報の科学と技術',
 '1344-8668':'日本図書館情報学会誌',
 '0445-2429':'医学図書館',
 '0040-9669':'図書館界',
 '0385-4000':'図書館雑誌',
}
def norm(s):
    return unicodedata.normalize('NFKC',s).strip()
def vals(r,tag,code):
    return [norm(e.text or '') for f in r.findall(NS+'datafield') if f.get('tag')==tag for e in f.findall(NS+'subfield') if e.get('code')==code and e.text]
def one(r,tag,code):
    return next(iter(vals(r,tag,code)),'')
def control(r,tag):
    return next((e.text or '' for e in r.findall(NS+'controlfield') if e.get('tag')==tag),'')
def parse_record(r):
    ident=control(r,'001').strip()
    leader=r.findtext(NS+'leader',default='')
    if len(leader)>5 and leader[5]=='d':
        return None
    issns=vals(r,'022','a')+vals(r,'773','x')
    venue=one(r,'773','t')
    # Exact title or title with statement of responsibility, not arbitrary substring.
    match=next((JOURNALS[x] for x in issns if x in JOURNALS),None)
    if not match:
        title=re.split(r'\s*[:=/／：＝]\s*',norm(venue),maxsplit=1)[0].strip()
        match=next((v for v in JOURNALS.values() if norm(v)==title),None)
    if not match:return None
    title=one(r,'245','a')
    if not ident or not title:return None
    rawyear=one(r,'363','i')
    year=re.search(r'(?:18|19|20)\d{2}',rawyear)
    return {'marc_id':ident,'title':title,'authors':vals(r,'720','a'),'year':int(year[0]) if year else None,'venue':venue or match,'matched_journal':match,'issns':issns,'volume':one(r,'363','a'),'issue':one(r,'363','b'),'serial_number':one(r,'363','g'),'pages':one(r,'300','a'),'publication_statement':one(r,'773','g'),'parent_id':one(r,'773','w'),'article_type':vals(r,'500','a'),'modified':control(r,'005'),'affiliation_status':'unverified','citations':None,'url':'https://ndlsearch.ndl.go.jp/search?'+__import__('urllib.parse',fromlist=['urlencode']).urlencode({'keyword':title})}
def extract(raw):
    rows={}; scanned=0; deletes=0
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members=[f for f in z.infolist() if f.filename.lower().endswith('.xml') and not f.is_dir()]
        if not members:raise ValueError('ZIP has no XML members')
        if sum(f.file_size for f in members)>250_000_000:raise ValueError('Expanded sample too large')
        for f in members:
            with z.open(f) as stream:
                for event,r in ET.iterparse(stream,events=('end',)):
                    if r.tag!=NS+'record':continue
                    scanned+=1
                    leader=r.findtext(NS+'leader',default='')
                    if len(leader)>5 and leader[5]=='d':deletes+=1
                    w=parse_record(r)
                    if w:rows[w['marc_id']]=w
                    r.clear()
    if not scanned:raise ValueError('No MARC21 records parsed')
    return {'scanned':scanned,'deleted_skipped':deletes,'records':sorted(rows.values(),key=lambda w:(w['matched_journal'],w['marc_id']))}
def download():
    req=urllib.request.Request(SOURCE,headers={'User-Agent':'LibraryResearchMap/1.0 (research metadata; one published weekly file)'})
    with urllib.request.urlopen(req,timeout=60) as r:
        raw=r.read(25_000_001)
    if len(raw)>25_000_000:raise ValueError('Compressed sample too large')
    return raw
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--local-zip',type=Path)
    ap.add_argument('--output',type=Path,default=Path('weekly-result.json'))
    args=ap.parse_args()
    try:raw=args.local_zip.read_bytes() if args.local_zip else download()
    except urllib.error.HTTPError as e:
        if e.code==429:raise SystemExit('NDL download returned 429; stop without retry') from None
        raise
    result=extract(raw)
    result.update({'version':1,'source':PROVIDER,'provider':'国立国会図書館','license':'https://creativecommons.org/licenses/by/4.0/','source_url':SOURCE,'source_date':'2026-11-25','collected_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'週次MARCXML一ファイル。作成・更新日ベース、全件ではない。','journal_targets':JOURNALS})
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Scanned:',result['scanned'],'Matched:',len(result['records']),'Deleted skipped:',result['deleted_skipped'])
    print('By journal:',dict(Counter(w['matched_journal'] for w in result['records'])))
if __name__=='__main__':main()

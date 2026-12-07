#!/usr/bin/env python3
"""Extract NDL-indexed articles from local official OAI-PMH snapshot shards.
No network by default. A separate bounded trial uses the documented sample.
"""
import argparse, gzip, json, re, unicodedata
from pathlib import Path
import xml.etree.ElementTree as ET
from collections import Counter
from urllib.parse import urlencode
from collect_ndl_weekly import JOURNALS
NS={'o':'http://www.openarchives.org/OAI/2.0/','n':'http://ndl.go.jp/dcndl/terms/','d':'http://purl.org/dc/terms/','dc':'http://purl.org/dc/elements/1.1/','r':'http://www.w3.org/1999/02/22-rdf-syntax-ns#','f':'http://xmlns.com/foaf/0.1/','s':'http://www.w3.org/2000/01/rdf-schema#'}
SCOPES={'zassaku','zassaku-online'}
R= '{'+NS['r']+'}'
def text(e):
    if e is None:return ''
    value=e.find('.//r:value',NS)
    return (value.text or '').strip() if value is not None else (e.text or '').strip()
def first(e,*paths):
    for p in paths:
        v=text(e.find(p,NS))
        if v:return v
    return ''
def norm(s):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',s)).casefold()
def journal_match(s):
    k=norm(s)
    return next((v for v in JOURNALS.values() if k==norm(v) or k.startswith(norm(v)+':') or k.startswith(norm(v)+'/')),None)
def parse_record(rec):
    hdr=rec.find('o:header',NS)
    if hdr is None or hdr.get('status')=='deleted':return []
    sets={e.text for e in hdr.findall('o:setSpec',NS)} & SCOPES
    if not sets:return []
    out=[]
    for bib in rec.findall('.//n:BibResource',NS):
        uri=bib.get(R+'about','')
        # Never publish metadata from other providers coalesced into the same record.
        m=re.search(r'/books/(R000000004-I[0-9]+)(?:[-#/?]|$)',uri)
        if not m:continue
        ident=m[1]
        venue=first(bib,'n:publicationName')
        if not journal_match(venue):continue
        title=first(bib,'d:title','dc:title')
        if not title:continue
        authors=[]
        for a in bib.findall('d:creator',NS)+bib.findall('dc:creator',NS):
            value=first(a,'.//f:name') or text(a)
            if value and value not in authors:authors.append(value)
        date=first(bib,'d:issued','d:date')
        y=re.search(r'(?:18|19|20)\d{2}',date)
        doi=None
        for a in bib.findall('d:identifier',NS):
            v=text(a)
            if re.search(r'DOI$',a.get(R+'datatype',''),re.I) and re.fullmatch(r'10\.\d{4,9}/\S+',v):doi=v
        pub=bib.find('n:publicationName/r:Description',NS)
        if pub is None:pub=bib
        out.append({'id':ident,'title':title,'authors':authors,'year':int(y[0]) if y else None,'venue':venue,'volume':first(pub,'n:publicationVolume'),'issue':first(pub,'n:number'),'serial_number':first(pub,'n:issue'),'pages':first(pub,'n:pageRange'),'doi':doi,'url':'https://ndlsearch.ndl.go.jp/books/'+ident,'source':'国立国会図書館雑誌記事索引','affiliation_status':'unverified','citations':None,'source_sets':sorted(sets)})
    return out
def extract(paths):
    rows={}; counts=Counter(); scopes=Counter(); observed=Counter()
    for path in paths:
        with gzip.open(path,'rb') as f:
            for _,rec in ET.iterparse(f,events=('end',)):
                if rec.tag!='{'+NS['o']+'}record':continue
                counts['scanned']+=1
                hdr=rec.find('o:header',NS)
                if hdr is not None:
                    sets={e.text for e in hdr.findall('o:setSpec',NS)} & SCOPES
                    if sets:
                        scopes.update(sets)
                        counts['zassaku_records']+=1
                        for bib in rec.findall('.//n:BibResource',NS):
                            if 'R000000004-' in bib.get(R+'about',''):
                                counts['ndl_bib_resources']+=1
                                venue=first(bib,'n:publicationName')
                                if venue:observed[venue]+=1
                        for w in parse_record(rec):rows[w['id']]=w
                rec.clear()
    if not counts['scanned']:raise ValueError('No OAI-PMH records')
    return {'version':1,'source':'国立国会図書館雑誌記事索引','license':'https://creativecommons.org/licenses/by/4.0/','counts':dict(counts),'scope_counts':dict(scopes),'files':[p.name for p in paths],'journal_counts':dict(Counter(w['venue'] for w in rows.values())),'top_observed_journals':observed.most_common(10),'records':sorted(rows.values(),key=lambda w:w['id'])}
def main():
    ap=argparse.ArgumentParser();ap.add_argument('files',nargs='+',type=Path);ap.add_argument('--output',type=Path,default=Path('snapshot-extracted.json'));a=ap.parse_args()
    d=extract(a.files);a.output.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Extracted',len(d['records']),'unique candidates; counters:',d['counts'],'journal counts:',d['journal_counts'])
if __name__=='__main__':main()

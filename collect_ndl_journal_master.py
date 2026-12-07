#!/usr/bin/env python3
"""Build a local journal discovery master from the official NDL TSV."""
import csv, io, json, re, unicodedata, urllib.request, urllib.error
from pathlib import Path
from collect_ndl_weekly import JOURNALS
URL='https://www.ndl.go.jp/file/data/sakuin/sakuin_index/sairokushi_202610.tsv'
FIELDS=['bib_id','publication_status','issn','classification','call_number','title','title_reading','publisher','frequency','coverage','index_status','journal_type']
def parse(raw):
    for encoding in ('utf-8-sig','cp932','utf-16'):
        try:
            s=raw.decode(encoding)
            if '\t' in s:break
        except UnicodeError:continue
    else:raise ValueError('Unknown TSV encoding')
    rows=list(csv.reader(io.StringIO(s),delimiter='\t'))
    rows=[r for r in rows if any(r)]
    if rows and '書誌' in rows[0][0]:rows.pop(0)
    if not rows or any(len(r)!=12 for r in rows):raise ValueError('Unexpected TSV column count')
    data=[dict(zip(FIELDS,r)) for r in rows]
    if not all(re.fullmatch(r'[cdu]',r['publication_status']) for r in data):raise ValueError('Unexpected publication status column')
    return data
def canonical(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC',s)).casefold()
def select(data):
    result=[]
    for r in data:
        title=unicodedata.normalize('NFKC',r['title'])
        issns=re.findall(r'\d{4}-?\d{3}[\dXx]',unicodedata.normalize('NFKC',r['issn']))
        issns={v[:4]+'-'+v[-4:].upper() for v in issns}
        main=re.split(r'\s*[:=/／：＝]\s*',title,maxsplit=1)[0]
        exact=bool(issns.intersection(JOURNALS)) or any(canonical(main)==canonical(v) for v in JOURNALS.values())
        if exact or re.search(r'図書館|図書情報|図書館情報',title):
            result.append(dict(r,selection='core' if exact else 'title_candidate'))
    return result
def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--local',type=Path);a=p.parse_args()
    try:
        if a.local:raw=a.local.read_bytes()
        else:
            with urllib.request.urlopen(urllib.request.Request(URL,headers={'User-Agent':'LibraryResearchMap/1.0 (single official journal list)'}),timeout=60) as f:raw=f.read(15000001)
    except urllib.error.HTTPError as e:
        if e.code==429:raise SystemExit('NDL throttled; stop without retry') from None
        raise
    if len(raw)>15000000:raise ValueError('TSV exceeds size cap')
    data=parse(raw); selected=select(data)
    print('Journal rows:',len(data),'Selected:',len(selected),'Core:',sum(r['selection']=='core' for r in selected))
    for r in selected:
        if r['selection']=='core' or any(canonical(v) in canonical(r['title']) for v in JOURNALS.values()):print(r['bib_id'],r['issn'],r['title'],r['coverage'])
    Path('journal-master.json').write_text(json.dumps({'source':URL,'total':len(data),'records':selected},ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()

#!/usr/bin/env python3
"""Generate an offline research dashboard; no API calls, cookies or secrets."""
import html,json
from pathlib import Path
p=Path('research-data/ndl.json')
d=json.loads(p.read_text(encoding='utf-8')) if p.exists() else {'records':[],'runs':[]}
def e(v): return html.escape(str(v if v is not None else '—'),quote=True)
from collections import Counter
counts=Counter(a for w in d['records'] for a in set(w.get('authors',[])))
rows=[]
for w in sorted(d['records'],key=lambda x:(-(x.get('year') or 0),x.get('title',''))):
    url=w.get('url','')
    title=e(w.get('title'))
    if url.startswith('https://ndlsearch.ndl.go.jp/'): title='<a href="'+e(url)+'">'+title+'</a>'
    rows.append('<tr><td>'+title+'</td><td>'+e(' / '.join(w.get('authors',[])))+'</td><td>'+e(w.get('year'))+'</td><td>'+e(w.get('venue'))+'</td><td>'+e(w.get('openalex_status','未照合'))+'</td><td>'+e(w.get('citations'))+'</td></tr>')
authors=''.join('<tr><td>'+e(a)+'</td><td>'+str(n)+'</td></tr>' for a,n in counts.most_common())
history=''.join('<tr><td>'+e(r.get('at'))+'</td><td>'+e(r.get('issn'))+'</td><td>'+e(r.get('scope'))+'</td><td>'+e(r.get('year'))+'</td><td>'+e(r.get('start'))+'</td><td>'+e(r.get('returned'))+' / '+e(r.get('total'))+'</td></tr>' for r in reversed(d['runs']))
page='''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Library Research Map | NDL収集版</title><style>body{font-family:system-ui,sans-serif;margin:24px;color:#233247;background:#f6f8fa}main{max-width:1120px;margin:auto}section{background:white;border:1px solid #dce3eb;border-radius:12px;padding:18px;margin:16px 0;overflow:auto}table{border-collapse:collapse;width:100%;font-size:14px}td,th{text-align:left;padding:9px;border-bottom:1px solid #e4e9ef;vertical-align:top}th{background:#edf3f7}a{color:#195986}input{font:inherit;padding:9px;width:min(90%,440px)}small{color:#536579}</style></head><body><main><h1>Library Research Map</h1><p>NDLサーチ起点・収集データ閲覧版</p>'''
page+='<section><h2>収集レコード '+str(len(rows))+'件</h2><p>著者表記 '+str(len(counts))+'種（未同定）。大学図書館員の研究業績としての確認はまだ行っていません。</p><p>DOI照合済み '+str(sum(w.get('openalex_status') in ('doi_match','doi_not_found') for w in d['records']))+'件。被引用数不明はゼロとしません。</p><p>出典：<a href="https://ndlsearch.ndl.go.jp/help/api">国立国会図書館サーチ</a>／OpenAlex。収集範囲は履歴参照。</p></section>'
page+='<section><h2>文献</h2><input id="q" placeholder="タイトル・著者・掲載誌で絞り込み"><table id="records"><thead><tr><th>タイトル</th><th>著者</th><th>年</th><th>掲載誌</th><th>OpenAlex</th><th>被引用数</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table></section>'
page+='<section><h2>著者表記の集計</h2><p>同名異人・表記揺れを含むため人数ではありません。</p><table><thead><tr><th>著者表記</th><th>文献レコード数</th></tr></thead><tbody>'+authors+'</tbody></table></section>'
page+='<section><h2>収集履歴</h2><table><thead><tr><th>日時</th><th>ISSN</th><th>対象</th><th>年</th><th>開始位置</th><th>取得数／検索総数</th></tr></thead><tbody>'+history+'</tbody></table></section>'
page+='''</main><script>document.getElementById("q").addEventListener("input",e=>{const q=e.target.value.normalize("NFKC").toLowerCase();for(const r of document.querySelectorAll("#records tbody tr"))r.hidden=!r.textContent.normalize("NFKC").toLowerCase().includes(q)})</script></body></html>'''
out=Path('offline-report/index.html')
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(page,encoding='utf-8')
print('Offline report generated:',out)

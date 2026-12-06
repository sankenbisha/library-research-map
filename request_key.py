#!/usr/bin/env python3
"""Run locally to request a new agent key. Existing keys are never revoked here."""
import json, urllib.request, urllib.error, uuid, os
from pathlib import Path
p=Path(__file__).resolve().parent/'.env'
if p.exists(): raise SystemExit('.env already exists. Back it up before requesting a replacement key.')
email=input('OpenAlexに登録するメールアドレス: ').strip()
if '@' not in email: raise SystemExit('メールアドレスを確認してください。')
req=urllib.request.Request('https://api.openalex.org/api-keys',data=json.dumps({'email':email,'agent':'Library Research Map'}).encode(),headers={'Content-Type':'application/json','Idempotency-Key':str(uuid.uuid4())},method='POST')
try:
    with urllib.request.urlopen(req,timeout=30) as r: result=json.load(r)
except urllib.error.HTTPError as e:
    raise SystemExit(f'発行できませんでした (HTTP {e.code})。既存エージェントキーがある場合は https://openalex.org/settings/api で確認してください。')
key=result.get('api_key')
if not key: raise SystemExit('キーが返りませんでした。')
fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as f: f.write('OPENALEX_API_KEY='+key+'\n')
print('キーを .env に保存しました。OpenAlexからの認証メールを開いて有効化してください。')

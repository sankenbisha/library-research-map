#!/usr/bin/env python3
"""Check all fetched Git history. Never print candidate secret values."""
import re, subprocess
def git(*args):
    return subprocess.check_output(['git',*args])
paths=git('log','--all','--format=','--name-only','--diff-filter=ACMR').decode('utf-8','replace').splitlines()
bad=sorted({p for p in paths if re.search(r'(^|/)\.env(?:\.|$)',p) and not p.endswith('.env.example')})
patterns={
 'credential URL':re.compile(rb'postgres(?:ql)?://[^/\s"\'<>]+:[^@\s"\'<>]+@',re.I),
 'token prefix':re.compile(rb'(?:ghp_|github_pat_|sk-proj-|sk-live-|sk-ant-)[A-Za-z0-9_-]{20,}'),
 'literal secret assignment':re.compile(rb'''(?m)^\+?\s*(?:OPENALEX_API_KEY|SITE_PASSWORD|DATABASE_URL|API_KEY|ACCESS_TOKEN)\s*[:=]\s*["']?([A-Za-z0-9_-]{16,})["']?\s*$''',re.I),
 'private key':re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
}
objects=git('rev-list','--objects','--all').splitlines()
hits=set();checked=set()
for line in objects:
    parts=line.split(b' ',1)
    if len(parts)!=2:continue
    sha,path=parts
    if sha in checked:continue
    checked.add(sha)
    if git('cat-file','-t',sha.decode()).strip()!=b'blob':continue
    size=int(git('cat-file','-s',sha.decode()))
    if size>10_000_000:
        hits.add(('large blob not scanned',path.decode('utf-8','replace')));continue
    data=git('cat-file','blob',sha.decode())
    # This scanner's own regex literals are not secrets.
    if path==b'audit_git_secrets.py':continue
    # Ignore only the exact existing negative-test fixture on the reserved domain.
    # Other credential URLs in the same file are still scanned.
    if path==b'tests/test_server.py':
        data=data.replace("postgresql://user:secret@example.com/db".encode('utf-8'),b'[reserved-domain test fixture]')
    for label,pattern in patterns.items():
        if pattern.search(data):hits.add((label,path.decode('utf-8','replace')))
print('Commits:',len(git('rev-list','--all').splitlines()))
print('Objects with paths checked:',len(checked))
print('Tracked environment files:',len(bad))
print('Heuristic findings:',len(hits))
for p in bad:print('Environment-file path:',p)
for kind,p in sorted(hits):print('Review:',kind,p)
if bad or hits:raise SystemExit(1)

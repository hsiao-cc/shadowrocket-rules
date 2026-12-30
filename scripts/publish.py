"""Build classical text rules from public inputs only. No client policies or credentials."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
import time
from urllib.error import HTTPError
import hashlib
import json
from pathlib import Path
import re
import shutil
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SOURCES = json.loads((ROOT/'sources/public/public.json').read_text())
LIVE = ROOT/'published'
PERSONAL = 'AppleIntelligence Claude Cursor Grok Muse OpenAI PlayStation Meta X Direct Proxy'.split()
OPTIONAL = {'Direct', 'Proxy'}
ASN = {'Meta': {'32934'}, 'PlayStation': {'33353','25562'}, 'Claude': {'399358'}}
LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
PROTECTED = {'co.uk','com.cn','com.tw','com.hk','co.jp','github.io','cloudfront.net',
             'amazonaws.com','cloudflare.com','googleapis.com','pages.dev','azurewebsites.net'}
# These reviewed suffixes belong in Google, which all three clients check before GFW.
GOOGLE_GFW_DUPLICATES = {'DOMAIN-SUFFIX,gle', 'DOMAIN-SUFFIX,goog', 'DOMAIN-SUFFIX,google'}
# The upstream .list omits the numbered regexp in v2fly/domain-list-community#4537.
# Pin only reviewed GitHub Actions accounts, never a shared Azure suffix.
# https://github.blog/changelog/2026-10-22-meta-api-endpoints-updated-for-actions-blob-storage/
ACTIONS_BLOBS = frozenset(
    f'DOMAIN,productionresultssa{i}.blob.core.windows.net'
    for numbers in (range(20), range(30, 50), range(100, 200)) for i in numbers
)
# Keep the existing subdomain coverage for these eight Gemini APIs only.
# A removed upstream host is never reintroduced here.
GEMINI_SUFFIXES = {
    'aicode.googleapis.com', 'aida.googleapis.com', 'aisandbox-pa.googleapis.com',
    'geller-pa.googleapis.com', 'generativelanguage.googleapis.com',
    'labstailwind.pa.googleapis.com', 'proactivebackend-pa.googleapis.com',
    'robinfrontend-pa.googleapis.com',
}
REQUIRED = {'public/gfw':['www.wikipedia.org','www.reddit.com'],
            'public/github':['raw.githubusercontent.com','api.github.com'],
            'public/nintendo':['nintendo.com'], 'public/google':['maps.google.com'],
            'personal/OpenAI':['chatgpt.com','api.openai.com'],
            'personal/AppleIntelligence':['apple-relay.apple.com','guzzoni.apple.com'],
            'personal/Grok':['grok.x.com'],'personal/Muse':['ai.meta.com','muse.ai'],
            'personal/Cursor':['cursor.com'],'personal/Claude':['claude.ai']}
NEVER_BLOCK = ['apple.com','push.apple.com','wechat.com','p3-tt.byteimg.com','maps.google.com',
               'chatgpt.com','raw.githubusercontent.com','github.com','api.anthropic.com',
               'grok.com','muse.ai','api.openai.com','www.baidu.com','www.jd.com']

def require(ok, message):
    if not ok:
        raise ValueError(message)

def get(url):
    req = Request(url, headers={'User-Agent': 'personal-rules-check'})
    if url.startswith('https://api.github.com/'):
        token = os.getenv('GITHUB_TOKEN')
        require(token or not os.getenv('GITHUB_ACTIONS'), 'Missing GitHub Actions token')
        if token:
            req.add_unredirected_header('Authorization', 'Bearer ' + token)
    for attempt in range(2):
        try:
            with urlopen(req, timeout=30) as response:
                require(response.url == url, 'Unexpected redirect')
                data = response.read(2_000_001)
            break
        except HTTPError as error:
            remaining = error.headers.get('X-RateLimit-Remaining')
            reset = error.headers.get('X-RateLimit-Reset', '')
            retry = error.headers.get('Retry-After', '')
            limited = error.code == 429 or (error.code == 403 and (
                remaining == '0' or retry or 'rate limit' in str(error.reason).lower()))
            if not limited:
                raise
            error.close()
            print(f'HTTP {error.code} rate limit: remaining={remaining}, reset={reset}, retry-after={retry}')
            delay = int(retry) if retry.isdigit() else 60
            if remaining == '0' and reset.isdigit():
                delay = max(int(retry) if retry.isdigit() else 0,
                            int(reset) - int(time.time()) + 1)
            if attempt or delay > 90 or (retry and not retry.isdigit()):
                raise
            time.sleep(max(1, delay))
    require(0 < len(data) <= 2_000_000, 'Invalid size')
    return data.decode('utf-8-sig')

def normalize(name, raw):
    lines = raw.strip().splitlines()
    if name in ('ads','gfw'):
        # Accept only the simple quoted YAML payload actually used by these sources.
        lines = [line for line in lines if line.strip() and not line.startswith('#')]
        require(lines and lines.pop(0) == 'payload:', name + ' payload')
        pattern = r"""  - (?:'[^'"]+'|"[^'"]+")""" if name == 'gfw' else "  - '[^']+'"
        require(all(re.fullmatch(pattern, x) for x in lines), name + ' unexpected YAML')
        lines = [line[5:-1] for line in lines]
    result = []
    for line in lines:
        host = line.removeprefix('+.').lower()
        require(len(host) <= 253 and all(LABEL.fullmatch(x) for x in host.split('.'))
                and not host.split('.')[-1].isdigit(), name + ' invalid domain')
        suffix = line.startswith('+.') or (name == 'google-gemini' and host in GEMINI_SUFFIXES)
        result.append(('DOMAIN-SUFFIX,' if suffix else 'DOMAIN,')+host)
    require(result, name + ' empty')
    if name == 'github':
        # Keep a stable order even if the upstream list restores individual hosts.
        result = [row for row in result if row not in ACTIONS_BLOBS] + sorted(ACTIONS_BLOBS)
    return list(dict.fromkeys(result))

def matches(lines, host):
    return any(('DOMAIN,'+host == line or line.startswith('DOMAIN-SUFFIX,') and
                (host == line[14:] or host.endswith('.'+line[14:]))) for line in lines)

def deduplicate_gfw(rules):
    # Never exempt new top-level rules from the guard. Only remove identical copies.
    duplicate = GOOGLE_GFW_DUPLICATES.intersection(
        rules.get('public/google', ()), rules.get('public/gfw', ()))
    if not duplicate:
        return rules
    print('public/gfw already covered by public/google:', ', '.join(sorted(duplicate)))
    return {**rules, 'public/gfw': [r for r in rules['public/gfw'] if r not in duplicate]}

def guard(key, before, after):
    issues = []
    if not after and key not in {'personal/Direct','personal/Proxy'}:
        issues.append(key+' unexpectedly empty')
    old, new = set(before), set(after)
    added, removed = new-old, old-new
    changed = len(added) + len(removed)
    baseline = len(before)
    if key == 'public/github':
        # The fixed accounts must not inflate the upstream change allowance.
        baseline -= len(old & ACTIONS_BLOBS)
        accounts = {row for row in new if re.fullmatch(
            r'DOMAIN(?:-SUFFIX)?,productionresultssa[0-9]+\.blob\.core\.windows\.net', row)}
        if accounts != ACTIONS_BLOBS:
            issues.append(key+' review Actions storage accounts')
        for domain in ('windows.net', 'core.windows.net', 'blob.core.windows.net'):
            if 'DOMAIN-SUFFIX,'+domain in new:
                issues.append(key+' shared Azure suffix '+domain)
    limit = max(3, int(baseline*0.15))
    if changed > limit:
        issues.append(f'{key} excessive change: +{len(added)} -{len(removed)} ({changed} > {limit})')
    for line in sorted(added):
        host = line.split(',')[1]
        if '.' not in host or host in PROTECTED:
            issues.append(key+' broad rule '+line)
        if key.startswith('personal/') and key.split('/')[1] in OPTIONAL:
            if host in {'apple.com','google.com','github.com','openai.com','chatgpt.com'}:
                issues.append(key+' Review critical override '+line)
    for host in REQUIRED.get(key, []):
        if not matches(after,host):
            issues.append(key+' missing '+host)
    if key == 'public/ads':
        for host in NEVER_BLOCK:
            if matches(after,host):
                issues.append('Ad list blocks '+host)
    if issues:
        raise ValueError('\n'.join(issues))
    return changed

def personal(root):
    out = {}
    for name in PERSONAL:
        lines = (root/'sources/personal'/(name+'.list')).read_text().splitlines()
        domains, numbers = [], []
        for line in lines:
            if not line or line.startswith('#'):
                continue
            if line.startswith('IP-ASN,'):
                numbers.append(line)
            else:
                require(re.fullmatch(r'DOMAIN(?:-SUFFIX)?,[a-z0-9.-]+', line), 'Invalid personal rule')
                domains.append(line)
        expected = {'IP-ASN,'+n+',no-resolve' for n in ASN.get(name, set())}
        require(set(numbers)==expected, name+' ASN change requires review')
        out['personal/'+name] = domains
        if numbers:
            out['asn/'+name] = numbers
    return out

def snapshot(fetch=get):
    rules, origins = {}, {}
    for repo, spec in SOURCES.items():
        info = json.loads(fetch('https://api.github.com/repos/'+repo+'/commits/'+spec['branch']))
        sha, date = info['sha'], info['commit']['committer']['date']
        require(re.fullmatch('[0-9a-f]{40}',sha), 'Invalid commit')
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(date.replace('Z','+00:00'))).days
        require(-1 <= age <= (60 if 'AWAvenue' in repo else 7), repo+' is stale')
        origins[repo] = {'commit':sha, 'date':date}
        def one(pair):
            name, path = pair
            raw = fetch(f'https://raw.githubusercontent.com/{repo}/{sha}/{path}')
            return 'public/'+name, normalize(name,raw)
        with ThreadPoolExecutor(max_workers=4) as pool:
            rules.update(pool.map(one,spec['files'].items()))
    return rules, origins

def digest(data):
    return hashlib.sha256(data).hexdigest()

def verify(folder):
    manifest = json.loads((folder/'manifest.json').read_text())
    for name, entry in manifest['files'].items():
        raw = (folder/(name+'.list')).read_bytes()
        require(digest(raw)==entry['sha256'] and len(raw.splitlines())==entry['count'], name+' integrity')
    return manifest

def build(rules, origins, previous, dest):
    # All integrity and difference checks happen in the worktree before any git update.
    baseline = verify(previous) if previous else None
    if baseline:
        require(set(rules)==set(baseline['files']), 'File set changed')
    rules = deduplicate_gfw(rules)
    manifest = {'format':1,'sources':origins,'files':{}}
    issues = []
    total = 0
    for key, rows in sorted(rules.items()):
        old = (previous/(key+'.list')).read_text().splitlines() if baseline else rows
        try:
            changed = guard(key,old,rows)
        except ValueError as exc:
            issues.append(str(exc))
            total += len(set(rows) ^ set(old))
            continue
        if changed:
            print(key, 'added',len(set(rows)-set(old)), 'removed',len(set(old)-set(rows)))
        total += changed
        body = ''.join(r+'\n' for r in rows).encode()
        manifest['files'][key] = {'count':len(rows),'sha256':digest(body)}
    if total > 500:
        issues.append(f'Review combined changes ({total} > 500)')
    if issues:
        raise ValueError('Release checks failed:\n'+'\n'.join(issues))
    if baseline and manifest['files']==baseline['files']:
        print('No changes')
        return False
    require(dest != previous, 'Use a staging directory')
    if dest.exists():
        shutil.rmtree(dest)
    for key, rows in rules.items():
        path = dest/(key+'.list')
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(''.join(r+'\n' for r in rows).encode())
    (dest/'manifest.json').write_bytes((json.dumps(manifest,indent=2,sort_keys=True)+'\n').encode())
    verify(dest)
    print(len(rules), 'lists,', sum(map(len,rules.values())), 'rules')
    return True

if __name__=='__main__':
    public, origins = snapshot()
    stage = ROOT/'.candidate'
    if build({**public, **personal(ROOT)}, origins, LIVE, stage):
        shutil.rmtree(LIVE)
        stage.rename(LIVE)

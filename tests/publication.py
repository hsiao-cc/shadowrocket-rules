from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from publish import (get, LIVE, ROOT, SOURCES, PERSONAL, build, deduplicate_gfw,
                     guard, matches, normalize, personal, verify)

class FetchTests(unittest.TestCase):
    api = 'https://api.github.com/repos/example/rules/commits/main'

    @patch.dict('os.environ', GITHUB_TOKEN='dummy')
    @patch('publish.urlopen')
    def test_token_scope(self, send):
        send.return_value.__enter__.return_value.read.return_value = b'ok'
        for url in (self.api, 'https://raw.githubusercontent.com/example/file',
                    'https://api.github.com.example.org/'):
            send.return_value.__enter__.return_value.url = url
            self.assertEqual(get(url), 'ok')
            request = send.call_args[0][0]
            expected = 'Bearer dummy' if url == self.api else None
            self.assertEqual(request.get_header('Authorization'), expected)
            self.assertNotIn('Authorization', request.headers)

    @patch.dict('os.environ', GITHUB_TOKEN='', GITHUB_ACTIONS='true')
    @patch('publish.urlopen')
    def test_missing_token(self, send):
        with self.assertRaises(ValueError):
            get(self.api)
        send.assert_not_called()

    @patch.dict('os.environ', GITHUB_TOKEN='dummy')
    @patch('publish.time.sleep')
    @patch('publish.urlopen')
    def test_retry_limits(self, send, sleep):
        for code, headers, count in [
                (403, {}, 1), (429, {'Retry-After': '2'}, 2),
                (403, {'X-RateLimit-Remaining': '0', 'X-RateLimit-Reset': '9999999999'}, 1)]:
            send.reset_mock()
            send.side_effect = HTTPError(self.api, code, 'Forbidden', headers, None)
            with self.assertRaises(HTTPError):
                get(self.api)
            self.assertEqual(send.call_count, count)
        sleep.assert_called_once_with(2)


class Publication(unittest.TestCase):
    def test_source_layout(self):
        self.assertEqual(list(ROOT.glob('*.list')), [])
        self.assertEqual({f.stem for f in (ROOT/'sources/personal').glob('*.list')}, set(PERSONAL))
        config = json.loads((ROOT/'sources/public/public.json').read_text())
        self.assertEqual(config, SOURCES)
        keys = [key for source in config.values() for key in source['files']]
        self.assertEqual(len(keys), len(set(keys)), 'Repeated public output name')
        self.assertEqual(set(keys), {f.stem for f in (LIVE/'public').glob('*.list')})
        asns = {k: rows for k, rows in personal(ROOT).items() if k.startswith('asn/')}
        self.assertEqual(asns, {
            'asn/Claude': ['IP-ASN,399358,no-resolve'],
            'asn/Meta': ['IP-ASN,32934,no-resolve'],
            'asn/PlayStation': ['IP-ASN,33353,no-resolve','IP-ASN,25562,no-resolve'],
        })

    def test_shape(self):
        for raw in ['','<html>','+.test.com,DIRECT','1.2.3.4','*.foo.org','https://foo.org','+.bad..host']:
            with self.assertRaises(ValueError):
                normalize('apple',raw)
        for raw in ['payload: []',"payload:\n  - 'example.org'\na: 2",'payload:\n  - +.com']:
            with self.assertRaises(ValueError):
                normalize('ads',raw)
        self.assertEqual(normalize('gfw',"payload:\n  - '+.one.test'\n  - 'two.test'"),
                         ['DOMAIN-SUFFIX,one.test','DOMAIN,two.test'])

    def test_gfw_quoted_yaml_equivalence(self):
        expected = ['DOMAIN-SUFFIX,one.test', 'DOMAIN,two.test']
        for raw in (
                "payload:\n  - '+.one.test'\n  - 'two.test'",
                'payload:\n  - "+.one.test"\n  - "two.test"',
                "payload:\n  - '+.one.test'\n  - \"two.test\"",
        ):
            self.assertEqual(normalize('gfw', raw), expected)
        for raw in (
                'payload:\n  - \'+.one.test"',
                'payload:\n  - "+.one.test\'',
                'payload:\n  - "+.one.test" # comment',
                'payload:\n  - +.one.test',
                'payload:\n  - ""',
                'payload:\n  - "https://one.test"',
                'payload:\n  - "one..test"',
                'payload:\n  - "one.test"\nother: 2',
        ):
            with self.assertRaises(ValueError):
                normalize('gfw', raw)
        with self.assertRaises(ValueError):
            normalize('ads', 'payload:\n  - "one.test"')
        with self.assertRaisesRegex(ValueError, 'broad rule DOMAIN-SUFFIX,com'):
            guard('public/gfw', [], normalize('gfw', 'payload:\n  - "+.com"'))

    def test_github_actions_exact_accounts(self):
        expected = {f'DOMAIN,productionresultssa{i}.blob.core.windows.net'
                    for i in range(200) if i < 20 or 30 <= i <= 49 or i >= 100}
        raw = '+.github.com\n+.githubusercontent.com'
        rows = normalize('github', raw)
        self.assertEqual(len(rows), 142)
        self.assertEqual(set(rows[2:]), expected)
        self.assertEqual(normalize('github', raw+'\nproductionresultssa1.blob.core.windows.net'), rows)
        self.assertEqual(guard('public/github', rows, rows), 0)
        self.assertEqual(normalize('microsoft', '+.windows.net'), ['DOMAIN-SUFFIX,windows.net'])
        with self.assertRaisesRegex(ValueError, 'github empty'):
            normalize('github', '')
        for other in ('productionresultssa20', 'productionresultssa50', 'productionresultssa200',
                      'sub.productionresultssa30', 'other'):
            self.assertFalse(matches(rows, other+'.blob.core.windows.net'))
        for candidate in (rows[:-1], rows+['DOMAIN,productionresultssa200.blob.core.windows.net'],
                          rows+['DOMAIN-SUFFIX,productionresultssa30.blob.core.windows.net'],
                          rows+['DOMAIN-SUFFIX,blob.core.windows.net'], rows+['DOMAIN-SUFFIX,windows.net']):
            with self.assertRaisesRegex(ValueError, 'storage accounts|shared Azure suffix'):
                guard('public/github', rows, candidate)
        with self.assertRaisesRegex(ValueError, '4 > 3'):
            guard('public/github', rows, rows+[f'DOMAIN,h{i}.test' for i in range(4)])
        released = (LIVE/'public/github.list').read_text().splitlines()
        self.assertEqual(guard('public/github', released, released), 0)
        self.assertTrue(expected.issubset(released))

    def test_churn_and_critical_rules(self):
        for key, old, new in [
            ('public/ads',['DOMAIN,ads.test'],['DOMAIN-SUFFIX,apple.com']),
            ('public/github',['DOMAIN,a.example'],['DOMAIN,b.example']),
            ('public/xai',['DOMAIN,x.ai'],[]),
            ('personal/Proxy',[],['DOMAIN-SUFFIX,com.cn']),
            ('personal/Direct',[],['DOMAIN-SUFFIX,com']),
            ('public/meta',['DOMAIN,old'+str(i)+'.test' for i in range(30)],
                           ['DOMAIN,new'+str(i)+'.test' for i in range(30)])]:
            with self.assertRaises(ValueError):
                guard(key,old,new)

    def test_only_reviewed_gfw_copies_are_removed(self):
        copies = ['DOMAIN-SUFFIX,'+s for s in ('gle','goog','google')]
        keep = ['DOMAIN-SUFFIX,example.org','DOMAIN-SUFFIX,google.com',
                'DOMAIN,goog','DOMAIN-SUFFIX,com','DOMAIN-SUFFIX,youtube']
        rules = {'public/google':copies+keep, 'public/gfw':copies+keep, 'public/ads':copies}
        cleaned = deduplicate_gfw(rules)
        self.assertEqual(cleaned, {**rules, 'public/gfw':keep})
        self.assertEqual(rules['public/gfw'], copies+keep)
        self.assertEqual(deduplicate_gfw(cleaned), cleaned)
        # A missing suffix or an exact hostname cannot cover a whole Google suffix.
        for google in ([], ['DOMAIN,goog'], ['DOMAIN-SUFFIX,one.goog']):
            test = {'public/gfw':['DOMAIN-SUFFIX,goog'], 'public/google':google}
            self.assertEqual(deduplicate_gfw(test), test)
            with self.assertRaisesRegex(ValueError, 'broad rule DOMAIN-SUFFIX,goog'):
                guard('public/gfw', [], deduplicate_gfw(test)['public/gfw'])

    def test_gemini_keeps_subdomains_only_for_reviewed_hosts(self):
        hosts = ['aicode.googleapis.com','aida.googleapis.com','aisandbox-pa.googleapis.com',
                 'geller-pa.googleapis.com','generativelanguage.googleapis.com',
                 'labstailwind.pa.googleapis.com','proactivebackend-pa.googleapis.com',
                 'robinfrontend-pa.googleapis.com']
        extra = ['+.ai.dev','alkalimakersuiteapplets.pa.clients.google.com',
                 'alkalimakersuiteapplets.pa.clients6.google.com']
        # Eight exact upstream rules used to be suffixes. Only ai.google.dev
        # changes scope in the output, and the three new hosts are retained.
        stable = ['+.stable%d.example'%i for i in range(49)]
        old = normalize('google-gemini','\n'.join(['+.'+h for h in hosts]+stable+['ai.google.dev']))
        raw = '\n'.join(hosts+stable+['+.ai.google.dev']+extra)
        rows = normalize('google-gemini',raw)
        self.assertEqual((len(old),len(rows),guard('public/google-gemini',old,rows)), (58,61,5))
        for host in hosts+['ai.dev','ai.google.dev']:
            self.assertTrue(matches(rows,host))
            self.assertTrue(matches(rows,'test.'+host))
            self.assertFalse(matches(rows,host+'.invalid'))
        for host in extra[1:]:
            self.assertTrue(matches(rows,host))
            self.assertFalse(matches(rows,'test.'+host))
        self.assertEqual(normalize('google-gemini','other.googleapis.com'),['DOMAIN,other.googleapis.com'])
        self.assertEqual(normalize('google',hosts[0]),['DOMAIN,'+hosts[0]])
        self.assertEqual(normalize('google-gemini',hosts[0]+'\n+.'+hosts[0]),['DOMAIN-SUFFIX,'+hosts[0]])

    def test_report_all_guard_failures_before_staging(self):
        manifest = verify(LIVE)
        rows = {k:(LIVE/(k+'.list')).read_text().splitlines() for k in manifest['files']}
        rows['public/gfw'].extend(['DOMAIN-SUFFIX,zzz','DOMAIN-SUFFIX,com','DOMAIN-SUFFIX,co.uk'])
        rows['public/google-gemini'].extend('DOMAIN,extra%d.invalid'%i for i in range(20))
        rows['public/ads'].append('DOMAIN-SUFFIX,apple.com')
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)/'next'
            with self.assertRaises(ValueError) as error:
                build(rows, manifest['sources'], LIVE, dest)
            message = str(error.exception)
            self.assertIn('Ad list blocks apple.com', message)
            self.assertIn('Ad list blocks push.apple.com', message)
            self.assertEqual([s for s in message.splitlines() if s.startswith('public/gfw')],
                             ['public/gfw broad rule DOMAIN-SUFFIX,'+h for h in ('co.uk','com','zzz')])
            self.assertIn('public/google-gemini excessive change: +20 -0', message)
            self.assertFalse(dest.exists())
            self.assertEqual(verify(LIVE), manifest)

    def test_guard_limits_still_apply(self):
        old = ['DOMAIN,%d.invalid'%i for i in range(58)]
        self.assertEqual(guard('public/google-gemini',old,old[8:]), 8)
        with self.assertRaisesRegex(ValueError, r'9 > 8'):
            guard('public/google-gemini',old,old[9:])
        with self.assertRaisesRegex(ValueError, 'broad rule DOMAIN-SUFFIX,google'):
            guard('public/google', [], ['DOMAIN-SUFFIX,google'])

    def test_combined_limit_and_unchanged_stage(self):
        with TemporaryDirectory() as tmp:
            baseline = Path(tmp)/'previous'
            dest = Path(tmp)/'candidate'
            rows = {'public/example':['DOMAIN,h%d.invalid'%i for i in range(4000)]}
            build(rows, {}, None, baseline)
            dest.mkdir()
            marker = dest/'leftover'
            marker.write_bytes(b'not a release')
            self.assertFalse(build(rows, {}, baseline, dest))
            self.assertEqual(marker.read_bytes(), b'not a release')
            # Each list stays under 15%, but the combined limit must still block it.
            rows['public/example'] = rows['public/example'][501:]
            with self.assertRaisesRegex(ValueError, '501 > 500'):
                build(rows, {}, baseline, dest)
            self.assertEqual(marker.read_bytes(), b'not a release')
            self.assertEqual(verify(baseline)['files']['public/example']['count'],4000)

    def test_release(self):
        manifest = verify(LIVE)
        self.assertEqual(set(personal(ROOT)), {k for k in manifest['files'] if not k.startswith('public/')})
        rows = {k:(LIVE/(k+'.list')).read_text().splitlines() for k in manifest['files']}
        with TemporaryDirectory() as tmp:
            dest=Path(tmp)/'next'
            self.assertFalse(build(rows,manifest['sources'],LIVE,dest))
            self.assertFalse(dest.exists())
            key='personal/Proxy'
            rows[key].append('DOMAIN,routing-fixture.invalid')
            self.assertTrue(build(rows,manifest['sources'],LIVE,dest))
            self.assertEqual(verify(dest)['files'][key]['count'],len(rows[key]))
            rows[key].pop()
            restored=Path(tmp)/'restored'
            build(rows,manifest['sources'],dest,restored)
            self.assertEqual(verify(restored),manifest)
            (dest/'personal/Proxy.list').write_text('corrupt')
            with self.assertRaises(ValueError):
                verify(dest)
            self.assertEqual(verify(LIVE),manifest)

if __name__=='__main__':
    unittest.main()

from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from publish import get, LIVE, ROOT, SOURCES, PERSONAL, build, guard, normalize, personal, verify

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

    def test_release(self):
        manifest = verify(LIVE)
        self.assertEqual(set(personal(ROOT)), {k for k in manifest['files'] if not k.startswith('public/')})
        rows = {k:(LIVE/(k+'.list')).read_text().splitlines() for k in manifest['files']}
        with TemporaryDirectory() as tmp:
            dest=Path(tmp)/'next'
            build(rows,manifest['sources'],LIVE,dest)
            self.assertFalse(dest.exists())
            key='personal/Proxy'
            rows[key].append('DOMAIN,routing-fixture.invalid')
            build(rows,manifest['sources'],LIVE,dest)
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

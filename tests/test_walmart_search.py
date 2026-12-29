import io
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs

from walmart_search import candidates,search


class WalmartSearchTests(unittest.TestCase):
    def test_validated_distinct_products_only(self):
        entries=[
          {"title":"Milk", "url":"https://www.walmart.com/ip/Milk/123456"},
          {"title":"Duplicate", "url":"https://walmart.com/ip/123456"},
          {"title":"Fake", "url":"https://walmart.com.evil.example/ip/999"},
          {"title":"Fake", "url":"https://walmart.com@evil.example/ip/999"},
          {"title":"Search", "url":"https://www.walmart.com/search?q=999"},
          {"title":"ID only", "url":"999"},
          {"title":"Other milk", "url":"https://www.walmart.com/ip/567890?foo=bar"},
          {"title":"Third", "url":"https://walmart.com/ip/678901"},
          {"title":"Fourth", "url":"https://walmart.com/ip/789012"},
        ]
        out=candidates({"results":entries})
        self.assertEqual([p['product'] for p in out],["123456","567890","678901","789012"])
        self.assertEqual(out[1]['url'],"https://www.walmart.com/ip/567890")

    def test_max_twenty_distinct_results(self):
        entries=[{"title":f"Product {i}","url":f"https://www.walmart.com/ip/{100000+i}"} for i in range(30)]
        self.assertEqual(len(candidates({"results":entries})),20)
        self.assertEqual(len(candidates({"results":entries[:6]})),6)

    def test_search_queries_only_configured_endpoint(self):
        with patch('walmart_search.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=io.BytesIO(json.dumps({"results":[{"title":"Ground beef", "url":"https://www.walmart.com/ip/Beef/123456"}]}).encode())
            result=search({"searxng_url":"http://192.168.1.123:9119"},"ground beef")
            req=opener.return_value.open.call_args.args[0]
            u=urlsplit(req.full_url)
            self.assertEqual((u.netloc,u.path),("192.168.1.123:9119","/search"))
            self.assertEqual(parse_qs(u.query)['q'],['site:walmart.com/ip ground beef'])
            self.assertEqual(parse_qs(u.query)['format'],['json'])
            self.assertEqual(result[0]['product'],'123456')
        with self.assertRaises(ValueError): search({},'beef')
        with self.assertRaises(ValueError): search({'searxng_url':'http://user:pass@local'},'beef')
        with patch('walmart_search.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=io.BytesIO(b'{"results":[],"unresponsive_engines":[["google","timeout"]]}')
            with self.assertRaisesRegex(ValueError,'unavailable'): search({'searxng_url':'http://local'},'beef')

import unittest

import requests

from csw.models import ResourceItem
from csw.pansou import PanSouClient, PanSouError, iso_to_cst, split_note


class FakeResponse:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error

    def json(self):
        if self.error:
            raise self.error
        return self.payload


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def get(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class PanSouTests(unittest.TestCase):
    def test_split_note_bracket_intro(self):
        self.assertEqual(split_note("标题【简介】xxx"), ("标题", "xxx"))

    def test_split_note_plain_colon(self):
        self.assertEqual(split_note("标题简介：xxx"), ("标题", "xxx"))

    def test_split_note_square_intro(self):
        self.assertEqual(split_note("标题[介绍] xxx"), ("标题", "xxx"))

    def test_split_note_description(self):
        self.assertEqual(split_note("标题描述 xxx"), ("标题", "xxx"))

    def test_split_note_without_marker(self):
        self.assertEqual(split_note("完整标题"), ("完整标题", ""))

    def test_iso_to_cst_naive_is_utc(self):
        self.assertEqual(iso_to_cst("2026-01-01T00:00:00"), "2026-01-01 08:00:00")

    def test_iso_to_cst_timezone(self):
        self.assertEqual(iso_to_cst("2026-01-01T00:00:00+00:00"), "2026-01-01 08:00:00")

    def test_iso_to_cst_invalid_preserved(self):
        self.assertEqual(iso_to_cst("bad-date"), "bad-date")

    def test_search_maps_result_fields_and_request(self):
        client = PanSouClient("http://pansou/")
        session = FakeSession(FakeResponse({"code": 0, "data": {"merged_by_type": {"quark": [
            {"url": "https://pan.quark.cn/s/abc123", "note": "电影【简介】介绍", "datetime": "2026-01-01T00:00:00Z", "source": "频道"}
        ]}}}))
        client.session = session
        items = client.search("电影")
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertIsInstance(item, ResourceItem)
        self.assertEqual((item.title, item.extra["content"], item.channel, item.source), ("电影", "介绍", "频道", "PanSou"))
        self.assertEqual(item.published, "2026-01-01 08:00:00")
        self.assertEqual(item.uid, "quark:abc123")
        self.assertEqual(session.calls[0][0][0], "http://pansou/api/search")
        self.assertEqual(session.calls[0][1]["params"], {"kw": "电影", "cloud_types": "quark", "res": "merge", "refresh": "false"})

    def test_search_refresh_true(self):
        client = PanSouClient("http://pansou")
        session = FakeSession(FakeResponse({"code": 0, "data": {}}))
        client.session = session
        client.search("x", refresh=True)
        self.assertEqual(session.calls[0][1]["params"]["refresh"], "true")

    def test_nonzero_code_is_empty(self):
        client = PanSouClient("http://pansou")
        client.session = FakeSession(FakeResponse({"code": 1, "message": "none"}))
        self.assertEqual(client.search("x"), [])

    def test_request_error_wrapped(self):
        client = PanSouClient("http://pansou")
        client.session = FakeSession(requests.ConnectionError("offline"))
        with self.assertRaisesRegex(PanSouError, "请求 PanSou 失败"):
            client.search("x")

    def test_non_json_wrapped(self):
        client = PanSouClient("http://pansou")
        client.session = FakeSession(FakeResponse(error=ValueError("bad json")))
        with self.assertRaises(PanSouError):
            client.search("x")

    def test_empty_and_duplicate_urls_skipped(self):
        entries = [
            {"url": "", "note": "empty"},
            {"url": "https://pan.quark.cn/s/abc123", "note": "first"},
            {"url": "https://pan.quark.cn/s/abc123", "note": "second"},
        ]
        client = PanSouClient("http://pansou")
        client.session = FakeSession(FakeResponse({"code": 0, "data": {"merged_by_type": {"quark": entries}}}))
        items = client.search("x")
        self.assertEqual([item.title for item in items], ["first"])

    def test_empty_server_rejected(self):
        with self.assertRaisesRegex(ValueError, "PanSou server 未配置"):
            PanSouClient("")


if __name__ == "__main__":
    unittest.main()

"""夸克分享探测的解析与失效判定单测（全部走 mock，不联网）。"""

import unittest
from unittest.mock import Mock, patch

import requests

from csw.quark_share import ShareInfo, QuarkShareProbe, extract_pwd_id


class ExtractPwdIdTest(unittest.TestCase):
    def test_plain_link(self):
        self.assertEqual(extract_pwd_id("https://pan.quark.cn/s/cb432a843e5c"), "cb432a843e5c")

    def test_link_with_passcode(self):
        self.assertEqual(extract_pwd_id("https://pan.quark.cn/s/abcd1234?pwd=k9m2"), "abcd1234")

    def test_other_host(self):
        self.assertEqual(extract_pwd_id("https://115.com/s/abc"), "")


def _json(payload):
    response = Mock(status_code=200)
    response.json = lambda: payload
    return response


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.probe = QuarkShareProbe("k=v")

    @patch("csw.quark_share.requests.post")
    def test_dead_link_is_flagged(self, post):
        post.return_value = _json({"status": 403, "code": 41031, "message": "分享者用户封禁链接查看受限"})
        info = self.probe.probe("https://pan.quark.cn/s/deadbeef")
        self.assertFalse(info.alive)
        self.assertIn("封禁", info.note)

    @patch("csw.quark_share.requests.post")
    def test_network_error_is_unknown(self, post):
        post.side_effect = requests.RequestException("timeout")
        info = self.probe.probe("https://pan.quark.cn/s/deadbeef")
        self.assertIsNone(info.alive)
        self.assertEqual(info.note, "接口超时")

    @patch("csw.quark_share.requests.get")
    @patch("csw.quark_share.requests.post")
    def test_walk_sums_files_and_picks_videos(self, post, get):
        post.return_value = _json({"code": 0, "data": {"stoken": "st"}})
        root = {
            "data": {
                "list": [
                    {"file_name": "第01集.mp4", "size": 2 * 1024**3, "dir": False},
                    {"file_name": "第02集.mp4", "size": 2 * 1024**3, "dir": False},
                    {"file_name": "说明.txt", "size": 1024, "dir": False},
                    {"file_name": "花絮", "size": 0, "dir": True, "fid": "f2"},
                ]
            },
            "metadata": {"_total": 4},
        }
        child = {"data": {"list": [{"file_name": "幕后.mp4", "size": 1024**3, "dir": False}]}, "metadata": {"_total": 1}}
        get.side_effect = [_json(root), _json(child)]
        info = self.probe.probe("https://pan.quark.cn/s/abcd1234")
        self.assertTrue(info.alive)
        self.assertEqual(info.files, 4)
        self.assertEqual(info.videos, 3)
        self.assertEqual(info.names[0], "第01集.mp4")
        self.assertGreater(info.size, 5 * 1024**3)

    def test_probe_many_without_cookie(self):
        probe = QuarkShareProbe("")
        infos = probe.probe_many(["https://pan.quark.cn/s/aaa"])
        self.assertEqual(len(infos), 1)
        self.assertIsNone(infos[0].alive)

    @patch("csw.quark_share.requests.get")
    @patch("csw.quark_share.requests.post")
    def test_empty_share_is_marked_dead(self, post, get):
        post.return_value = _json({"code": 0, "data": {"stoken": "st"}})
        get.return_value = _json({"data": {"list": []}, "metadata": {"_total": 0}})
        info = self.probe.probe("https://pan.quark.cn/s/empty123")
        self.assertFalse(info.alive)
        self.assertEqual(info.note, "分享里没有文件")


class HintTextTest(unittest.TestCase):
    def test_join_names(self):
        self.assertEqual(ShareInfo(names=["a.2160p.mkv", "b.mkv"]).hint_text(), "a.2160p.mkv b.mkv")

    def test_empty(self):
        self.assertEqual(ShareInfo().hint_text(), "")


if __name__ == "__main__":
    unittest.main()

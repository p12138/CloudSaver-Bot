import json
import tempfile
import unittest
from pathlib import Path

from csw.config import AppConfig


class RuntimeOverrideTest(unittest.TestCase):
    """WebUI（AstrBot 插件配置）里的值应当覆盖配置文件，留空则不动。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"
        self.path.write_text(json.dumps({"search": {
            "sources": ["pansou"],
            "quark_cookie": "file-cookie",
            "pansou_base_url": "http://file:8888",
        }}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_file_value_kept_when_override_empty(self):
        cfg = AppConfig.load(self.path)
        cfg.apply_runtime_overrides(quark_cookie="")
        self.assertEqual(cfg.search.quark_cookie, "file-cookie")

    def test_override_wins(self):
        cfg = AppConfig.load(self.path)
        cfg.apply_runtime_overrides(quark_cookie="ui-cookie")
        self.assertEqual(cfg.search.quark_cookie, "ui-cookie")

    def test_blank_override_is_ignored(self):
        cfg = AppConfig.load(self.path)
        cfg.apply_runtime_overrides(quark_cookie="   ")
        self.assertEqual(cfg.search.quark_cookie, "file-cookie")

    def test_override_is_stripped(self):
        cfg = AppConfig.load(self.path)
        cfg.apply_runtime_overrides(quark_cookie="  ui-cookie \n")
        self.assertEqual(cfg.search.quark_cookie, "ui-cookie")

    def test_empty_file_value_can_be_filled_by_override(self):
        self.path.write_text(json.dumps({"search": {"sources": ["pansou"], "quark_cookie": ""}}), encoding="utf-8")
        cfg = AppConfig.load(self.path)
        cfg.apply_runtime_overrides(quark_cookie="ui-cookie")
        self.assertEqual(cfg.search.quark_cookie, "ui-cookie")


class PansouOverrideTest(unittest.TestCase):
    """PanSou 地址同样可以由 WebUI 覆盖，且尾部斜杠会被去掉。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"
        self.path.write_text(json.dumps({"search": {
            "sources": ["pansou"], "pansou_base_url": "http://file:8888"}}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_file_value_kept_when_override_empty(self):
        cfg = AppConfig.load(self.path)
        cfg.apply_runtime_overrides(pansou_base_url="")
        self.assertEqual(cfg.search.pansou_base_url, "http://file:8888")

    def test_override_wins_and_trims_slash(self):
        cfg = AppConfig.load(self.path)
        cfg.apply_runtime_overrides(pansou_base_url="  https://so.252035.xyz/  ")
        self.assertEqual(cfg.search.pansou_base_url, "https://so.252035.xyz")

    def test_blank_override_is_ignored(self):
        cfg = AppConfig.load(self.path)
        cfg.apply_runtime_overrides(pansou_base_url="   ")
        self.assertEqual(cfg.search.pansou_base_url, "http://file:8888")


if __name__ == "__main__":
    unittest.main()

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
        self.path.write_text(json.dumps({"search": {"sources": ["pansou"], "quark_cookie": "file-cookie"}}),
                             encoding="utf-8")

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


if __name__ == "__main__":
    unittest.main()

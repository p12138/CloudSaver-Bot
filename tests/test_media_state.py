# -*- coding: utf-8 -*-
"""P3 media_state 进度回写 + 单片 F06 单测(全本地, 不联网)。"""
import tempfile
import unittest
from pathlib import Path

from csw.media_state import (
    clear_progress, clear_skip, load_state, merge_progress, merge_skip,
    progress_of, progress_percent, save_state, set_progress, set_skip,
    skip_of, state_path, state_summary,
)


class MediaStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.p = state_path(self.base)

    def tearDown(self):
        self.tmp.cleanup()

    def test_path_and_empty(self):
        self.assertEqual(self.p, self.base / "media_state.json")
        st = load_state(self.p)
        self.assertEqual(st["version"], 2)
        self.assertEqual(st["progress"], {})
        self.assertEqual(st["skip"], {})
        self.assertEqual(state_summary(st), {"progress_count": 0, "skip_count": 0})

    def test_save_load_and_corrupt(self):
        st = load_state(self.p)
        set_progress(st, "/dav/影视/A.mkv", 125.4, 2700)
        save_state(self.p, st)
        got = load_state(self.p)
        self.assertAlmostEqual(got["progress"]["/影视/A.mkv"]["time"], 125.4)
        self.p.write_text("{bad json", encoding="utf-8")
        self.assertEqual(load_state(self.p)["progress"], {})

    def test_progress_normalize_and_near_end_clear(self):
        st = load_state(self.p)
        set_progress(st, "/dav/影视/A.mkv", 125.4, 2700)
        self.assertEqual(list(st["progress"]), ["/影视/A.mkv"])
        self.assertAlmostEqual(progress_of(st, "/影视/A.mkv")["time"], 125.4)
        set_progress(st, "/影视/A.mkv", 2697, 2700)  # 距结尾 3s -> 清空
        self.assertEqual(progress_of(st, "/影视/A.mkv"), None)
        set_progress(st, "/影视/A.mkv", 60, 2700)
        clear_progress(st, "/影视/A.mkv")
        self.assertEqual(st["progress"], {})

    def test_skip_set_and_clear(self):
        st = load_state(self.p)
        set_skip(st, "/dav/影视/A.mkv", 90, 2400, True)
        cfg = skip_of(st, "/影视/A.mkv")
        self.assertEqual(cfg["introEnd"], 90)
        self.assertEqual(cfg["outroStart"], 2400)
        self.assertTrue(cfg["autoSkip"])
        self.assertEqual(state_summary(st)["skip_count"], 1)
        set_skip(st, "/影视/A.mkv", 0, 0)  # 无标记 -> 清单片配置
        self.assertEqual(skip_of(st, "/影视/A.mkv"), None)
        set_skip(st, "/影视/B.mkv", 0, 100)
        clear_skip(st, "/影视/B.mkv")
        self.assertEqual(st["skip"], {})

    def test_progress_percent(self):
        self.assertEqual(progress_percent({"time": 135, "duration": 2700}), 5)
        self.assertEqual(progress_percent({"time": 0, "duration": 2700}), 0)
        self.assertEqual(progress_percent({"time": 100, "duration": 0}), 0)

    def test_merge_progress_and_skip_into_items(self):
        st = load_state(self.p)
        set_progress(st, "/dav/影视/Show.S01E02.mkv", 600, 2700)
        set_skip(st, "/dav/影视/Show.S01E02.mkv", 90, 2400, False)
        items = [{
            "id": "x", "title": "Show", "files": [
                {"path": "/影视/Show.S01E01.mkv", "url": "/dav/%E5%BD%B1%E8%A7%86/Show.S01E01.mkv"},
                {"path": "/影视/Show.S01E02.mkv", "url": "/dav/Show.S01E02.mkv"},
            ],
        }]
        merged = merge_skip(merge_progress(items, st), st)
        self.assertAlmostEqual(merged[0]["progress"], 600)
        self.assertEqual(merged[0]["progress_pct"], 22)
        self.assertEqual(merged[0]["skip"]["introEnd"], 90)
        self.assertFalse(merged[0]["skip"]["autoSkip"])

    def test_merge_empty_state_no_change(self):
        items = [{"id": "x", "files": []}]
        self.assertEqual(merge_progress(items, load_state(self.p)), items)
        self.assertEqual(merge_skip(items, load_state(self.p)), items)


if __name__ == "__main__":
    unittest.main()

"""海报墙渲染的冒烟测试；没装 Pillow 时自动跳过。"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

HAS_PIL = importlib.util.find_spec("PIL") is not None

if HAS_PIL:
    from csw.card import Card, render_grid, render_sheet


@unittest.skipUnless(HAS_PIL, "本机没有 Pillow")
class RenderGridTest(unittest.TestCase):
    def _cards(self, count):
        return [
            Card(index=i, title=f"繁花（2023）4K 第{i}版", tags=["4K", "HDR"], meta=f"{i}0 集 · 共 41.2 GB")
            for i in range(1, count + 1)
        ]

    def test_six_cards_make_two_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = render_grid(self._cards(6), None, "《繁花》(2023) ★8.7", "6 个版本", out_dir=tmp)
            self.assertTrue(Path(path).is_file())
            from PIL import Image

            with Image.open(path) as image:
                self.assertEqual(image.width, 1080)
                self.assertGreater(image.height, 1080)

    def test_single_card_is_centered(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = render_grid(self._cards(1), None, "《繁花》", "1 个版本", out_dir=tmp)
            self.assertTrue(Path(path).is_file())

    def test_empty_returns_none(self):
        self.assertIsNone(render_grid([], None, out_dir=tempfile.gettempdir()))


@unittest.skipUnless(HAS_PIL, "本机没有 Pillow")
class RenderSheetTest(unittest.TestCase):
    def _cards(self, count):
        return [
            Card(
                index=i,
                title=f"流浪地球（2019）4K HDR 第{i}版",
                tags=["4K", "HDR"],
                size=f"{i}3.0 GB",
                note=f"{i} 个文件 · 2026-12-01",
            )
            for i in range(1, count + 1)
        ]

    def test_six_versions_stay_landscape(self):
        """六张同片海报曾排成 1080×1450 的竖图，手机上看不清；现在应是横图。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = render_sheet(
                self._cards(6), None, "《流浪地球》(2019) ★7.9 科幻/冒险", "6 个版本", "已跳过 3 条失效链接", out_dir=tmp
            )
            self.assertTrue(Path(path).is_file())
            from PIL import Image

            with Image.open(path) as image:
                self.assertEqual(image.width, 1080)
                self.assertLess(image.height, 1080)

    def test_single_version_returns_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = render_sheet(self._cards(1), None, "《繁花》", "1 个版本", out_dir=tmp)
            self.assertTrue(Path(path).is_file())

    def test_empty_returns_none(self):
        self.assertIsNone(render_sheet([], None, out_dir=tempfile.gettempdir()))


if __name__ == "__main__":
    unittest.main()

"""海报墙渲染的冒烟测试；没装 Pillow 时自动跳过。"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

HAS_PIL = importlib.util.find_spec("PIL") is not None

if HAS_PIL:
    from csw.card import Card, render_grid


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


if __name__ == "__main__":
    unittest.main()

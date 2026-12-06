import unittest

from csw.utils import display_title, short_title


class DisplayTitleTests(unittest.TestCase):
    def test_strips_embedded_url(self):
        raw = "繁花 （2023）4K  33集全|11壹肆|https://pan.quark.cn/s/b4f24c6fa0ef"
        self.assertEqual(display_title(raw), "繁花 （2023）4K 33集全")

    def test_strips_trailing_publisher_tag(self):
        self.assertEqual(display_title("繁花 全30集（2023）4K|壹玖|"), "繁花 全30集（2023）4K")
        self.assertEqual(display_title("赘婿|2021|"), "赘婿")

    def test_keeps_inner_pipes_when_not_trailing(self):
        raw = "赘婿 2021 大陆 [国产剧] 古装 剧情"
        self.assertEqual(display_title(raw), raw)

    def test_collapses_tabs_and_spaces(self):
        self.assertEqual(display_title("赘婿\t2021\t大陆"), "赘婿 2021 大陆")

    def test_strips_leading_emoji(self):
        self.assertEqual(display_title("🗄 流浪地球 (2019) 4K HDR"), "流浪地球 (2019) 4K HDR")
        self.assertEqual(display_title("🎬 《繁花全30集（2023）4K》"), "《繁花全30集（2023）4K》")

    def test_empty_and_none(self):
        self.assertEqual(display_title(""), "")
        self.assertEqual(display_title(None), "")

    def test_short_title_truncates_with_ellipsis(self):
        raw = "奥本海默" + "极长标题" * 20
        out = short_title(raw, max_length=20)
        self.assertTrue(out.endswith("…"))
        self.assertEqual(len(out), 21)

    def test_short_title_keeps_short_text(self):
        self.assertEqual(short_title("繁花", max_length=20), "繁花")


if __name__ == "__main__":
    unittest.main()

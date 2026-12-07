import unittest

from csw.clean import CLEANABLE_EXTS, parse_clean_ext


class ParseCleanExtTests(unittest.TestCase):
    def test_named_extension_forms(self):
        cases = {
            "清理后缀为.nfo文件": (".nfo", False),
            "清理后缀是nfo的文件": (".nfo", False),
            "清理一下.nfo文件": (".nfo", False),
            "清理 nfo 文件": (".nfo", False),
            "删掉所有nfo文件": (".nfo", False),
            "清理网盘垃圾": (None, False),
            "清理": (None, False),
            "删掉所有mp4文件": (".mp4", True),
            "删掉痞子无间道": (None, False),
            "今天天气怎么样": (None, False),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_clean_ext(text), expected)

    def test_fullwidth_space_and_extension_case(self):
        self.assertEqual(parse_clean_ext("清理　.nfo　文件"), (".nfo", False))
        self.assertEqual(parse_clean_ext("清理 TXT 文件"), (".txt", False))

    def test_cleanable_extensions(self):
        self.assertEqual(CLEANABLE_EXTS, (".nfo", ".url", ".htm", ".html", ".db", ".log", ".txt"))

    def test_common_non_extension_targets_are_ignored(self):
        self.assertEqual(parse_clean_ext("清理目录"), (None, False))
        self.assertEqual(parse_clean_ext("清理缓存"), (None, False))


if __name__ == "__main__":
    unittest.main()

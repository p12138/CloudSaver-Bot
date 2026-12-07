import unittest
from types import SimpleNamespace

from csw.clean import filter_by_depth, parse_clean_depth


class ParseCleanDepthTests(unittest.TestCase):
    def test_depth_phrases_and_numbers(self):
        cases = {
            "清理 nfo 只清这一层": 1,
            "清理后缀为.nfo文件 只清这一层": 1,
            "清理 nfo 不递归": 1,
            "清理网盘垃圾 不含子目录": 1,
            "清理 nfo 前2层": 2,
            "清理 nfo 3层": 3,
            "清理 nfo 深度2": 2,
            "清理 nfo 前两层": 2,
            "清理 nfo 前9层": 5,
            "清理 nfo 一层": 1,
            "清理网盘垃圾": None,
            "今天天气怎么样": None,
            "清理层次感": None,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_clean_depth(text), expected)

    def test_nfkc_and_whitespace(self):
        self.assertEqual(parse_clean_depth("清理 nfo 前２层"), 2)
        self.assertEqual(parse_clean_depth("清理　nfo　只清本级"), 1)


class FilterByDepthTests(unittest.TestCase):
    def setUp(self):
        self.files = [
            SimpleNamespace(path="/root/a.nfo", is_dir=False),
            SimpleNamespace(path="/root/sub/b.nfo", is_dir=False),
            SimpleNamespace(path="/root/sub/deep/c.nfo", is_dir=False),
        ]

    def test_none_preserves_all_and_depth_limits(self):
        self.assertEqual(filter_by_depth(self.files, "/root", None), self.files)
        self.assertEqual(filter_by_depth(self.files, "/root", 1), self.files[:1])
        self.assertEqual(filter_by_depth(self.files, "/root", 2), self.files[:2])

    def test_root_slash(self):
        files = [
            SimpleNamespace(path="/a.nfo", is_dir=False),
            SimpleNamespace(path="/dir/b.nfo", is_dir=False),
            SimpleNamespace(path="/dir/deep/c.nfo", is_dir=False),
            SimpleNamespace(path="/dir", is_dir=True),
        ]
        self.assertEqual(filter_by_depth(files, "/", 1), files[:1])
        self.assertEqual(filter_by_depth(files, "/", 2), files[:2])


if __name__ == "__main__":
    unittest.main()

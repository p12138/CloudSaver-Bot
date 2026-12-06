import unittest

from csw.ops import fmt_size, is_index, match_root, parse_move, parse_rename, pick_indices


class OpsTests(unittest.TestCase):
    def test_parse_move(self):
        self.assertEqual(parse_move("1,3 到 个人影视"), (["1", "3"], "个人影视"))
        self.assertEqual(parse_move("赘婿 到 /来自：分享/备份"), (["赘婿"], "/来自：分享/备份"))
        self.assertEqual(parse_move("a、b、c 到 x"), (["a", "b", "c"], "x"))
        self.assertEqual(parse_move("移动 1,3 到 个人影视"), (["1", "3"], "个人影视"))
        self.assertIsNone(parse_move("随便说句话"))

    def test_parse_rename(self):
        self.assertEqual(parse_rename("重命名 1 赘婿4K合集"), ("1", "赘婿4K合集"))
        self.assertEqual(parse_rename("1 为 赘婿 4K 合集"), ("1", "赘婿 4K 合集"))

    def test_indices(self):
        self.assertTrue(is_index("1,3"))
        self.assertTrue(is_index("1、3"))
        self.assertTrue(is_index("5-12"))
        self.assertTrue(is_index("1-3,7"))
        self.assertFalse(is_index("赘婿"))
        self.assertEqual(pick_indices(["a", "b", "c"], "1,3"), ["a", "c"])
        self.assertEqual(pick_indices(["a", "b"], "1,3"), [])
        self.assertEqual(pick_indices(list("abcdefg"), "5-12"), [])
        self.assertEqual(pick_indices(list("abcdefg"), "1-3,7"), ["a", "b", "c", "g"])
        self.assertEqual(pick_indices(list("abcdefg"), "3-1"), ["a", "b", "c"])

    def test_fmt_size(self):
        self.assertEqual(fmt_size(1024**2), "1.0 MB")

    def test_match_root(self):
        roots = ["/来自：分享/影视", "/来自：分享/个人影视"]
        self.assertEqual(match_root(roots, "个人影视"), "/来自：分享/个人影视")
        self.assertEqual(match_root(roots, "影视"), "/来自：分享/影视")
        self.assertEqual(match_root(roots, " 个人影视 "), "/来自：分享/个人影视")
        self.assertIsNone(match_root(roots, "不存在"))


if __name__ == "__main__":
    unittest.main()

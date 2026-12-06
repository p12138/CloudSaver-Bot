import unittest
from types import SimpleNamespace

from csw.ops import fmt_size, group_files, is_episode_name, is_index, match_root, parse_move, parse_rename, pick_indices


class OpsTests(unittest.TestCase):
    def test_parse_move(self):
        self.assertEqual(parse_move("1,3 到 个人影视"), (["1", "3"], "个人影视"))
        self.assertEqual(parse_move("赘婿 到 /来自：分享/备份"), (["赘婿"], "/来自：分享/备份"))
        self.assertEqual(parse_move("a、b、c 到 x"), (["a", "b", "c"], "x"))
        self.assertEqual(parse_move("移动 1,3 到 个人影视"), (["1", "3"], "个人影视"))
        self.assertIsNone(parse_move("随便说句话"))
        # 文件名自带空格时不能被空格拆开
        self.assertEqual(parse_move("大佛普拉斯 (2017).mp4 到 备份"), (["大佛普拉斯 (2017).mp4"], "备份"))
        self.assertEqual(parse_move('功夫女足.4K HDR 高码率.mkv,功夫女足.4K HDR 高码率.nfo 到 影视'), (['功夫女足.4K HDR 高码率.mkv', '功夫女足.4K HDR 高码率.nfo'], '影视'))
        self.assertEqual(parse_move('1 3 到 影视'), (['1', '3'], '影视'))
        self.assertEqual(parse_move('1,3 到 个人影视'), (['1', '3'], '个人影视'))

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

    def test_group_files(self):
        rows = [
            SimpleNamespace(name="镖人：风起大漠.mkv", size=100, is_dir=False),
            SimpleNamespace(name="镖人：风起大漠.nfo", size=20, is_dir=False),
            SimpleNamespace(name="功夫女足.4K HDR 高码率.mkv", size=200, is_dir=False),
            SimpleNamespace(name="功夫女足.4K HDR 高码率-poster.jpg", size=10, is_dir=False),
            SimpleNamespace(name="26.mp4", size=1, is_dir=False),
            SimpleNamespace(name="27.mp4", size=1, is_dir=False),
            SimpleNamespace(name="readme.nfo", size=5, is_dir=False),
            SimpleNamespace(name="ignored.mkv", size=0, is_dir=True),
        ]
        groups, skipped = group_files(rows)
        self.assertEqual([group["dir_name"] for group in groups], ["镖人：风起大漠", "功夫女足.4K HDR 高码率"])
        self.assertEqual(len(groups[0]["files"]), 2)
        self.assertEqual(groups[1]["bytes"], 210)
        self.assertEqual(skipped["episodes"], ["26.mp4", "27.mp4"])
        self.assertEqual(skipped["orphan"], ["readme.nfo"])
        self.assertEqual(skipped["conflict"], [])
        self.assertTrue(is_episode_name("07.MKV"))


if __name__ == "__main__":
    unittest.main()

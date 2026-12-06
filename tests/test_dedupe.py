import unittest
from types import SimpleNamespace

from csw.dedupe import dedupe_key, merge_pairs


class DedupeTests(unittest.TestCase):
    def test_key_ignores_punctuation_and_brackets(self):
        self.assertEqual(dedupe_key("《流浪地球 (2019) 4K HDR》"), dedupe_key("流浪地球（2019）4K HDR"))

    def test_keeps_first_group_order_and_prefers_alive(self):
        first = (SimpleNamespace(title="流浪地球 (臻彩）"), SimpleNamespace(alive=None))
        other = (SimpleNamespace(title="三体"), SimpleNamespace(alive=False))
        better = (SimpleNamespace(title="流浪地球(臻彩)"), SimpleNamespace(alive=True))

        merged = merge_pairs([first, other, better])

        self.assertEqual(merged, [better, other])


if __name__ == "__main__":
    unittest.main()

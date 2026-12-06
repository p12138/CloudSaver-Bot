import unittest
from types import SimpleNamespace

from csw.rank import norm_text, rank_items, score_title


def item(title, published="2026-01-01"):
    return SimpleNamespace(title=title, published=published, url="https://pan.quark.cn/s/x")


class RankTests(unittest.TestCase):
    def test_norm_text_drops_spaces_and_punctuation(self):
        self.assertEqual(norm_text("流浪地球 2 (2023)"), "流浪地球22023")
        self.assertEqual(norm_text("🗄 繁花 4K"), "繁花4k")

    def test_exact_and_prefix_outrank_embedded(self):
        items = [
            item("卸下枷锁见繁花（30集）", "2026-12-01"),
            item("繁花（2023）4K 豆瓣8.7", "2026-09-16"),
            item("繁花", "2026-12-06"),
        ]
        ranked = rank_items(items, ["繁花"], "2023")
        # 带年份与画质的完整资源最可能对应正片，裸片名次之，蹭词短剧最后
        self.assertEqual(ranked[0].title, "繁花（2023）4K 豆瓣8.7")
        self.assertEqual(ranked[1].title, "繁花")
        self.assertEqual(ranked[2].title, "卸下枷锁见繁花（30集）")

    def test_music_album_with_wrong_year_is_dropped(self):
        items = [
            item("繁花（2023）4K 豆瓣8.7", "2026-09-16"),
            item("寇雅婷《繁花似锦HQⅡ》(2026) WAV + CUE", "2026-10-25"),
        ]
        ranked = rank_items(items, ["繁花"], "2023")
        self.assertEqual([i.title for i in ranked], ["繁花（2023）4K 豆瓣8.7"])

    def test_short_drama_with_core_inside_is_demoted(self):
        items = [
            item("我在古代当赘婿第六季（144集）AI短剧", "2026-12-05"),
            item("赘婿 (2021) 4K 全集", "2021-02-20"),
        ]
        ranked = rank_items(items, ["赘婿"], "2021")
        self.assertEqual(ranked[0].title, "赘婿 (2021) 4K 全集")

    def test_full_title_start_is_not_penalised_as_noise(self):
        items = [item("我在古代当赘婿第六季（144集）AI短剧", "2026-12-05")]
        ranked = rank_items(items, ["我在古代当赘婿"], None)
        self.assertEqual(len(ranked), 1)
        self.assertGreater(score_title(ranked[0].title, ["我在古代当赘婿"]), 0)

    def test_year_mismatch_lowers_score(self):
        same_year = score_title("流浪地球 (2019) 4K", ["流浪地球"], "2019")
        other_year = score_title("流浪地球2 (2023) 4K", ["流浪地球"], "2019")
        self.assertGreater(same_year, other_year)

    def test_no_match_returns_empty(self):
        self.assertEqual(rank_items([item("繁华落尽")], ["繁花"], "2023"), [])

    def test_all_negative_falls_back_instead_of_empty(self):
        items = [item("短剧.某某见繁花（30集）", "2026-07-27")]
        ranked = rank_items(items, ["繁花"], "2023")
        self.assertEqual(len(ranked), 1)

    def test_sequels_are_demoted(self):
        base = score_title("流浪地球", ["流浪地球"], "2019")
        self.assertGreater(base, score_title("流浪地球2", ["流浪地球"], "2019"))
        self.assertGreater(base, score_title("流浪地球2 (2023) 4K HDR", ["流浪地球"], "2019"))

    def test_derivatives_are_demoted(self):
        self.assertLess(
            score_title("流浪地球之大夏战狼（52集）", ["流浪地球"], "2019"),
            score_title("流浪地球", ["流浪地球"], "2019"),
        )

    def test_episode_part_one_and_resolution_guards(self):
        self.assertGreater(score_title("流浪地球4K", ["流浪地球"], "2019"), 100)
        self.assertGreater(score_title("流浪地球第一部4K", ["流浪地球"], "2019"), 100)
        self.assertGreaterEqual(score_title("卸下枷锁见繁花（30集）", ["繁花"], "2023"), 0)

    def test_core_prefix_of_another_show_is_penalised(self):
        base = score_title("繁花", ["繁花"], "2023")
        self.assertLessEqual(score_title("繁花将逝", ["繁花"], "2023"), base - 60)
        self.assertLess(score_title("繁花灼心（80集）", ["繁花"], "2023"), base)

    def test_benign_tail_is_not_penalised(self):
        base = score_title("繁花", ["繁花"], "2023")
        self.assertGreaterEqual(score_title("繁花 剧版", ["繁花"], "2023"), base)
        self.assertGreaterEqual(score_title("三体 第一季", ["三体"], "2023"), 100)
        self.assertGreaterEqual(score_title("三体真人版", ["三体"], "2023"), 100)


if __name__ == "__main__":
    unittest.main()

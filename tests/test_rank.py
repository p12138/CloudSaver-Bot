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


if __name__ == "__main__":
    unittest.main()

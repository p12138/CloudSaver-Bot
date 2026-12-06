"""画质标签、集数、体积等展示逻辑的单测。"""

import unittest

from csw.labels import (
    card_meta,
    card_note,
    episode_count,
    format_size,
    quality_tags,
    resolve_tags,
    size_quality,
)


class FormatSizeTest(unittest.TestCase):
    def test_empty_returns_blank(self):
        self.assertEqual(format_size(0), "")
        self.assertEqual(format_size(None), "")

    def test_gb_and_tb(self):
        self.assertEqual(format_size(int(41.2 * 1024**3)), "41.2 GB")
        self.assertEqual(format_size(int(1.5 * 1024**4)), "1.5 TB")

    def test_mb(self):
        self.assertEqual(format_size(860 * 1024**2), "860.0 MB")


class QualityTagsTest(unittest.TestCase):
    def test_4k_wins_over_1080p(self):
        self.assertEqual(quality_tags("繁花 4K 1080p"), ["4K"])

    def test_multiple_features(self):
        self.assertEqual(quality_tags("流浪地球 4K HDR 蓝光原盘"), ["4K", "蓝光", "HDR"])

    def test_unknown(self):
        self.assertEqual(quality_tags("三体 全30集"), ["画质未知"])

    def test_blue_ray_only(self):
        self.assertEqual(quality_tags("繁花 BluRay REMUX"), ["蓝光"])


class EpisodeCountTest(unittest.TestCase):
    def test_chinese_count(self):
        self.assertEqual(episode_count("繁花 33集全"), 33)

    def test_range(self):
        self.assertEqual(episode_count("剧名.S01E01-E26.2160p"), 26)

    def test_none(self):
        self.assertIsNone(episode_count("繁花（2023）4K"))


class SizeQualityTest(unittest.TestCase):
    def test_4k_by_file_size(self):
        self.assertEqual(size_quality(int(21.2 * 1024**3), 15), "4K")

    def test_1080p_by_file_size(self):
        self.assertEqual(size_quality(int(14.0 * 1024**3), 30), "1080P")

    def test_too_small(self):
        self.assertEqual(size_quality(int(1.1 * 1024**3), 80), "")


class ResolveTagsTest(unittest.TestCase):
    def test_falls_back_to_size(self):
        self.assertEqual(resolve_tags("三体 第一季", "", int(21.2 * 1024**3), 15), ["4K"])

    def test_prefers_title(self):
        self.assertEqual(resolve_tags("三体 1080p", "", int(21.2 * 1024**3), 15), ["1080P"])


class CardMetaTest(unittest.TestCase):
    def test_episodes_and_size(self):
        self.assertEqual(card_meta(int(41.2 * 1024**3), 30, 32), "30 集 · 共 41.2 GB")

    def test_files_when_no_episodes(self):
        self.assertEqual(card_meta(0, None, 96), "96 个文件")

    def test_unknown(self):
        self.assertEqual(card_meta(0, None, None), "体积未知")


class CardNoteTest(unittest.TestCase):
    def test_episodes_with_date(self):
        self.assertEqual(card_note(int(41.2 * 1024**3), 30, 32, "2026-12-01 10:00"), "30 集 · 2026-12-01")

    def test_files_without_date(self):
        self.assertEqual(card_note(0, None, 96), "96 个文件")

    def test_unknown(self):
        self.assertEqual(card_note(0, None, None), "体积未知")


if __name__ == "__main__":
    unittest.main()

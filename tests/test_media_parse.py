# -*- coding: utf-8 -*-
"""P2 文件名解析向量单测。"""
import unittest

from csw.media_parse import episode_label, group_key, parse_filename


class MediaParseTest(unittest.TestCase):
    def test_movie_basic(self):
        p = parse_filename('Interstellar.2014.2160p.HDR.mkv')
        self.assertEqual(p['title'], 'Interstellar')
        self.assertEqual(p['year'], '2014')
        self.assertIsNone(p['season'])
        self.assertIsNone(p['episode'])
        self.assertEqual(p['type'], 'movie')

    def test_movie_year_in_title(self):
        p = parse_filename('Blade.Runner.2049.2017.1080p.mkv')
        self.assertEqual(p['title'], 'Blade Runner 2049')
        self.assertEqual(p['year'], '2017')
        self.assertIsNone(p['episode'])

    def test_season_episode(self):
        p = parse_filename('[Group] Three.Body.Problem.S01E02.1080p.WEB-DL.mkv')
        self.assertEqual(p['title'], 'Three Body Problem')
        self.assertEqual(p['season'], 1)
        self.assertEqual(p['episode'], 2)
        self.assertEqual(p['type'], 'tv')
        self.assertEqual(episode_label(p), 'S01E02')
        self.assertIn('Group', p['tags'])

    def test_chinese_season_episode(self):
        p = parse_filename('三体 第02季 第03集 4K.mp4')
        self.assertEqual(p['title'], '三体')
        self.assertEqual(p['season'], 2)
        self.assertEqual(p['episode'], 3)
        self.assertEqual(episode_label(p), 'S02E03')

    def test_ep_and_numeric(self):
        self.assertEqual(parse_filename('Show.EP03.720p.mkv')['episode'], 3)
        self.assertEqual(parse_filename('Show - 05.mkv')['episode'], 5)
        self.assertEqual(episode_label(parse_filename('Show - 05.mkv')), '第05集')

    def test_unmatched_keeps_title(self):
        p = parse_filename('[Unknown] Mystery.2025.1080p.mp4')
        self.assertEqual(p['title'], 'Mystery')
        self.assertEqual(p['year'], '2025')
        self.assertEqual(p['type'], 'movie')

    def test_real_world_noise_tags(self):
        p = parse_filename('Inception.2010.UHD.BluRay.2160p.10bit.HDR.2Audio.DTS-HD.MA.5.1.x265-beAst.mkv')
        self.assertEqual(p['title'], 'Inception')
        self.assertEqual(p['year'], '2010')
        self.assertEqual(p['type'], 'movie')
        self.assertEqual(parse_filename('Spider-Man.2002.1080p.BluRay.mkv')['title'], 'Spider-Man')

    def test_group_key(self):
        a = group_key(parse_filename('Interstellar.2014.2160p.mkv'))
        b = group_key(parse_filename('Interstellar.2014.1080p.mkv'))
        c = group_key(parse_filename('Interstellar.2015.1080p.mkv'))
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)


if __name__ == '__main__':
    unittest.main()

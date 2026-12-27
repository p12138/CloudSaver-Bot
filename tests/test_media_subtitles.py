# -*- coding: utf-8 -*-
"""F14 同目录字幕发现单测。"""
import unittest
from types import SimpleNamespace

from csw.media_subtitles import (
    detect_language, is_subtitle_file, list_webdav_subtitles,
    match_sibling_subtitles, subtitle_mime,
)


class FakeService:
    def __init__(self, kids):
        self.kids = kids
        self.calls = 0

    def _make_drive(self):
        return 'drive'

    def _stat_cached(self, drive, path):
        return SimpleNamespace(fid='12', is_dir=True)

    def _list_dir_cached(self, drive, fid):
        self.calls += 1
        return self.kids


class MediaSubtitlesTest(unittest.TestCase):
    def test_mimes(self):
        self.assertEqual(subtitle_mime('a.srt'), 'application/x-subrip')
        self.assertEqual(subtitle_mime('a.VTT'), 'text/vtt')
        self.assertEqual(subtitle_mime('a.ttml'), 'application/ttml+xml')
        self.assertEqual(subtitle_mime('a.ass'), '')
        self.assertTrue(is_subtitle_file('a.srt'))
        self.assertFalse(is_subtitle_file('a.mp4'))

    def test_same_mode_matches_exact_and_language_suffix(self):
        names = ['Inception.2010.mkv', 'Inception.2010.srt',
                 'Inception.2010.zh.srt', 'Inception.2010.en.vtt',
                 'Other.srt', 'Inception.2010.jpg']
        rows = match_sibling_subtitles(names, '/电影/Inception.2010.mkv', 'same')
        self.assertEqual([r['name'] for r in rows], [
            'Inception.2010.srt', 'Inception.2010.zh.srt', 'Inception.2010.en.vtt'])
        self.assertEqual(rows[0]['match'], 'exact')
        self.assertEqual(rows[1]['match'], 'sibling')
        self.assertEqual(rows[1]['path'], '/电影/Inception.2010.zh.srt')
        self.assertTrue(rows[1]['url'].startswith('/dav/'))

    def test_all_mode_and_off(self):
        names = ['Inception.2010.mkv', 'Inception.2010.srt', 'Other.zh.srt']
        rows = match_sibling_subtitles(names, '/Inception.2010.mkv', 'all')
        self.assertEqual([r['name'] for r in rows], ['Inception.2010.srt', 'Other.zh.srt'])
        self.assertEqual(match_sibling_subtitles(names, '/Inception.2010.mkv', 'off'), [])

    def test_language_priority(self):
        names = ['A.en.srt', 'A.zh.srt']
        rows = match_sibling_subtitles(names, '/A.mkv', 'same')
        self.assertEqual([r['language'] for r in rows], ['zh', 'en'])
        self.assertEqual(detect_language('A.简体中文字幕.srt'), 'zh')

    def test_dav_url_encoding(self):
        rows = match_sibling_subtitles(['A.中文.srt'], '/夸克/4K(1)/A.mkv', 'same')
        self.assertEqual(rows[0]['url'], '/dav/%E5%A4%B8%E5%85%8B/4K%281%29/A.%E4%B8%AD%E6%96%87.srt')

    def test_service_adapter(self):
        kids = [
            SimpleNamespace(name='A.mkv', is_dir=False),
            SimpleNamespace(name='A.zh.srt', is_dir=False),
            SimpleNamespace(name='subs', is_dir=True),
        ]
        svc = FakeService(kids)
        res = list_webdav_subtitles(svc, '/dav/电影/A.mkv', 'same')
        self.assertEqual(res['count'], 1)
        self.assertEqual(res['items'][0]['name'], 'A.zh.srt')
        self.assertEqual(svc.calls, 1)
        self.assertEqual(list_webdav_subtitles(svc, '/A.mkv', 'off')['count'], 0)
        self.assertEqual(svc.calls, 1)


if __name__ == '__main__':
    unittest.main()

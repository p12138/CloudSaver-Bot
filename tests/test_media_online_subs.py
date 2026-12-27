# -*- coding: utf-8 -*-
"""F16 在线字幕检索与文件名生成单测（纯 mock，不依赖外网）。"""
import unittest

from csw.media_online_subs import (
    clean_query, detect_lang, download_subtitle, parse_shooter_xml,
    parse_subhd_html, search_online_subtitles, subtitle_filename,
)


SHOOTER_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<Response><File><Desc><Lang>\xc3\xa7\xc2\xae\xc2\x80\xc3\xa4\xc2\xbd\xc2\x93\xc3\xa4\xc2\xb8\xc2\xad\xc3\xa6\xc2\x96\xc2\x87</Lang></Desc>
<Link>https://cdn.example.com/a.srt</Link></File>
<File><Desc><Lang>English</Lang></Desc><Link>//cdn.example.com/b.vtt</Link></File></Response>"""


class OnlineSubsTest(unittest.TestCase):
    def test_clean_query(self):
        self.assertEqual(clean_query('009.盗梦空间.Inception.2010.UHD.BluRay.2160p', ''),
                         '009 盗梦空间 Inception')
        self.assertEqual(clean_query('', '/dav/影视/阿凡达.2022.4K.HDR.mp4'), '阿凡达')

    def test_parse_shooter_xml(self):
        rows = parse_shooter_xml(SHOOTER_XML)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['language'], 'zh')
        self.assertEqual(rows[0]['format'], 'srt')
        self.assertEqual(rows[1]['language'], 'en')
        self.assertEqual(rows[1]['format'], 'vtt')
        self.assertEqual(rows[1]['url'], 'https://cdn.example.com/b.vtt')

    def test_parse_subhd_html(self):
        html = b'<a href="/detail/12345">\xc3\xa7\xc2\x9b\xc2\x97\xc3\xa6\xc2\xa2\xc2\xa6\xc3\xa4\xc2\xb8\xc2\xad\xc3\xa5\xc2\xad\xc2\x97\xc3\xa5\xc2\xb9\xc2\x95</a>'
        rows = parse_subhd_html(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['url'], 'https://www.subhd.com/detail/12345')
        self.assertEqual(rows[0]['language'], 'zh')

    def test_search_degrades_when_one_source_fails(self):
        def fake_transport(method, url, *, data=None, headers=None, timeout=5):
            if 'shooter' in url:
                return SHOOTER_XML
            raise OSError('timeout')

        res = search_online_subtitles('盗梦空间', '/电影/A.mp4', 1024, transport=fake_transport)
        self.assertEqual(res['count'], 2)
        self.assertTrue(res['sources'][0]['ok'])
        self.assertFalse(res['sources'][1]['ok'])

    def test_download_rejects_zip_and_empty(self):
        with self.assertRaises(ValueError):
            download_subtitle('https://x/a.zip', lambda *a, **k: b'PK\x03\x04abc')
        with self.assertRaises(ValueError):
            download_subtitle('https://x/a.srt', lambda *a, **k: b'   ')
        self.assertEqual(download_subtitle('https://x/a.srt', lambda *a, **k: b'\xef\xbb\xbf1\n00:00:00,000 --> 00:00:01,000\nHi\n'),
                         b'1\n00:00:00,000 --> 00:00:01,000\nHi\n')

    def test_subtitle_filename_sibling(self):
        self.assertEqual(subtitle_filename('/0000temp/4K(1).mp4', {'language': 'zh', 'format': 'srt'}),
                         '4K(1).zh.srt')
        self.assertEqual(subtitle_filename('/A/B.mkv', {'language': 'en', 'format': 'vtt'}),
                         'B.en.vtt')


if __name__ == '__main__':
    unittest.main()

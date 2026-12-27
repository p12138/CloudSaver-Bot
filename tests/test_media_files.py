# -*- coding: utf-8 -*-
"""P1 媒体库 WebDAV 扫描纯逻辑单测。"""
import unittest
from dataclasses import dataclass

from csw.media_files import (
    dav_url, is_video_file, normalize_media_path, scan_webdav_videos,
)


@dataclass(frozen=True)
class FakeItem:
    fid: str
    name: str
    is_dir: bool
    size: int = 0


class FakeService:
    def __init__(self, tree):
        self.tree = tree

    def _make_drive(self):
        return 'drive'

    def _stat_cached(self, drive, rel):
        if rel == '/':
            return FakeItem('0', '/', True, 0)
        parts = [p for p in rel.split('/') if p]
        cur = '0'
        node = None
        for p in parts:
            kids = self.tree.get(cur, [])
            node = next((k for k in kids if k.name == p), None)
            if node is None:
                raise KeyError(rel)
            cur = node.fid
        return node

    def _list_dir_cached(self, drive, fid):
        return self.tree.get(fid, [])


class MediaFilesTest(unittest.TestCase):
    def test_is_video_file(self):
        self.assertTrue(is_video_file('A.MKV'))
        self.assertTrue(is_video_file('movie.2014.2160p.mp4'))
        self.assertTrue(is_video_file('episode.ts'))
        self.assertFalse(is_video_file('cover.jpg'))
        self.assertFalse(is_video_file('README'))
        self.assertFalse(is_video_file(''))

    def test_normalize_media_path(self):
        self.assertEqual(normalize_media_path(''), '/')
        self.assertEqual(normalize_media_path('/dav'), '/')
        self.assertEqual(normalize_media_path('/dav/影视/a.mkv'), '/影视/a.mkv')
        self.assertEqual(normalize_media_path('\\影视\\a.mkv'), '/影视/a.mkv')
        self.assertEqual(normalize_media_path('/a//b/./c.mkv'), '/a/b/c.mkv')

    def test_dav_url_encoding(self):
        self.assertEqual(dav_url('/影视/a#1.mkv'), '/dav/%E5%BD%B1%E8%A7%86/a%231.mkv')
        self.assertEqual(dav_url('/dav/'), '/dav/')

    def test_scan_recursive(self):
        tree = {
            '0': [FakeItem('1', '影视', True), FakeItem('2', 'readme.txt', False)],
            '1': [FakeItem('3', 'S01E01.mkv', False, 1024), FakeItem('4', '海报.jpg', False)],
        }
        res = scan_webdav_videos(FakeService(tree), '/', True)
        self.assertEqual(res['path'], '/')
        self.assertEqual(res['count'], 1)
        self.assertEqual(res['items'][0]['path'], '/影视/S01E01.mkv')
        self.assertEqual(res['items'][0]['size'], 1024)
        self.assertEqual([d['path'] for d in res['dirs']], ['/影视'])

    def test_scan_non_recursive(self):
        tree = {
            '0': [FakeItem('1', '影视', True), FakeItem('2', 'a.mp4', False)],
            '1': [FakeItem('3', 'b.mkv', False)],
        }
        res = scan_webdav_videos(FakeService(tree), '/', False)
        self.assertEqual([x['path'] for x in res['items']], ['/a.mp4'])
        self.assertEqual([d['path'] for d in res['dirs']], ['/影视'])

    def test_scan_subdir_and_missing(self):
        tree = {'0': [FakeItem('1', '影视', True)], '1': [FakeItem('2', 'a.mp4', False)]}
        res = scan_webdav_videos(FakeService(tree), '/影视', True)
        self.assertEqual([x['path'] for x in res['items']], ['/影视/a.mp4'])
        miss = scan_webdav_videos(FakeService(tree), '/不存在')
        self.assertEqual(miss['count'], 0)
        self.assertIn('error', miss)

    def test_scan_dedup_duplicate_names(self):
        """夸克共享目录同名重复条目只保留一份，避免前端 React key 冲突与重复列目录。"""
        tree = {
            '0': [FakeItem('1', '壁纸', True), FakeItem('1b', '壁纸', True),
                  FakeItem('a1', 'A.mp4', False, 10), FakeItem('a2', 'A.mp4', False, 20)],
            '1': [FakeItem('2', '子目录', True)],
            '1b': [FakeItem('2', '子目录', True)],
            '2': [FakeItem('3', 'B.mkv', False, 30), FakeItem('3', 'B.mkv', False, 30)],
        }
        res = scan_webdav_videos(FakeService(tree), '/', True)
        self.assertEqual([d['path'] for d in res['dirs']], ['/壁纸', '/壁纸/子目录'])
        self.assertEqual([x['path'] for x in res['items']], ['/A.mp4', '/壁纸/子目录/B.mkv'])
        self.assertEqual(len(res['items']), 2)

    def test_scan_single_video_file(self):
        tree = {'0': [FakeItem('1', 'a.mp4', False, 2048)]}
        res = scan_webdav_videos(FakeService(tree), '/a.mp4')
        self.assertEqual(res['count'], 1)
        self.assertEqual(res['items'][0]['url'], '/dav/a.mp4')

    def test_scan_limit(self):
        tree = {'0': [FakeItem(str(i), 'f%d.mp4' % i, False) for i in range(10)]}
        res = scan_webdav_videos(FakeService(tree), '/', True, limit=3)
        self.assertEqual(len(res['items']), 3)

    def test_scan_parallel_dirs(self):
        import threading
        import time
        tree = {'0': [FakeItem(str(i + 1), 'd%d' % i, True) for i in range(6)]}
        for i in range(6):
            tree[str(i + 1)] = [FakeItem('f%d' % i, 'v%d.mp4' % i, False)]
        state = {'cur': 0, 'peak': 0}
        lock = threading.Lock()
        orig = FakeService._list_dir_cached

        def slow(self, drive, fid):
            with lock:
                state['cur'] += 1
                state['peak'] = max(state['peak'], state['cur'])
            time.sleep(0.05)
            try:
                return orig(self, drive, fid)
            finally:
                with lock:
                    state['cur'] -= 1

        FakeService._list_dir_cached = slow
        try:
            res = scan_webdav_videos(FakeService(tree), '/', True, max_workers=6)
        finally:
            FakeService._list_dir_cached = orig
        self.assertEqual(res['count'], 6)
        self.assertGreater(state['peak'], 1)


if __name__ == '__main__':
    unittest.main()

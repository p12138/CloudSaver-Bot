# -*- coding: utf-8 -*-
"""P2 刮削流水线单测：豆瓣优先 → TMDB 兜底，fake client 不联网。"""
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from csw.media_scrape import (
    data_dirs, get_detail, load_index, poster_file_path, poster_key,
    query_items, save_index, scrape_media,
)


@dataclass(frozen=True)
class FakeItem:
    fid: str
    name: str
    is_dir: bool
    size: int = 0


class FakeService:
    def __init__(self, names):
        self.tree = {'0': [FakeItem(str(i + 1), n, False, 1024 * (i + 1))
                           for i, n in enumerate(names)]}

    def _make_drive(self):
        return 'drive'

    def _stat_cached(self, drive, rel):
        return FakeItem('0', '/', True, 0)

    def _list_dir_cached(self, drive, fid):
        return self.tree.get(fid, [])


class FakeDouban:
    def __init__(self, hits=None, details=None, poster=True):
        self.hits = hits or {}
        self.details = details or {}
        self.poster = poster

    def search(self, keyword, limit=5):
        return self.hits.get(keyword, [])[:limit]

    def detail(self, subject_id):
        return self.details.get(str(subject_id))

    def download_poster(self, url, cache_dir=None):
        if not self.poster:
            return None
        root = Path(cache_dir or '.')
        root.mkdir(parents=True, exist_ok=True)
        p = root / (poster_key(url) + '.jpg')
        p.write_bytes(b'fake-douban-poster' * 100)
        return str(p)


class FakeTMDB:
    def __init__(self, hits=None, poster=True):
        self.hits = hits or {}
        self.poster = poster

    def search(self, keyword, limit=8):
        return self.hits.get(keyword, [])[:limit]

    def download_poster(self, url):
        if not self.poster:
            return None
        p = Path(tempfile.gettempdir()) / ('fake_tmdb_' + poster_key(url) + '.jpg')
        p.write_bytes(b'fake-tmdb-poster' * 100)
        return str(p)


class MediaScrapeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_poster_key_and_paths(self):
        poster_dir, index_path = data_dirs(self.base)
        self.assertEqual(poster_dir, self.base / 'media_posters')
        self.assertEqual(index_path, self.base / 'media_library.json')
        k = poster_key('https://img.example/p.jpg')
        self.assertEqual(len(k), 16)
        self.assertEqual(poster_file_path(poster_dir, k).name, k + '.jpg')

    def test_load_save_index(self):
        _, index_path = data_dirs(self.base)
        empty = load_index(index_path)
        self.assertEqual(empty['items'], [])
        save_index(index_path, {'items': [{'id': 'a'}], 'stats': {'groups': 1}})
        data = load_index(index_path)
        self.assertEqual(data['version'], 2)
        self.assertEqual(data['items'][0]['id'], 'a')
        self.assertEqual(data['stats']['groups'], 1)

    def test_douban_priority_and_poster_cache(self):
        service = FakeService(['Interstellar.2014.2160p.mkv'])
        db = FakeDouban(
            hits={'Interstellar': [{'id': '1292052', 'title': '星际穿越', 'year': '2014',
                                    'img': 'https://img.doubanio.com/a.jpg', 'sub_title': '科幻'}]},
            details={'1292052': {'title': '星际穿越', 'year': '2014', 'rate': '9.4',
                                 'types': ['科幻', '冒险'], 'directors': ['诺兰']}},
        )
        tm = FakeTMDB(hits={'Interstellar': [{'id': '157336', 'title': '星际穿越',
                                              'year': '2014', 'img': 'https://tmdb/b.jpg'}]})
        res = scrape_media(service, db, tm, self.base)
        self.assertEqual(res['douban'], 1)
        self.assertEqual(res['tmdb'], 0)
        index = load_index(self.base / 'media_library.json')
        item = index['items'][0]
        self.assertEqual(item['source'], 'douban')
        self.assertEqual(item['rate'], '9.4')
        self.assertTrue(item['poster_key'])
        self.assertTrue(poster_file_path(self.base / 'media_posters', item['poster_key']).is_file())

    def test_fallback_tmdb_when_douban_has_no_detail(self):
        service = FakeService(['Dune.Part.Two.2024.1080p.mkv'])
        db = FakeDouban(hits={'Dune Part Two': [{'id': '1', 'title': '沙丘 2', 'year': '2024'}]})
        tm = FakeTMDB(hits={'Dune Part Two': [{'id': '2', 'title': '沙丘 2', 'year': '2024',
                                               'rate': '8.1', 'type': 'movie',
                                               'img': 'https://tmdb/c.jpg'}]})
        res = scrape_media(service, db, tm, self.base)
        self.assertEqual(res['tmdb'], 1)
        index = load_index(self.base / 'media_library.json')
        self.assertEqual(index['items'][0]['source'], 'tmdb')
        self.assertEqual(index['items'][0]['rate'], '8.1')

    def test_unmatched_still_playable(self):
        service = FakeService(['[Unknown] Mystery.2025.1080p.mp4'])
        res = scrape_media(service, FakeDouban(), FakeTMDB(), self.base)
        self.assertEqual(res['unmatched'], 1)
        index = load_index(self.base / 'media_library.json')
        item = index['items'][0]
        self.assertEqual(item['source'], 'unmatched')
        self.assertEqual(item['source_label'], '待确认')
        self.assertEqual(item['files'][0]['path'], '/[Unknown] Mystery.2025.1080p.mp4')
        self.assertTrue(item['files'][0]['url'].startswith('/dav/'))

    def test_seasons_and_detail(self):
        service = FakeService(['Show.S01E01.mkv', 'Show.S01E02.mkv', 'Show.S02E01.mkv'])
        db = FakeDouban(
            hits={'Show': [{'id': '9', 'title': '测试剧', 'year': '2023',
                            'img': 'https://img.doubanio.com/s.jpg'}]},
            details={'9': {'title': '测试剧', 'year': '2023', 'rate': '8.0', 'types': ['剧情']}},
        )
        scrape_media(service, db, None, self.base)
        index = load_index(self.base / 'media_library.json')
        self.assertEqual(len(index['items']), 1)
        item = index['items'][0]
        self.assertEqual(sorted(item['seasons'].keys()), ['S01', 'S02'])
        self.assertEqual(len(item['seasons']['S01']), 2)
        self.assertEqual(get_detail(index, item['id'])['id'], item['id'])
        self.assertIsNone(get_detail(index, 'missing'))

    def test_query_items_filters(self):
        service = FakeService(['Alpha.2014.mkv', 'Beta.S01E01.mkv', 'Gamma.2025.mkv'])
        db = FakeDouban(hits={
            'Alpha': [{'id': '1', 'title': 'Alpha', 'year': '2014',
                       'img': 'https://img.doubanio.com/1.jpg'}],
            'Beta': [{'id': '2', 'title': 'Beta', 'year': '2023',
                      'img': 'https://img.doubanio.com/2.jpg'}],
        }, details={
            '1': {'title': 'Alpha', 'year': '2014', 'types': ['科幻']},
            '2': {'title': 'Beta', 'year': '2023', 'types': ['电视剧']},
        })
        scrape_media(service, db, None, self.base)
        index = load_index(self.base / 'media_library.json')
        self.assertEqual(len(query_items(index)), 3)
        self.assertEqual(len(query_items(index, type='tv')), 1)
        self.assertEqual(len(query_items(index, source='unmatched')), 1)
        self.assertEqual([x['title'] for x in query_items(index, q='Gamma')], ['Gamma'])


    def test_partial_scrape_keeps_existing_index(self):
        first = FakeService(['Alpha.2014.1080p.mkv', 'Beta.2023.1080p.mkv'])
        db = FakeDouban(hits={'Alpha': [{'id': '1', 'title': 'Alpha', 'year': '2014',
                                         'img': 'https://img.doubanio.com/1.jpg'}]},
                        details={'1': {'title': 'Alpha', 'year': '2014', 'rate': '8.0'}})
        scrape_media(first, db, None, self.base)
        self.assertEqual(len(load_index(self.base / 'media_library.json')['items']), 2)
        second = FakeService(['Alpha.2014.2160p.mkv'])
        res = scrape_media(second, FakeDouban(), None, self.base)
        items = load_index(self.base / 'media_library.json')['items']
        self.assertEqual(len(items), 2)
        alpha = next(x for x in items if x['title'] == 'Alpha')
        self.assertEqual(len(alpha['files']), 2)
        self.assertEqual(alpha['source'], 'douban')
        self.assertEqual(res['scraped_groups'], 1)


if __name__ == '__main__':
    unittest.main()

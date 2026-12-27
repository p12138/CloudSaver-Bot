// mediaWall.test.ts —— P2 海报墙纯逻辑 Jest 单测
import {describe, expect, test} from '@jest/globals';
import {MediaItem} from '../../api';
import {attachProgress, filterMediaItems, seasonKeys, sourceBadge} from '../mediaWall';

function mockItem(over: Partial<MediaItem> = {}): MediaItem {
  return {
    id: 'm1', title: '星际穿越', year: '2014', type: 'movie', rate: '9.4',
    genres: ['科幻'], summary: '虫洞', actors: [], directors: [],
    duration: '', region: '', source: 'douban', source_label: '豆瓣',
    poster_key: 'abc', poster_url: '', dedupe_key: 'interstellar|2014',
    files: [{name: 'Interstellar.2014.mkv', path: '/Interstellar.2014.mkv',
      url: '/dav/Interstellar.2014.mkv', size: 100, season: null, episode: null, label: '正片'}],
    seasons: {'正片': [{name: 'Interstellar.2014.mkv', path: '/Interstellar.2014.mkv',
      url: '/dav/Interstellar.2014.mkv', size: 100, season: null, episode: null, label: '正片'}]},
    ...over,
  };
}

describe('mediaWall', () => {
  test('sourceBadge', () => {
    expect(sourceBadge('douban')).toBe('豆瓣');
    expect(sourceBadge('tmdb')).toBe('TMDB');
    expect(sourceBadge('unmatched')).toBe('待确认');
  });

  test('filter by type and source', () => {
    const items = [
      mockItem(),
      mockItem({id: 'm2', title: '三体', type: 'tv', source: 'tmdb'}),
      mockItem({id: 'm3', title: '未知', type: 'movie', source: 'unmatched'}),
    ];
    expect(filterMediaItems(items, 'all')).toHaveLength(3);
    expect(filterMediaItems(items, 'movie')).toHaveLength(2);
    expect(filterMediaItems(items, 'tv')).toHaveLength(1);
    expect(filterMediaItems(items, 'unmatched')).toHaveLength(1);
    expect(filterMediaItems(items, 'all', '', 'douban')).toHaveLength(1);
  });

  test('filter by keyword in title and filename', () => {
    const items = [mockItem(), mockItem({id: 'm2', title: '沙丘', source: 'tmdb',
      files: [{name: 'Dune.2024.mkv', path: '/Dune.2024.mkv', url: '/dav/Dune.2024.mkv',
        size: 1, season: null, episode: null, label: '正片'}], seasons: {}})];
    expect(filterMediaItems(items, 'all', '星际')).toHaveLength(1);
    expect(filterMediaItems(items, 'all', 'dune')).toHaveLength(1);
  });

  test('attachProgress and continue filter', () => {
    const items = [mockItem(), mockItem({id: 'm2', title: '沙丘', files: [
      {name: 'Dune.2024.mkv', path: '/Dune.2024.mkv', url: '/dav/Dune.2024.mkv',
        size: 1, season: null, episode: null, label: '正片'},
    ]})];
    const withP = attachProgress(items, {
      'http://127.0.0.1:5246/dav/Interstellar.2014.mkv': 42,
      '/dav/Dune.2024.mkv': 0,
    });
    expect(withP[0].progress).toBe(42);
    expect(filterMediaItems(withP, 'continue')).toHaveLength(1);
  });

  test('seasonKeys ordering', () => {
    const item = mockItem({seasons: {'S02': [], '正片': [], 'S01': []}});
    expect(seasonKeys(item)).toEqual(['正片', 'S01', 'S02']);
  });
});

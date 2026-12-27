// mediaWall.ts —— P2 海报墙筛选/季集分组/来源角标纯逻辑
import {MediaFileEntry, MediaItem} from '../api';

export type MediaFilter = 'all' | 'movie' | 'tv' | 'continue' | 'unmatched';

export const MEDIA_FILTERS: Array<{key: MediaFilter; label: string}> = [
  {key: 'all', label: '全部'},
  {key: 'movie', label: '电影'},
  {key: 'tv', label: '剧集'},
  {key: 'continue', label: '继续观看'},
  {key: 'unmatched', label: '待确认'},
];

export function sourceBadge(source: string): string {
  if (source === 'douban') return '豆瓣';
  if (source === 'tmdb') return 'TMDB';
  return '待确认';
}

export function filterMediaItems(
  items: MediaItem[], filter: MediaFilter, q = '', source = '',
): MediaItem[] {
  const kw = q.trim().toLowerCase();
  return (items || []).filter(it => {
    if (filter === 'movie' && it.type !== 'movie') return false;
    if (filter === 'tv' && it.type !== 'tv') return false;
    if (filter === 'unmatched' && it.source !== 'unmatched') return false;
    if (filter === 'continue' && !(it.progress && it.progress > 0)) return false;
    if (source && it.source !== source) return false;
    if (kw) {
      const hay = [it.title, it.year, it.summary,
        ...(it.files || []).map((f: MediaFileEntry) => f.name)].join(' ').toLowerCase();
      if (hay.indexOf(kw) < 0) return false;
    }
    return true;
  });
}

function uriVariants(uri: string): string[] {
  const s = decodeURIComponent(String(uri || ''));
  const idx = s.indexOf('/dav/');
  const rel = idx >= 0 ? s.slice(idx + 4) : '';
  return rel ? [s, rel, '/dav' + rel] : [s];
}

export function attachProgress(items: MediaItem[], progress: {[uri: string]: number}): MediaItem[] {
  const norm: {[uri: string]: number} = {};
  Object.keys(progress || {}).forEach(k => {
    const v = Number(progress[k] || 0);
    uriVariants(k).forEach(u => { if (v > (norm[u] || 0)) norm[u] = v; });
  });
  return (items || []).map(it => {
    let best = 0;
    (it.files || []).forEach(f => {
      uriVariants(f.path).concat(uriVariants(f.url)).forEach(u => {
        const t = Number(norm[u] || 0);
        if (t > best) best = t;
      });
    });
    return {...it, progress: best};
  });
}

export function seasonKeys(item: MediaItem): string[] {
  return Object.keys((item && item.seasons) || {}).sort((a, b) => {
    if (a === '正片') return -1;
    if (b === '正片') return 1;
    return a.localeCompare(b);
  });
}

export function formatTime(seconds: number): string {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  const m = Math.floor(s / 60);
  return String(m).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
}

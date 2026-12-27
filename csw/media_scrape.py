# -*- coding: utf-8 -*-
"""P2 媒体库：豆瓣优先 → TMDB 兜底刮削、海报缓存与索引落盘(无网络依赖)。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

from csw.media_files import scan_webdav_videos
from csw.media_parse import episode_label, group_key, parse_filename

INDEX_NAME = 'media_library.json'
POSTER_DIR_NAME = 'media_posters'
INDEX_VERSION = 2
POSTER_KEY_RE = re.compile(r'^[0-9a-f]{16}$')
SOURCE_LABELS = {'douban': '豆瓣', 'tmdb': 'TMDB', 'unmatched': '待确认'}
_POSTER_PREFIX = 'p2:'


def poster_key(url: str) -> str:
    return hashlib.md5((_POSTER_PREFIX + str(url or '')).encode('utf-8')).hexdigest()[:16]


def data_dirs(base=None):
    """返回 (海报目录, 索引文件)；base 为 data/ 目录，默认当前工作目录下的 data/。"""
    root = Path(base) if base is not None else Path.cwd() / 'data'
    return root / POSTER_DIR_NAME, root / INDEX_NAME


def poster_file_path(poster_dir, key: str) -> Path:
    return Path(poster_dir) / (str(key) + '.jpg')


def load_index(index_path) -> dict:
    p = Path(index_path)
    if not p.is_file():
        return {'version': INDEX_VERSION, 'items': [], 'updated_at': ''}
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            return {'version': INDEX_VERSION, 'items': [], 'updated_at': ''}
        items = data.get('items')
        if isinstance(items, dict):
            items = list(items.values())
        if not isinstance(items, list):
            items = []
        return {
            'version': INDEX_VERSION,
            'items': items,
            'updated_at': data.get('updated_at', ''),
            'stats': data.get('stats') or {},
        }
    except (OSError, ValueError, TypeError):
        return {'version': INDEX_VERSION, 'items': [], 'updated_at': ''}


def save_index(index_path, data: dict) -> str:
    p = Path(index_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        'version': INDEX_VERSION,
        'updated_at': time.time(),
        'items': list(data.get('items') or []),
        'stats': dict(data.get('stats') or {}),
    }
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(str(tmp), str(p))
    return str(p)


def _norm_title(text: str) -> str:
    return re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', str(text or '').lower())


def _score_match(row: dict, parsed: dict) -> int:
    cand = _norm_title(row.get('title'))
    want = _norm_title(parsed.get('title'))
    if not cand or not want:
        return 0
    score = 0
    if cand == want:
        score += 100
    elif want in cand or cand in want:
        score += 45
    else:
        overlap = len(set(want) & set(cand))
        score += int(35 * overlap / max(1, len(set(want))))
    ry = str(row.get('year') or '').strip()
    py = str(parsed.get('year') or '').strip()
    if py:
        score += 25 if ry == py else (-15 if ry else 0)
    return score


def _pick_best(rows, parsed: dict):
    """优先标题/年份高分；无高分时接受数据源按相关性排序的首条(兼容中英片名差异)。"""
    best, best_score, first = None, 0, None
    for row in (rows or []):
        if not isinstance(row, dict) or not str(row.get('title') or '').strip():
            continue
        if first is None:
            first = row
        sc = _score_match(row, parsed)
        if sc > best_score and sc >= 30:
            best, best_score = row, sc
    return best if best is not None else first


def _cache_poster(url: str, source: str, douban, tmdb, poster_dir) -> str:
    if not url or poster_dir is None:
        return ''
    key = poster_key(url)
    dest = poster_file_path(poster_dir, key)
    if dest.is_file() and dest.stat().st_size > 512:
        return key
    try:
        Path(poster_dir).mkdir(parents=True, exist_ok=True)
        got = ''
        if source == 'douban' and douban is not None and hasattr(douban, 'download_poster'):
            got = douban.download_poster(url, cache_dir=str(poster_dir))
        elif source == 'tmdb' and tmdb is not None and hasattr(tmdb, 'download_poster'):
            got = tmdb.download_poster(url)
        if got and Path(got).is_file():
            src = Path(got)
            if src.resolve() != dest.resolve():
                shutil.copyfile(str(src), str(dest))
            return key
    except (OSError, ValueError, TypeError):
        return ''
    return ''


def _empty_meta(parsed: dict) -> dict:
    return {
        'title': parsed.get('title') or parsed.get('raw') or '',
        'year': parsed.get('year') or '',
        'rate': '',
        'type': parsed.get('type') or 'movie',
        'genres': [], 'duration': '', 'region': '',
        'directors': [], 'actors': [], 'summary': '', 'poster_url': '',
    }


def match_metadata(parsed: dict, douban=None, tmdb=None, poster_dir=None) -> dict:
    """豆瓣 search+detail 优先；未命中或无详情回退 TMDB；再未命中标记待确认。"""
    keyword = parsed.get('title') or parsed.get('raw') or ''
    meta = None
    source = 'unmatched'

    if keyword and douban is not None:
        try:
            hits = douban.search(keyword, 8)
        except Exception:
            hits = []
        hit = _pick_best(hits, parsed)
        if hit and str(hit.get('id') or ''):
            try:
                detail = douban.detail(str(hit['id']))
            except Exception:
                detail = None
            if isinstance(detail, dict):
                types = detail.get('types') or []
                db_type = 'tv' if (parsed.get('type') == 'tv' or hit.get('type') == 'tv'
                                   or any('剧' in str(x) for x in types)) else 'movie'
                meta = {
                    'title': detail.get('title') or hit.get('title') or keyword,
                    'year': str(detail.get('year') or hit.get('year') or parsed.get('year') or ''),
                    'rate': str(detail.get('rate') or ''),
                    'type': db_type,
                    'genres': [str(x) for x in types],
                    'duration': str(detail.get('duration') or ''),
                    'region': str(detail.get('region') or ''),
                    'directors': [str(x) for x in (detail.get('directors') or [])],
                    'actors': [str(x) for x in (detail.get('actors') or [])],
                    'summary': str(hit.get('sub_title') or ''),
                    'poster_url': str(hit.get('img') or ''),
                }
                source = 'douban'

    if meta is None and keyword and tmdb is not None:
        try:
            hits = tmdb.search(keyword, 8)
        except Exception:
            hits = []
        hit = _pick_best(hits, parsed)
        if hit:
            meta = {
                'title': hit.get('title') or keyword,
                'year': str(hit.get('year') or parsed.get('year') or ''),
                'rate': str(hit.get('rate') or ''),
                'type': 'tv' if hit.get('type') == 'tv' else (parsed.get('type') or 'movie'),
                'genres': [], 'duration': '', 'region': '',
                'directors': [], 'actors': [], 'summary': '',
                'poster_url': str(hit.get('img') or ''),
            }
            source = 'tmdb'

    if meta is None:
        meta = _empty_meta(parsed)
        source = 'unmatched'

    poster = _cache_poster(meta.get('poster_url', ''), source, douban, tmdb, poster_dir)
    return {'source': source, 'meta': meta, 'poster_key': poster}


def _seasons_from_files(files: list) -> dict[str, list]:
    seasons: dict[str, list] = {}
    ordered = sorted(files, key=lambda x: (x.get('season') or 0, x.get('episode') or 0, x.get('path') or ''))
    for file in ordered:
        sk = (f"S{int(file['season']):02d}" if file.get('season') is not None else '正片')
        seasons.setdefault(sk, []).append(file)
    return seasons


def scrape_media(service, douban=None, tmdb=None, base=None,
                 path: str = '/', recursive: bool = True,
                 limit: int = 4000) -> dict:
    """扫描 /dav → 文件名解析 → 豆瓣优先/TMDB 兜底 → 海报缓存 + 索引落盘。"""
    scan = scan_webdav_videos(service, path, recursive, limit)
    poster_dir, index_path = data_dirs(base)
    old_items = load_index(index_path).get('items') or []
    scanned_paths = {str(f.get('path') or '') for f in (scan.get('items') or [])}
    kept_by_key: dict[str, dict] = {}
    for old in old_items:
        remain = [f for f in (old.get('files') or [])
                  if str(f.get('path') or '') not in scanned_paths]
        if remain:
            copy = dict(old)
            copy['files'] = remain
            copy['seasons'] = _seasons_from_files(remain)
            kept_by_key[str(old.get('dedupe_key') or old.get('id') or '')] = copy
    groups: dict[str, dict] = {}
    stats = {'douban': 0, 'tmdb': 0, 'unmatched': 0}
    rows = []

    for f in scan.get('items') or []:
        parsed = parse_filename(f.get('name') or '')
        key = group_key(parsed)
        g = groups.get(key)
        if g is None:
            g = {'parsed': parsed, 'files': []}
            groups[key] = g
        g['files'].append({
            'name': f.get('name') or '',
            'path': f.get('path') or '',
            'url': f.get('url') or '',
            'size': int(f.get('size') or 0),
            'season': parsed.get('season'),
            'episode': parsed.get('episode'),
            'label': episode_label(parsed),
        })

    items = []
    for key, g in groups.items():
        parsed = g['parsed']
        keep = kept_by_key.pop(key, None)
        if keep and keep.get('source') != 'unmatched':
            # 已刮削条目在本次范围内追加/更新文件时复用元数据，避免重复联网
            source = keep['source']
            meta = {k: keep.get(k) for k in (
                'title', 'year', 'type', 'rate', 'genres', 'duration',
                'region', 'directors', 'actors', 'summary', 'poster_url')}
            res = {'source': source, 'meta': meta, 'poster_key': keep.get('poster_key', '')}
        else:
            res = match_metadata(parsed, douban, tmdb, poster_dir)
            source = res['source']
            meta = res['meta']
        stats[source] += 1
        files = sorted((keep['files'] if keep else []) + g['files'],
                       key=lambda x: (x['season'] or 0, x['episode'] or 0, x['path']))
        seasons = _seasons_from_files(files)
        item = {
            'id': hashlib.md5(key.encode('utf-8')).hexdigest()[:12],
            'title': meta['title'],
            'year': meta['year'],
            'type': meta['type'] if source != 'unmatched' else parsed['type'],
            'rate': meta['rate'],
            'genres': meta['genres'],
            'duration': meta['duration'],
            'region': meta['region'],
            'directors': meta['directors'],
            'actors': meta['actors'],
            'summary': meta['summary'],
            'source': source,
            'source_label': SOURCE_LABELS[source],
            'poster_key': res['poster_key'],
            'poster_url': meta['poster_url'],
            'dedupe_key': key,
            'files': files,
            'seasons': seasons,
        }
        items.append(item)
        rows.append({
            'file': g['files'][0]['name'],
            'title': meta['title'] or parsed['title'],
            'source': SOURCE_LABELS[source],
        })

    items.extend(kept_by_key.values())
    items.sort(key=lambda x: (x['title'].lower(), x['year']))
    result = {
        'ok': True,
        'total_files': len(scan.get('items') or []),
        'groups': len(items),
        'scraped_groups': len(rows),
        'path': scan.get('path', path),
        'douban': stats['douban'],
        'tmdb': stats['tmdb'],
        'unmatched': stats['unmatched'],
        'rows': rows,
    }
    save_index(index_path, {'items': items, 'stats': result})
    return result


def query_items(index: dict, type: str = '', q: str = '', source: str = '') -> list:
    """海报墙聚合列表查询：按类型/关键词/来源过滤并排序。"""
    kw = str(q or '').strip().lower()
    priority = {'douban': 0, 'tmdb': 1, 'unmatched': 2}
    out = []
    for item in (index or {}).get('items') or []:
        if type and item.get('type') != type:
            continue
        if source and item.get('source') != source:
            continue
        if kw:
            hay = ' '.join([
                str(item.get('title') or ''), str(item.get('year') or ''),
                str(item.get('summary') or ''),
                *[str(f.get('name') or '') for f in (item.get('files') or [])],
            ]).lower()
            if kw not in hay:
                continue
        out.append(item)
    out.sort(key=lambda x: (priority.get(x.get('source'), 9),
                            str(x.get('title') or '').lower(), str(x.get('year') or '')))
    return out


def get_detail(index: dict, item_id: str):
    for item in (index or {}).get('items') or []:
        if str(item.get('id')) == str(item_id):
            return item
    return None

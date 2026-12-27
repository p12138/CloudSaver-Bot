"""WebDAV /dav 媒体文件扫描(纯逻辑 + 服务适配, 可单测)。"""

from __future__ import annotations

import posixpath
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

VIDEO_EXTS = frozenset({
    '.mp4', '.mkv', '.avi', '.mov', '.m2ts', '.ts', '.wmv', '.flv',
    '.webm', '.rmvb', '.mpg', '.mpeg', '.3gp', '.m4v', '.vob', '.ogv',
})
MAX_SCAN_ENTRIES = 4000


def is_video_file(name: str) -> bool:
    return posixpath.splitext(str(name or '').lower())[1] in VIDEO_EXTS


def normalize_media_path(path: str) -> str:
    s = str(path or '').replace('\\', '/').strip()
    if not s or s == '/':
        return '/'
    if s.lower().startswith('/dav/'):
        s = s[5:]
    elif s.lower() == '/dav':
        return '/'
    s = '/' + '/'.join(p for p in s.split('/') if p and p != '.')
    return s


def dav_url(path: str) -> str:
    return '/dav' + quote(normalize_media_path(path), safe='/')


def _entry_dict(item, path: str) -> dict:
    return {
        'name': getattr(item, 'name', '') or posixpath.basename(path),
        'path': path,
        'url': dav_url(path),
        'size': int(getattr(item, 'size', 0) or 0),
        'is_dir': bool(getattr(item, 'is_dir', False)),
        'fid': str(getattr(item, 'fid', '') or ''),
    }


def scan_webdav_videos(service, path: str = '/', recursive: bool = True,
                       limit: int = MAX_SCAN_ENTRIES, max_workers: int = 8) -> dict:
    """通过 WebDAVService 的缓存目录接口扫描视频文件, 不做 HTTP 自请求。"""
    base = normalize_media_path(path)
    drive = service._make_drive()
    try:
        item = service._stat_cached(drive, base)
    except Exception:
        item = None
    children = []
    if item is None:
        if base != '/':
            return {'path': base, 'items': [], 'dirs': [], 'count': 0, 'error': '路径不存在'}
        children = service._list_dir_cached(drive, '0')
    else:
        if not getattr(item, 'is_dir', False):
            d = _entry_dict(item, base)
            ok = is_video_file(d['name'])
            return {'path': base, 'items': [d] if ok else [], 'dirs': [],
                    'count': 1 if ok else 0}
        children = service._list_dir_cached(drive, getattr(item, 'fid', '0'))

    videos = []
    dirs = []
    pending = []
    seen_videos = set()
    seen_dirs = set()
    seen_fids = {str(getattr(item, 'fid', '0') or '0')}

    def add_children(parent_path: str, kids):
        for child in kids:
            cp = posixpath.join(parent_path, child.name)
            if getattr(child, 'is_dir', False):
                # 夸克云共享目录可能返回同名重复条目；按路径与 fid 去重，
                # 避免前端 React key 冲突及重复递归列目录。
                if cp in seen_dirs:
                    continue
                seen_dirs.add(cp)
                dirs.append(_entry_dict(child, cp))
                fid = str(getattr(child, 'fid', '0') or '0')
                if recursive and fid and fid not in seen_fids:
                    seen_fids.add(fid)
                    pending.append((cp, child))
            elif is_video_file(child.name):
                if cp in seen_videos:
                    continue
                seen_videos.add(cp)
                videos.append(_entry_dict(child, cp))
            if len(videos) + len(dirs) >= limit:
                return False
        return True

    add_children(base, children)
    workers = max(1, min(int(max_workers or 1), 16))

    def _list_one(entry):
        dp, di = entry
        try:
            return dp, service._list_dir_cached(drive, getattr(di, 'fid', '0'))
        except Exception:
            return dp, []

    while pending and len(videos) + len(dirs) < limit:
        batch, pending = pending[:workers], pending[workers:]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for dp, kids in pool.map(_list_one, batch):
                if len(videos) + len(dirs) >= limit:
                    break
                add_children(dp, kids)

    videos.sort(key=lambda x: x['path'].lower())
    dirs.sort(key=lambda x: x['path'].lower())
    return {'path': base, 'items': videos, 'dirs': dirs, 'count': len(videos)}

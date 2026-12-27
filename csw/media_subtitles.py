"""WebDAV 同目录字幕发现与匹配(纯逻辑 + 服务适配, 可单测)。"""

from __future__ import annotations

import posixpath

from .media_files import dav_url, normalize_media_path

SUBTITLE_MIMES = {
    '.srt': 'application/x-subrip',
    '.vtt': 'text/vtt',
    '.ttml': 'application/ttml+xml',
    '.dfxp': 'application/ttml+xml',
}
MAX_SUBTITLES = 24
_LANG_RULES = (
    (('zh', 'chs', 'cht', 'cn', 'sc', 'tc', '中文', '简', '繁'), 'zh'),
    (('en', 'eng', '英文'), 'en'),
    (('ja', 'jpn', '日文', '日语'), 'ja'),
    (('ko', 'kor', '韩文', '韩语'), 'ko'),
)
_LANG_ORDER = {'zh': 0, 'en': 1, 'ja': 2, 'ko': 3}


def subtitle_mime(name: str) -> str:
    return SUBTITLE_MIMES.get(posixpath.splitext(str(name or '').lower())[1], '')


def is_subtitle_file(name: str) -> bool:
    return bool(subtitle_mime(name))


def detect_language(name: str) -> str:
    s = str(name or '').lower()
    for keys, lang in _LANG_RULES:
        for k in keys:
            if k in s:
                return lang
    return 'en'


def _is_sibling_stem(video_stem: str, sub_stem: str) -> bool:
    if sub_stem == video_stem:
        return True
    if not sub_stem.startswith(video_stem):
        return False
    tail = sub_stem[len(video_stem):]
    return bool(tail) and len(tail) <= 12 and tail[0] in '._- '


def match_sibling_subtitles(names, video_path: str, mode: str = 'same') -> list[dict]:
    """从同目录文件名列表中挑出可挂载字幕(SRT/VTT/TTML)。"""
    base = normalize_media_path(video_path)
    folder = posixpath.dirname(base)
    video_stem = posixpath.splitext(posixpath.basename(base))[0].lower()
    mode = 'all' if mode == 'all' else ('off' if mode == 'off' else 'same')
    if mode == 'off':
        return []
    rows = []
    for raw in names or []:
        name = str(getattr(raw, 'name', raw) or '')
        if not is_subtitle_file(name):
            continue
        stem = posixpath.splitext(name)[0].lower()
        exact = stem == video_stem
        sibling = _is_sibling_stem(video_stem, stem)
        if mode == 'same' and not sibling:
            continue
        full = posixpath.join(folder, name)
        mime = subtitle_mime(name)
        rows.append({
            'name': name,
            'path': full,
            'url': dav_url(full),
            'title': name,
            'language': detect_language(name),
            'type': mime,
            'match': 'exact' if exact else ('sibling' if sibling else 'dir'),
        })
    rows.sort(key=lambda r: (
        0 if r['match'] == 'exact' else 1 if r['match'] == 'sibling' else 2,
        _LANG_ORDER.get(r['language'], 9),
        r['name'].lower(),
    ))
    return rows[:MAX_SUBTITLES]


def list_webdav_subtitles(service, path: str, mode: str = 'same') -> dict:
    """通过 WebDAVService 缓存目录接口列出同目录字幕。"""
    base = normalize_media_path(path)
    if mode == 'off':
        return {'path': base, 'mode': 'off', 'items': [], 'count': 0}
    parent = posixpath.dirname(base)
    drive = service._make_drive()
    try:
        item = service._stat_cached(drive, parent)
    except Exception:
        item = None
    fid = getattr(item, 'fid', '0') if item is not None else '0'
    try:
        kids = service._list_dir_cached(drive, fid)
    except Exception:
        kids = []
    names = [getattr(k, 'name', '') for k in kids if not getattr(k, 'is_dir', False)]
    rows = match_sibling_subtitles(names, base, mode)
    return {'path': base, 'mode': mode, 'items': rows, 'count': len(rows)}

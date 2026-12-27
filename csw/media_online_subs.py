# -*- coding: utf-8 -*-
"""F16 在线字幕检索（中文源优先，可插拔 + 优雅降级；纯逻辑可单测）。"""
from __future__ import annotations

import json
import posixpath
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
TIMEOUT = 8.0
MAX_RESULTS = 20

# 中文源优先：射手按文件哈希匹配，字幕库按关键词检索；均可注入 transport 单测。
SOURCES = [
    {'id': 'shooter', 'name': '射手网', 'kind': 'hash',
     'url': 'https://www.shooter.cn/api/subapi.php', 'site': 'https://www.shooter.cn/'},
    {'id': 'subhd', 'name': '字幕库 SubHD', 'kind': 'keyword',
     'url': 'https://www.subhd.com', 'site': 'https://www.subhd.com/'},
]

_NOISE = re.compile(
    r'(?i)[\s._\-\[\]\(\)]*(4k|uhd|2160p|1080p|720p|hdr10\+?|hdr|dolby|dv|hevc|x265|h265|'
    r'blu\s?ray|remux|web\s?dl|imax|atmos|dts|aac|60fps|双音轨|国语|中英|'
    r'(?:19|20)\d{2}|\d{4}[\s._-]?\d{2}[\s._-]?\d{2}).*$'
)

def clean_query(query: str, video_path: str = '') -> str:
    """从搜索词或视频路径提取可检索的中文/英文片名（统一去除年份与画质标签）。"""
    raw = str(query or '').strip()
    if not raw and video_path:
        raw = posixpath.splitext(posixpath.basename(str(video_path)))[0]
    raw = raw.replace('\\', '/').strip('/')
    raw = _NOISE.sub('', raw)
    raw = re.sub(r'[\s._\-]+', ' ', raw).strip()
    return raw[:120]


def detect_lang(text: str) -> str:
    s = str(text or '').lower()
    if any(k in s for k in ('繁', 'cht', 'tc', 'zh-tw', 'zh-hk')):
        return 'zh-tw'
    if any(k in s for k in ('中', '简', 'chs', 'zh-cn', '国语', 'chinese')):
        return 'zh'
    if any(k in s for k in ('英', 'en', 'english')):
        return 'en'
    if any(k in s for k in ('日', 'ja', 'japanese')):
        return 'ja'
    if any(k in s for k in ('韩', 'ko', 'korean')):
        return 'ko'
    return 'zh'


def _http(transport, method: str, url: str, *, data=None, headers=None,
          timeout: float = TIMEOUT) -> bytes:
    hdr = {'User-Agent': UA, **(headers or {})}
    if transport is not None:
        out = transport(method, url, data=data, headers=hdr, timeout=timeout)
        return out if isinstance(out, bytes) else str(out).encode('utf-8', 'replace')
    req = urllib.request.Request(url, data=data, headers=hdr, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def parse_shooter_xml(raw: bytes, site: str = 'https://www.shooter.cn/') -> list[dict]:
    """解析射手 subapi.php XML：<File><Desc><Lang> 与 <Link>。"""
    text = raw.decode('utf-8', 'replace').strip()
    if not text or text in ('\ufffd', '\xff'):
        return []
    root = ET.fromstring(text)
    rows = []
    for node in root.findall('.//File'):
        desc = node.find('Desc')
        lang = (desc.findtext('Lang') if desc is not None else '') or ''
        links = [(l.text or '').strip() for l in node.findall('Link') if (l.text or '').strip()]
        if not links:
            continue
        url = links[0]
        if url.startswith('//'):
            url = 'https:' + url
        elif url.startswith('/'):
            url = site.rstrip('/') + url
        elif not url.lower().startswith('http'):
            url = site.rstrip('/') + '/' + url.lstrip('/')
        ext = '.vtt' if url.lower().split('?')[0].endswith('.vtt') else '.srt'
        rows.append({
            'source': 'shooter', 'source_name': '射手网',
            'title': lang or '中文字幕', 'language': detect_lang(lang or 'zh'),
            'format': 'vtt' if ext == '.vtt' else 'srt', 'url': url,
        })
    return rows


def parse_subhd_html(raw: bytes, base: str = 'https://www.subhd.com') -> list[dict]:
    """保守解析字幕库搜索页中的 /detail/<id> 结果链接。"""
    html = raw.decode('utf-8', 'replace')
    rows = []
    seen = set()
    for m in re.finditer(r'<a[^>]+href=["\'](/detail/\d+[^"\']*)["\'][^>]*>([\s\S]*?)</a>', html, re.I):
        href, label = m.group(1), re.sub(r'<[^>]+>', '', m.group(2))
        label = re.sub(r'\s+', ' ', label).strip()
        if not label or href in seen:
            continue
        seen.add(href)
        rows.append({
            'source': 'subhd', 'source_name': '字幕库 SubHD',
            'title': label[:100], 'language': detect_lang(label),
            'format': 'srt', 'url': base.rstrip('/') + href, 'detail': True,
        })
    return rows


def search_online_subtitles(query: str, video_path: str = '', size: int = 0,
                            sources=None, transport=None) -> dict:
    """按源顺序检索；单个源失败不影响其他源，全部不可达时返回明确状态。"""
    q = clean_query(query, video_path)
    items: list[dict] = []
    states = []
    fname = posixpath.basename(str(video_path or q or 'video.mp4'))
    for src in (sources if sources is not None else SOURCES):
        sid = src.get('id', 'custom')
        try:
            if src.get('kind') == 'hash':
                info = json.dumps([{'path': fname, 'hash': '', 'length': int(size or 0)}])
                body = urllib.parse.urlencode({'fileinfo': info}).encode('utf-8')
                raw = _http(transport, 'POST', src['url'], data=body,
                            headers={'Content-Type': 'application/x-www-form-urlencoded',
                                     'Referer': src.get('site', src['url'])})
                rows = parse_shooter_xml(raw, src.get('site', src['url']))
            else:
                url = src['url'].rstrip('/') + '/search/' + urllib.parse.quote(q)
                raw = _http(transport, 'GET', url,
                            headers={'Referer': src.get('site', src['url'])})
                rows = parse_subhd_html(raw, src['url'])
            states.append({'id': sid, 'name': src.get('name', sid),
                           'ok': True, 'count': len(rows)})
            items.extend(rows)
        except Exception as exc:
            states.append({'id': sid, 'name': src.get('name', sid),
                           'ok': False, 'count': 0, 'error': str(exc)[:120]})
    dedup = []
    seen = set()
    for row in items:
        key = row.get('url') or (row.get('source'), row.get('title'))
        if key in seen:
            continue
        seen.add(key)
        dedup.append(row)
    return {'query': q, 'items': dedup[:MAX_RESULTS],
            'sources': states, 'count': len(dedup[:MAX_RESULTS])}


def download_subtitle(url: str, transport=None) -> bytes:
    """下载单个字幕正文；拒绝压缩包与超大文件。"""
    raw = _http(transport, 'GET', url, headers={'Referer': 'https://www.subhd.com/'})
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    if raw[:2] == b'PK' or raw[:3] == b'Rar':
        raise ValueError('该字幕为压缩包，暂不支持自动解压')
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError('字幕文件超过 2MB 上限')
    if not raw.strip():
        raise ValueError('字幕内容为空')
    return raw


def subtitle_filename(video_path: str, item: dict) -> str:
    """生成与视频同名的兄弟字幕文件名，供 F14 同名自动挂载命中。"""
    stem = posixpath.splitext(posixpath.basename(str(video_path or 'video.mp4')))[0]
    lang = re.sub(r'[^a-zA-Z0-9_-]', '', str(item.get('language') or 'zh').lower())[:8] or 'zh'
    ext = '.vtt' if str(item.get('format') or '').lower() == 'vtt' else '.srt'
    return stem + '.' + lang + ext

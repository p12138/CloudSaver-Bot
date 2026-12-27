# -*- coding: utf-8 -*-
"""P2 媒体库：视频文件名解析(纯函数, 不联网)。"""
from __future__ import annotations

import posixpath
import re

_BRACKET_TAG = re.compile(r'[\[\(【（][^\]\)】）]{0,40}[\]\)】）]')
_QUALITY_TAG = re.compile(
    r'(?i)(?:2160p|1080p|720p|480p|4k|8k|hdr10\+?|hdr|sdr|dolby|atmos|'
    r'hevc|h\.?265|h\.?264|x264|x265|avc|web-?dl|blu-?ray|bdrip|remux|'
    r'webrip|hdtv|dvdrip|10bit|8bit|60fps|uhd|2audio|multi-?audio|'
    r'dts-?hd(?:[.\s-]*ma)?|truehd|ddp|ac3|exthd|(?<![0-9])(?:5|7)\.1(?![0-9])|(?<![0-9])2\.0(?![0-9])|'
    r'同步|国语|中英|双语|国配)'
)
_YEAR_RE = re.compile(r'(?<!\d)(19\d{2}|20\d{2})(?!\d)')
_SEASON_EP_RE = re.compile(r'(?i)(?:^|[\s._\-\[])S(\d{1,2})\s*E(\d{1,3})(?:$|[\s._\-\]])')
_CN_SEASON_RE = re.compile(r'第\s*(\d{1,2})\s*季')
_CN_EP_RE = re.compile(r'第\s*(\d{1,3})\s*集')
_EN_EP_RE = re.compile(r'(?i)(?:^|[\s._\-])E(?:P)?(\d{1,3})(?:$|[\s._\-])')
_TAIL_NUM_RE = re.compile(r'(?:^|[\s._\-])(\d{1,3})$')
_SEP_RE = re.compile(r'[._]+')
_SPACE_RE = re.compile(r'\s+')
_DEDUP_RE = re.compile(r'[^a-z0-9\u4e00-\u9fff]+')


def _clean_fragment(text: str) -> str:
    s = _SEP_RE.sub(' ', str(text or ''))
    s = _SPACE_RE.sub(' ', s).strip(' -_[]().,·')
    return s.strip()


def _drop_quality(match) -> str:
    _QUALITY_TAGS.append(match.group(0))
    return ' '


_QUALITY_TAGS: list[str] = []


def parse_filename(name: str) -> dict:
    """从视频文件名抽取 title / year / season / episode / type。"""
    raw = str(name or '').strip()
    stem = posixpath.splitext(posixpath.basename(raw.replace('\\', '/')))[0]
    tags: list[str] = []

    def strip_tag(match):
        tags.append(match.group(0).strip('[]()【】（）'))
        return ' '

    text = _BRACKET_TAG.sub(strip_tag, stem)
    _QUALITY_TAGS.clear()
    # 末尾质量标签之后的残留通常是发布组(-beAst 等)，不作为片名参与刮削
    quality_matches = list(_QUALITY_TAG.finditer(text))
    if quality_matches and quality_matches[-1].end() >= len(text) - 24:
        text = text[:quality_matches[-1].end()]
    text = _QUALITY_TAG.sub(_drop_quality, text)
    tags.extend(_QUALITY_TAGS)

    year = ''
    season = None
    episode = None

    years = list(_YEAR_RE.finditer(text))
    if years:
        y = years[-1]
        year = y.group(1)
        text = text[:y.start()] + ' ' + text[y.end():]

    m = _SEASON_EP_RE.search(text)
    if m:
        season, episode = int(m.group(1)), int(m.group(2))
        text = text[:m.start()] + ' ' + text[m.end():]
    else:
        cn = _CN_EP_RE.search(text)
        if cn:
            episode = int(cn.group(1))
            text = text[:cn.start()] + ' ' + text[cn.end():]
            sm = _CN_SEASON_RE.search(text)
            if sm:
                season = int(sm.group(1))
                text = text[:sm.start()] + ' ' + text[sm.end():]
        else:
            en = _EN_EP_RE.search(text)
            if en:
                episode = int(en.group(1))
                text = text[:en.start()] + ' ' + text[en.end():]
            else:
                tail = _TAIL_NUM_RE.search(text)
                if tail and _clean_fragment(text[:tail.start()]):
                    episode = int(tail.group(1))
                    text = text[:tail.start()]

    title = _clean_fragment(text)
    if not title:
        title = _clean_fragment(stem) or stem

    return {
        'title': title,
        'year': year,
        'season': season,
        'episode': episode,
        'type': 'tv' if (season is not None or episode is not None) else 'movie',
        'tags': list(dict.fromkeys(tags)),
        'raw': stem,
    }


def group_key(parsed: dict) -> str:
    """同一影片(标题+年份)的去重聚合键。"""
    t = _DEDUP_RE.sub('-', str(parsed.get('title') or '').lower()).strip('-')
    return f"{t}|{parsed.get('year') or ''}"


def episode_label(parsed: dict) -> str:
    """用于选集列表的季集标签。"""
    s = parsed.get('season')
    e = parsed.get('episode')
    if s is not None and e is not None:
        return f"S{int(s):02d}E{int(e):02d}"
    if e is not None:
        return f"第{int(e):02d}集"
    return '正片'

"""把资源标题解析成卡片上要显示的小标签：画质、集数、体积。"""

from __future__ import annotations

import re

# 命中顺序即展示优先级：先画质档位，再特性
_QUALITY_RULES: tuple[tuple[str, str], ...] = (
    ("4K", r"4k|2160|uhd"),
    ("1080P", r"1080|fhd|全高清"),
    ("720P", r"720p?"),
    ("蓝光", r"蓝光|blu-?ray|bd(?:iso|mv|rip)?\b|原盘"),
    ("HDR", r"hdr|杜比视界|dolby\s*vision"),
    ("杜比", r"杜比|dolby(?!\s*vision)|atmos|dts"),
    ("高码", r"高码|hevc|h\.?265|x265"),
)

_EPISODE_PATTERNS = (
    re.compile(r"全\s*(\d{1,4})\s*集"),
    re.compile(r"(\d{1,4})\s*集\s*(?:全|完)?"),
    re.compile(r"S\d{1,2}\s*E(\d{1,3})\s*[-~—]\s*E?(\d{1,3})", re.I),
)

_MAX_TAGS = 3


def quality_tags(title: str) -> list[str]:
    """从标题里抽画质标签，最多 3 个；都认不出就返回「画质未知」。"""
    text = (title or "").lower()
    tags: list[str] = []
    for label, pattern in _QUALITY_RULES:
        if label in tags:
            continue
        if re.search(pattern, text):
            tags.append(label)
        if len(tags) >= _MAX_TAGS:
            break
    # 标题和文件名常常一个说 4K 一个说 1080p，只保留高的那个
    if "4K" in tags:
        tags = [tag for tag in tags if tag not in ("1080P", "720P")]
    elif "1080P" in tags:
        tags = [tag for tag in tags if tag != "720P"]
    return tags or ["画质未知"]


def episode_count(title: str) -> int | None:
    """猜标题里的集数，猜不出返回 None。"""
    text = title or ""
    for pattern in _EPISODE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        groups = [g for g in match.groups() if g]
        try:
            if len(groups) == 2:  # S01E01-E26 这种区间
                start, end = int(groups[0]), int(groups[1])
                if end >= start:
                    return end - start + 1
            else:
                value = int(groups[0])
                if 1 <= value <= 999:
                    return value
        except (TypeError, ValueError):
            continue
    return None


def format_size(size_bytes: int | None) -> str:
    """字节数转成人话：41.2 GB / 1.3 TB / 860 MB。"""
    if not size_bytes or size_bytes <= 0:
        return ""
    value = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "GB" and value >= 1024:
                return f"{value / 1024:.1f} TB"
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


_GB = 1024**3
_MB = 1024**2


def size_quality(size_bytes: int | None, file_count: int | None) -> str:
    """标题和文件名都没写画质时，用「单个文件多大」反推档位。"""
    if not size_bytes or not file_count:
        return ""
    per_file = size_bytes / file_count
    if per_file >= 1.2 * _GB:
        return "4K"
    if per_file >= 420 * _MB:
        return "1080P"
    if per_file >= 160 * _MB:
        return "720P"
    return ""


def resolve_tags(
    title: str,
    extra_text: str = "",
    size_bytes: int | None = None,
    file_count: int | None = None,
) -> list[str]:
    """标题/文件名认不出画质就退回体积推断，实在不知道才标「画质未知」。"""
    tags = quality_tags(f"{title} {extra_text or ''}")
    if tags == ["画质未知"]:
        guess = size_quality(size_bytes, file_count)
        if guess:
            return [guess]
    return tags


def card_meta(size_bytes: int | None, episodes: int | None, files: int | None) -> str:
    """卡片底部那行：46 集 · 共 41.2 GB。"""
    parts: list[str] = []
    if episodes:
        parts.append(f"{episodes} 集")
    elif files:
        parts.append(f"{files} 个文件")
    size_text = format_size(size_bytes)
    if size_text:
        parts.append(f"共 {size_text}")
    return " · ".join(parts) or "体积未知"


def card_note(
    size_bytes: int | None,
    episodes: int | None,
    files: int | None,
    published: str = "",
) -> str:
    """版本行底部那行：体积已经在右侧单独显示，这里只留集数/文件数与日期。"""
    parts: list[str] = []
    if episodes:
        parts.append(f"{episodes} 集")
    elif files:
        parts.append(f"{files} 个文件")
    if published:
        parts.append(published[:10])
    return " · ".join(parts) or "体积未知"

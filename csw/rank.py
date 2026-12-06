"""资源标题与片名的相关性打分，用于交互式搜片的候选排序。"""

from __future__ import annotations

import re

# 蹭关键词的杂项内容（仅当片名不是标题主体时才降权）
NOISE_WORDS = (
    "短剧",
    "有声书",
    "解读",
    "解说",
    "影评",
    "音乐",
    "专辑",
    "原声",
    "花絮",
    "预告",
    "wav",
    "cue",
    "flac",
    "mv",
)

QUALITY_WORDS = (
    "4k",
    "2160",
    "1080",
    "蓝光",
    "原盘",
    "remux",
    "hdr",
    "杜比",
    "全集",
    "完结",
    "webdl",
)

_YEAR = re.compile(r"(?:19|20)\d{2}")


def norm_text(text: str) -> str:
    """只保留中文、字母、数字，消除空格与标点差异。"""
    return "".join(
        ch for ch in (text or "").lower() if ch.isalnum() or "\u4e00" <= ch <= "\u9fff"
    )


def score_title(title: str, cores: list[str], year: str | None = None) -> int | None:
    """返回标题与片名的匹配分数；标题完全不含任何片名时返回 None。"""
    t = norm_text(title)
    if not t:
        return None
    best: int | None = None
    for core in cores:
        c = norm_text(core)
        if not c or c not in t:
            continue
        score = 0
        starts_with_core = t.startswith(c)
        if starts_with_core:
            score += 100
        elif t.find(c) <= 8:
            score += 60

        if year and str(year) in t:
            score += 40
        if any(word in t for word in QUALITY_WORDS):
            score += 30

        # 片名不是标题主体，却带短剧/音频等杂项特征：视为蹭关键词
        if not starts_with_core and any(word in t for word in NOISE_WORDS):
            score -= 120

        found_years = set(_YEAR.findall(t))
        if year and found_years and str(year) not in found_years:
            score -= 60

        best = score if best is None else max(best, score)
    return best


def rank_items(items, cores: list[str], year: str | None = None, limit: int = 6):
    """按相关性排序取前 limit 条；全为负分时退回原始顺序，避免空结果。"""
    scored = []
    for item in items:
        score = score_title(getattr(item, "title", ""), cores, year)
        if score is not None:
            scored.append((score, item))
    if not scored:
        return []

    kept = [pair for pair in scored if pair[0] >= 0] or scored
    # 先按发布时间倒序，再按分数稳定排序，实现「分数优先、时间次级」
    kept.sort(key=lambda pair: getattr(pair[1], "published", "") or "", reverse=True)
    kept.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in kept[:limit]]

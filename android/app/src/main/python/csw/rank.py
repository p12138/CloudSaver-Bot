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

# 片名后面紧跟这些词，仍属同一部片子的不同版本/画质说法
BENIGN_TAIL = (
    "剧版", "电视剧", "真人版", "动画版", "臻彩", "高码", "蓝光", "原盘",
    "杜比", "国语", "粤语", "沪语", "双语", "中字", "内封", "内嵌", "系列",
    "全集", "完结", "特别版", "导演", "加长", "重制", "修复", "珍藏", "收藏",
    "高清", "超清", "无水印", "未删减", "无删减", "两", "全", "第", "共", "更新",
    "remux", "web", "hdr", "sdr", "imax",
)

_YEAR = re.compile(r"(?:19|20)\d{2}")
_EPISODE = re.compile(r"^\d{1,4}(?:集|话|期|回)")
_PART_ONE = re.compile(r"^第?[一1](?:部|季|集)")
_RESOLUTION = re.compile(r"^(?:(?:2160|1080|720|480)p|[248]k|\d{1,3}帧)")
_SEQUEL = re.compile(
    r"^(?:\d{1,2}[部季集]|\d|第[一二三四五六七八九\d]{1,2}[部季集]"
    r"|[二三四五六七八九][部季集]|(?:ii|iii|iv)\b)"
)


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
        pos = t.find(c)
        tail = t[pos + len(c):]
        guarded = (
            _YEAR.match(tail)
            or _EPISODE.match(tail)
            or _PART_ONE.match(tail)
            or _RESOLUTION.match(tail)
        )
        penalised = False
        if not guarded and _SEQUEL.match(tail):
            score -= 90
            penalised = True
        elif re.match(r"^(?:之|外传|前传|后传|番外)", tail):
            score -= 70
            penalised = True
        if (
            not penalised
            and tail
            and "\u4e00" <= tail[0] <= "\u9fff"
            and not tail.startswith(BENIGN_TAIL)
        ):
            score -= 60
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

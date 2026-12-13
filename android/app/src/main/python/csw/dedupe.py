"""同一份资源的多次分享合并：按归一化标题去重，优先保留可用的那条。"""

from __future__ import annotations

from csw.rank import norm_text
from csw.utils import display_title


def dedupe_key(title: str) -> str:
    """去掉书名号/括号/空格/发布者尾巴后的标题，用于判断是否同一份资源。"""
    return norm_text(display_title(title or ""))


def merge_pairs(pairs):
    """按标题分组，每组留最可用的代表，组顺序按首次出现位置保留。"""
    merged = []
    positions = {}
    priorities = []

    for pair in pairs:
        item, info = pair
        key = dedupe_key(getattr(item, "title", ""))
        alive = getattr(info, "alive", None)
        priority = 2 if alive is True else 0 if alive is False else 1
        if key not in positions:
            positions[key] = len(merged)
            merged.append(pair)
            priorities.append(priority)
        else:
            index = positions[key]
            if priority > priorities[index]:
                merged[index] = pair
                priorities[index] = priority
    return merged

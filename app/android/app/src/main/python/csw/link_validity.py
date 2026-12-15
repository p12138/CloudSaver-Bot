# -*- coding: utf-8 -*-
"""搜索结果链接有效性缓存。

后端 search_items 在每次搜索时已用 QuarkShareProbe 实测每条链接并返回 dead 字段；
本模块把探测结果按 uid 落盘缓存，用于：
1) 搜索探测超时（dead 未知）时回退到上次已知结果；
2) App 展示「有效 / 失效 / 未检测」时带上检测时间。
参考 cloud.fnfwq.xyz 的 cloud_link_validity_cache_v1 思路。
"""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

_CACHE = Path(tempfile.gettempdir()) / "csb_link_validity.json"
_TTL = 6 * 3600  # 6 小时


def _load() -> dict:
    try:
        return json.loads(_CACHE.read_text(encoding="utf-8")) if _CACHE.exists() else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    try:
        _CACHE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def update(results: list[dict]) -> None:
    """把一次搜索结果里的 dead 状态写进缓存（True=有效 False=失效 None=未知跳过）。"""
    cache = _load()
    now = int(time.time())
    for item in results or []:
        uid = str(item.get("uid") or item.get("url") or "")
        dead = item.get("dead")
        if not uid or dead is None:
            continue
        cache[uid] = {"alive": not dead, "ts": now}
    _save(cache)


def annotate(results: list[dict]) -> list[dict]:
    """给结果补 validity 字段（有效/失效/未检测）与 checked_at。
    dead 字段优先；dead 未知时查缓存，缓存过期则标未检测。"""
    cache = _load()
    now = int(time.time())
    out = []
    for item in results or []:
        row = dict(item)
        uid = str(row.get("uid") or row.get("url") or "")
        dead = row.get("dead")
        cached = cache.get(uid)
        if dead is True:
            validity, checked = "失效", now
        elif dead is False:
            validity, checked = "有效", now
        elif cached and now - int(cached.get("ts", 0)) <= _TTL:
            validity = "有效" if cached.get("alive") else "失效"
            checked = int(cached.get("ts", 0))
            row["dead"] = not cached.get("alive")
        else:
            validity, checked = "未检测", 0
        row["validity"] = validity
        row["checked_at"] = checked
        out.append(row)
    return out

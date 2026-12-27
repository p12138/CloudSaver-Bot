# -*- coding: utf-8 -*-
"""P3 媒体状态：播放进度回写 + 单片 F06 片头片尾配置(纯 stdlib, 可单测)。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from urllib.parse import unquote

from csw.media_files import normalize_media_path

STATE_NAME = "media_state.json"
STATE_VERSION = 2
NEAR_END_SECONDS = 5


def state_path(base=None) -> Path:
    root = Path(base) if base is not None else Path.cwd() / "data"
    return root / STATE_NAME


def _norm_key(path) -> str:
    return normalize_media_path(unquote(str(path or '')))


def _clamp_seconds(value) -> float:
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, round(v, 1)) if v == v else 0.0


def load_state(path) -> dict:
    p = Path(path)
    empty = {"version": STATE_VERSION, "progress": {}, "skip": {}, "updated_at": ""}
    if not p.is_file():
        return empty
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return empty
        prog = data.get("progress")
        skip = data.get("skip")
        return {
            "version": STATE_VERSION,
            "progress": prog if isinstance(prog, dict) else {},
            "skip": skip if isinstance(skip, dict) else {},
            "updated_at": data.get("updated_at", ""),
        }
    except (OSError, ValueError, TypeError):
        return empty


def save_state(path, data: dict) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": STATE_VERSION,
        "updated_at": time.time(),
        "progress": dict(data.get("progress") or {}),
        "skip": dict(data.get("skip") or {}),
    }
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(p))
    return str(p)


def state_summary(state: dict) -> dict:
    return {
        "progress_count": len((state or {}).get("progress") or {}),
        "skip_count": len((state or {}).get("skip") or {}),
    }


def clear_progress(state: dict, path: str) -> dict:
    key = _norm_key(path)
    (state.setdefault("progress", {})).pop(key, None)
    return state


def set_progress(state: dict, path: str, time_sec, duration=0) -> dict:
    """按规范化 /dav 路径写入进度；time<=0 或临近结尾视为清空。"""
    key = _norm_key(path)
    if not key or key == "/":
        return state
    t = _clamp_seconds(time_sec)
    dur = _clamp_seconds(duration)
    if t <= 0 or (dur > 0 and t >= dur - NEAR_END_SECONDS):
        return clear_progress(state, key)
    state.setdefault("progress", {})[key] = {
        "time": t,
        "duration": dur,
        "updated_at": time.time(),
    }
    return state


def progress_of(state: dict, path: str):
    return (state or {}).get("progress", {}).get(_norm_key(path))


def clear_skip(state: dict, path: str) -> dict:
    key = _norm_key(path)
    (state.setdefault("skip", {})).pop(key, None)
    return state


def set_skip(state: dict, path: str, intro_end=0, outro_start=0, auto_skip=True) -> dict:
    key = _norm_key(path)
    if not key or key == "/":
        return state
    intro = max(0, int(intro_end or 0))
    outro = max(0, int(outro_start or 0))
    if intro <= 0 and outro <= 0:
        return clear_skip(state, key)
    state.setdefault("skip", {})[key] = {
        "introEnd": intro,
        "outroStart": outro,
        "autoSkip": bool(auto_skip),
        "updated_at": time.time(),
    }
    return state


def skip_of(state: dict, path: str):
    return (state or {}).get("skip", {}).get(_norm_key(path))


def progress_percent(record: dict) -> int:
    if not isinstance(record, dict):
        return 0
    dur = _clamp_seconds(record.get("duration"))
    t = _clamp_seconds(record.get("time"))
    if dur <= 0 or t <= 0:
        return 0
    return max(0, min(100, round(t / dur * 100)))


def _file_records(state: dict, section: str, f: dict) -> list:
    bucket = (state or {}).get(section) or {}
    out = []
    for cand in (f.get("path"), f.get("url")):
        rec = bucket.get(_norm_key(cand))
        if isinstance(rec, dict) and rec not in out:
            out.append(rec)
    return out


def merge_progress(items: list, state: dict) -> list:
    """把 state.progress 合并进海报墙 item：取该片所有文件中最大有效进度。"""
    prog = (state or {}).get("progress") or {}
    if not prog:
        return items
    out = []
    for item in items or []:
        row = dict(item)
        best = None
        for f in row.get("files") or []:
            for rec in _file_records(state, "progress", f):
                if best is None or _clamp_seconds(rec.get("time")) > _clamp_seconds(best.get("time")):
                    best = rec
        if best is not None:
            row["progress"] = _clamp_seconds(best.get("time"))
            row["progress_pct"] = progress_percent(best)
        out.append(row)
    return out


def merge_skip(items: list, state: dict) -> list:
    """把单片 F06 配置合并进 item，供详情页显示来源角标。"""
    sk = (state or {}).get("skip") or {}
    if not sk:
        return items
    out = []
    for item in items or []:
        row = dict(item)
        found = None
        for f in row.get("files") or []:
            recs = _file_records(state, "skip", f)
            if recs:
                found = recs[0]
                break
        row["skip"] = found
        out.append(row)
    return out

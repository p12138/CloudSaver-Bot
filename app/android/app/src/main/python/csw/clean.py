"""Pure helpers for identifying and summarizing junk files."""

from __future__ import annotations

import posixpath
import re
import unicodedata
from collections import Counter

JUNK_EXTS = (".nfo", ".url", ".htm", ".html", ".db", ".log")
CLEANABLE_EXTS = (".nfo", ".url", ".htm", ".html", ".db", ".log", ".txt")
DELETE_FILES_PER_SECOND = 1.5
CLEAN_PROGRESS_PATTERN = (
    r"^(?:还没(?:删除|清理)?(?:完成|删完|删好|好)(?:吗|么|没|呢)?[？?]?|"
    r"(?:清理|删除)?(?:进度|到哪了|到哪|还差多少|还要多久|多久好|完成了吗|删完了吗|删好了吗|好了吗)[？?]?|"
    r"(?:清理|清|删除|删)(?:完了|好了|完|没完)(?:吗|么|没|呢)?[？?]?)$"
)
_CLEAN_ACTION_RE = re.compile(r"^(?:清理|清掉|清除|删除|删掉|扫描|扫)")
_CLEAN_EXT_RE = re.compile(
    r"(?:后缀(?:为|是)?\s*)?\.?([A-Za-z0-9]{1,6})\s*(?:的)?\s*(?:后缀|文件)?",
    re.IGNORECASE,
)
_DEPTH_WORDS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5}
_DEPTH_RE = re.compile(r"(?:前\s*([1-9一二两三四五])\s*层|([1-9一二两三四五])\s*层|深度\s*([1-9一二两三四五])|([1-9一二两三四五])\s*级)")
_LOCAL_DEPTH_PHRASES = (
    "只清这一层", "只清本级", "只清当前层", "只清当前目录", "当前层级",
    "这一层", "本级", "根目录这一层", "不递归", "不包含子目录", "不含子目录",
)


def estimate_delete_seconds(count: int) -> int:
    """Estimate delete duration conservatively, with a one-minute floor."""
    import math

    return max(60, math.ceil(max(0, int(count)) / DELETE_FILES_PER_SECOND))


def eta_text(seconds: int) -> str:
    """Format an ETA in seconds up to 90 seconds, otherwise rounded-up minutes."""
    import math

    seconds = int(seconds)
    if seconds <= 0:
        return "约 1 分钟"
    if seconds <= 90:
        return f"约 {seconds} 秒"
    return f"约 {math.ceil(seconds / 60)} 分钟"


def parse_clean_ext(text: str) -> tuple[str | None, bool]:
    """Extract an explicitly named extension from a cleanup request."""
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if not _CLEAN_ACTION_RE.match(normalized):
        return None, False
    match = _CLEAN_EXT_RE.search(normalized[_CLEAN_ACTION_RE.match(normalized).end():])
    if not match:
        return None, False
    ext = "." + match.group(1).lower()
    return ext, ext not in CLEANABLE_EXTS


def parse_clean_depth(text: str) -> int | None:
    """Parse an optional directory-depth limit from a cleanup request."""
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if any(phrase in normalized for phrase in _LOCAL_DEPTH_PHRASES):
        return 1
    match = _DEPTH_RE.search(normalized)
    if not match:
        return None
    raw = next(value for value in match.groups() if value is not None)
    value = int(raw) if raw.isdigit() else _DEPTH_WORDS[raw]
    return min(value, 5)


def filter_by_depth(files, root: str, depth: int | None) -> list:
    """Keep only files no deeper than ``depth`` relative to ``root``."""
    if depth is None:
        return files
    base = root.rstrip("/")
    kept = []
    for entry in files:
        if getattr(entry, "is_dir", False):
            continue
        path = getattr(entry, "path", "") or ""
        rel = path[len(base):].lstrip("/")
        level = rel.count("/") + 1
        if level <= depth:
            kept.append(entry)
    return kept

JUNK_NAMES = ("thumbs.db", ".ds_store", "desktop.ini")
TXT_KEEP_WORDS = ("readme", "说明", "字幕", "版权", "声明", "必看", "教程")


def norm_path(path: str) -> str:
    path = "/" + (path or "").strip().lstrip("/")
    normalized = posixpath.normpath(path)
    return normalized if normalized == "/" else normalized.rstrip("/")


def is_within(root: str, path: str) -> bool:
    root, path = norm_path(root), norm_path(path)
    return root == "/" or path == root or path.startswith(root + "/")


def is_junk(name: str) -> bool:
    lowered = (name or "").lower()
    basename = posixpath.basename(lowered)
    if basename in JUNK_NAMES:
        return True
    ext = posixpath.splitext(basename)[1]
    if ext == ".txt":
        return not any(word in lowered for word in TXT_KEEP_WORDS)
    return ext in JUNK_EXTS


def filter_junk(files) -> list:
    return [entry for entry in files if not getattr(entry, "is_dir", False) and is_junk(getattr(entry, "name", ""))]


def summarize(files) -> dict:
    by_ext = Counter()
    total_bytes = 0
    count = 0
    for entry in files:
        name = getattr(entry, "name", "")
        ext = posixpath.splitext(name)[1].lower() or "(无扩展名)"
        by_ext[ext] += 1
        total_bytes += int(getattr(entry, "size", 0) or 0)
        count += 1
    return {"count": count, "bytes": total_bytes, "by_ext": dict(by_ext)}


def top_dirs(files, n=3, root="") -> list[tuple[str, int]]:
    root = norm_path(root) if root else ""
    counts = Counter()
    for entry in files:
        path = norm_path(getattr(entry, "path", ""))
        if root and not is_within(root, path):
            continue
        relative = path[len(root):].lstrip("/") if root and root != "/" else path.lstrip("/")
        parts = relative.split("/")
        if len(parts) > 1 and parts[0]:
            counts[parts[0]] += 1
    return counts.most_common(n)

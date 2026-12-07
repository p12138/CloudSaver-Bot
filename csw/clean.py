"""Pure helpers for identifying and summarizing junk files."""

from __future__ import annotations

import posixpath
import re
import unicodedata
from collections import Counter

JUNK_EXTS = (".nfo", ".url", ".htm", ".html", ".db", ".log")
CLEANABLE_EXTS = (".nfo", ".url", ".htm", ".html", ".db", ".log", ".txt")
_CLEAN_ACTION_RE = re.compile(r"^(?:清理|清掉|清除|删除|删掉|扫描|扫)")
_CLEAN_EXT_RE = re.compile(
    r"(?:后缀(?:为|是)?\s*)?\.?([A-Za-z0-9]{1,6})\s*(?:的)?\s*(?:后缀|文件)?",
    re.IGNORECASE,
)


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

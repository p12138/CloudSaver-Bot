"""Pure parsing and formatting helpers for netdisk operations."""

from __future__ import annotations

import re
import posixpath


def match_root(roots: list[str], spec: str) -> str | None:
    """Match a whitelist root by its final directory name."""
    wanted = (spec or "").strip().casefold()
    for root in roots:
        if posixpath.basename(root.rstrip("/")).strip().casefold() == wanted:
            return root
    return None


def parse_move(text: str) -> tuple[list[str], str] | None:
    value = (text or "").strip()
    value = re.sub(r"^(?:移动|复制)\s*", "", value)
    match = re.fullmatch(r"(.+?)\s+到\s+(.+)", value)
    if not match:
        return None
    source, target = match.groups()
    specs = [part for part in re.split(r"[,，、\s]+", source.strip()) if part]
    return (specs, target.strip()) if specs and target.strip() else None


def parse_rename(text: str) -> tuple[str, str] | None:
    value = re.sub(r"^重命名\s*", "", (text or "").strip())
    match = re.fullmatch(r"(\S+)(?:\s+为\s+|\s+)(.+)", value)
    if not match:
        return None
    spec, name = match.groups()
    name = name.strip()
    return (spec, name) if name else None


def is_index(spec: str) -> bool:
    return bool(re.fullmatch(r"\d+(?:-\d+)?(?:[,，、]\d+(?:-\d+)?)*", (spec or "").strip()))


def pick_indices(items: list, spec: str) -> list:
    if not is_index(spec):
        return []
    indices = []
    for part in re.split(r"[,，、]", spec.strip()):
        if "-" in part:
            left, right = (int(value) for value in part.split("-", 1))
            low, high = sorted((left, right))
            indices.extend(range(low, high + 1))
        else:
            indices.append(int(part))
    if any(index < 1 or index > len(items) for index in indices):
        return []
    return [items[index - 1] for index in indices]


def fmt_size(size: int) -> str:
    if size >= 1024 ** 3:
        return f"{size / 1024**3:.1f} GB"
    if size >= 1024 ** 2:
        return f"{size / 1024**2:.1f} MB"
    return f"{size / 1024:.1f} KB"

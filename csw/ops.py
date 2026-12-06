"""Pure parsing and formatting helpers for netdisk operations."""

from __future__ import annotations

import re
import posixpath

VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".ts", ".m2ts", ".mov", ".wmv", ".flv", ".rmvb", ".iso")
ARTIFACT_SUFFIXES = ("-poster", "-fanart", "-thumb", "-banner", "-backdrop", ".poster")


def is_episode_name(name: str) -> bool:
    stem, ext = posixpath.splitext(name or "")
    return stem.isdigit() and ext.casefold() in VIDEO_EXTS


def group_files(items) -> tuple[list[dict], dict]:
    skipped = {"episodes": [], "orphan": [], "conflict": []}
    grouped = {}
    for item in items:
        if getattr(item, "is_dir", False):
            continue
        name = getattr(item, "name", "") or ""
        if is_episode_name(name):
            skipped["episodes"].append(name)
            continue
        stem = posixpath.splitext(name)[0]
        lower_stem = stem.casefold()
        while True:
            suffix = next((value for value in ARTIFACT_SUFFIXES if stem.casefold().endswith(value.casefold())), None)
            if suffix is None:
                break
            stem = stem[:-len(suffix)]
        dir_name = stem.strip()
        if not dir_name or "/" in dir_name or len(dir_name) > 100:
            skipped["orphan"].append(name)
            continue
        grouped.setdefault(dir_name, []).append(item)

    groups = []
    for dir_name, files in grouped.items():
        if not any(posixpath.splitext(getattr(item, "name", ""))[1].casefold() in VIDEO_EXTS for item in files):
            skipped["orphan"].extend(getattr(item, "name", "") for item in files)
            continue
        files.sort(key=lambda item: getattr(item, "name", ""))
        size = sum(int(getattr(item, "size", 0) or 0) for item in files if int(getattr(item, "size", 0) or 0) > 0)
        groups.append({"dir_name": dir_name, "files": files, "bytes": size})
    return groups, skipped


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
    candidates = [part.strip() for part in re.split(r"[,\uFF0C\u3001]+", source.strip()) if part.strip()]
    if len(candidates) == 1 and " " in candidates[0]:
        tokens = candidates[0].split()
        if all(re.fullmatch(r"\d+(?:-\d+)?", token) for token in tokens):
            candidates = tokens
    specs = candidates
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

"""快照存储。

用单个 JSON 文件记录「每个关键词见过哪些资源」，是判断新集的唯一依据。
选 JSON 而不是数据库，是因为快照量很小（每关键词几十条），而且 NAS 上
直接 cp 一个文件就是备份。

每个条目的 status：
- created  已建任务
- pending  新发现但本轮配额用完，下轮补建
- failed   建任务失败，下轮重试
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
import hashlib
import re
from contextlib import contextmanager
from pathlib import Path

from .utils import now_str

logger = logging.getLogger(__name__)

STATE_VERSION = 2


@contextmanager
def state_lock(path: str | Path, timeout: float | None = None):
    """Cross-process lock shared by watcher and AstrBot."""
    lock_dir = Path(f"{Path(path)}.lock")
    lock_dir.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    while True:
        try:
            lock_dir.mkdir()
            break
        except FileExistsError:
            if timeout is not None and time.monotonic() - started >= timeout:
                raise TimeoutError(f"状态文件正被占用：{path}")
            time.sleep(0.1)
    try:
        yield
    finally:
        lock_dir.rmdir()


def is_new_resource(store, keyword: str, uid: str, title: str, url: str) -> bool:
    """Compare both normalized title and link fingerprints."""
    title_fp = re.sub(r"\s+", "", title or "")
    link_fp = hashlib.sha256((url or uid).strip().encode("utf-8")).hexdigest()
    entry = store.items(keyword).get(uid)
    if entry:
        return entry.get("link_fingerprint", link_fp) != link_fp
    for old in store.items(keyword).values():
        old_title = re.sub(r"\s+", "", old.get("title") or "")
        if title_fp and old_title == title_fp:
            old_fp = old.get("link_fingerprint") or hashlib.sha256(
                (old.get("url") or "").strip().encode("utf-8")
            ).hexdigest()
            if old_fp == link_fp:
                return False
    return True


class StateStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.data: dict = {"version": STATE_VERSION, "keywords": {}}
        self._load()

    # ---------- 读写 ----------

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            logger.warning("状态文件损坏，将重建: %s", exc)
            return
        if isinstance(raw, dict) and "keywords" in raw:
            self.data = raw
            self.data["version"] = STATE_VERSION
            for bucket in self.data.get("keywords", {}).values():
                for uid, entry in (bucket.get("items") or {}).items():
                    entry.setdefault("title_fingerprint", re.sub(r"\s+", "", entry.get("title") or ""))
                    entry.setdefault("link_fingerprint", hashlib.sha256((entry.get("url") or uid).strip().encode("utf-8")).hexdigest())

    def save(self) -> None:
        """原子写：先写临时文件再替换，避免中断留下半个 JSON。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            dir=str(self.path.parent), prefix=".state-", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, ensure_ascii=False, indent=2)
            # 放开组权限，使共享目录中的其他服务用户可读写快照。
            os.chmod(tmp, 0o664)
            os.replace(tmp, self.path)
        except Exception:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    # ---------- 关键词维度 ----------

    def _bucket(self, keyword: str) -> dict:
        keywords = self.data.setdefault("keywords", {})
        return keywords.setdefault(keyword, {"last_run": "", "items": {}})

    def items(self, keyword: str) -> dict:
        return self._bucket(keyword).setdefault("items", {})

    def is_new_keyword(self, keyword: str) -> bool:
        """该关键词是否从未扫过（用来决定是否进入基线模式）。"""
        bucket = self._bucket(keyword)
        return not bucket.get("last_run") and not bucket.get("items")

    def touch(self, keyword: str) -> None:
        self._bucket(keyword)["last_run"] = now_str()

    # ---------- 条目维度 ----------

    def is_known(self, keyword: str, uid: str) -> bool:
        return uid in self.items(keyword)

    def mark(
        self,
        keyword: str,
        uid: str,
        *,
        title: str = "",
        url: str = "",
        status: str = "created",
        taskname: str = "",
        note: str = "",
    ) -> None:
        bucket = self.items(keyword)
        existing = bucket.get(uid) or {}
        bucket[uid] = {
            "title": title or existing.get("title", ""),
            "url": url or existing.get("url", ""),
            "first_seen": existing.get("first_seen") or now_str(),
            "updated_at": now_str(),
            "status": status,
            "taskname": taskname or existing.get("taskname", ""),
            "note": note or existing.get("note", ""),
            "title_fingerprint": re.sub(r"\s+", "", title or existing.get("title", "")),
            "link_fingerprint": hashlib.sha256((url or existing.get("url") or uid).strip().encode("utf-8")).hexdigest(),
        }

    def pending(self, keyword: str) -> list[tuple[str, dict]]:
        """取出待建/待重试的条目。"""
        return [
            (uid, entry)
            for uid, entry in self.items(keyword).items()
            if entry.get("status") in ("pending", "failed")
        ]

    def stats(self, keyword: str) -> dict:
        bucket = self._bucket(keyword)
        entries = bucket.setdefault("items", {}).values()
        counter = {"created": 0, "baseline": 0, "pending": 0, "failed": 0}
        for entry in entries:
            status = entry.get("status") or "created"
            counter[status] = counter.get(status, 0) + 1
        return {
            "keyword": keyword,
            "total": len(bucket.get("items") or {}),
            "last_run": bucket.get("last_run") or "-",
            **counter,
        }

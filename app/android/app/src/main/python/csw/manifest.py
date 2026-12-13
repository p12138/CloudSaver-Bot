"""Per-task file manifests captured from qas transfer receipts."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

from .utils import sanitize_name


class ManifestStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    @staticmethod
    def _safe_name(taskname: str) -> str:
        value = sanitize_name(taskname)
        value = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", value).strip(" .")
        return value or "未命名任务"

    def _path(self, taskname: str) -> Path:
        return self.root / f"{self._safe_name(taskname)}.json"

    def save(self, taskname: str, savepath: str, files: list[str]) -> Path:
        path = self._path(taskname)
        previous = self.load(taskname) or {}
        now = datetime.now().isoformat(timespec="microseconds")
        merged = list(dict.fromkeys([*(previous.get("files") or []), *(files or [])]))
        payload = {
            "version": previous.get("version", 1),
            "taskname": taskname,
            "savepath": savepath,
            "created_at": previous.get("created_at") or now,
            "updated_at": now,
            "files": merged,
        }
        self.root.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.root), prefix=".manifest-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.chmod(tmp, 0o664)
            os.replace(tmp, path)
        except Exception:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
        return path

    def load(self, taskname: str) -> dict | None:
        try:
            return json.loads(self._path(taskname).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    def remove(self, taskname: str) -> bool:
        try:
            self._path(taskname).unlink()
            return True
        except FileNotFoundError:
            return False

    def list_all(self) -> list[str]:
        if not self.root.exists():
            return []
        tasknames = []
        for path in sorted(self.root.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                taskname = payload.get("taskname")
                if isinstance(taskname, str):
                    tasknames.append(taskname)
            except (OSError, ValueError):
                continue
        return tasknames

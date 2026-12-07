"""Shared JSONL writer for netdisk operation audit rows."""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)


def log_manage(root, **row) -> None:
    if not root:
        log.warning("manage_log 路径未配置，跳过日志")
        return
    try:
        path = Path(root) / "data" / "manage_log.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as exc:
        log.warning("网盘管理日志写入失败: %s", exc)

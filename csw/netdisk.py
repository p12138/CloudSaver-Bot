"""Synchronous qas client for browsing and soft deleting netdisk files."""

from __future__ import annotations

import logging
import posixpath
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from urllib.parse import quote

import requests

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Entry:
    fid: str
    name: str
    path: str
    is_dir: bool
    size: int
    created_at: int


class NetdiskError(RuntimeError):
    def __init__(self, message: str, not_found: bool = False):
        super().__init__(message)
        self.not_found = not_found


class NetdiskClient:
    def __init__(self, base_url: str, token: str, timeout: int = 25):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _request(self, method: str, endpoint: str, **kwargs):
        time.sleep(random.uniform(0.05, 0.1))
        try:
            response = requests.request(method, f"{self.base_url}{endpoint}", timeout=self.timeout, **kwargs)
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            raise NetdiskError(str(exc)) from exc
        if not payload.get("success"):
            message = str(payload.get("message") or "qas 请求失败")
            raise NetdiskError(message, not_found="未找到文件" in message)
        return payload

    def ls(self, path: str) -> list[Entry]:
        normalized = posixpath.normpath("/" + path.lstrip("/"))
        payload = self._request("GET", "/get_savepath_detail", params={"path": normalized, "token": self.token})
        entries = []
        for row in (payload.get("data") or {}).get("list") or []:
            name = str(row.get("file_name") or "")
            full_path = posixpath.join(normalized, name)
            entries.append(Entry(
                fid=str(row.get("fid") or ""), name=name, path=full_path,
                is_dir=int(row.get("file_type") or 0) == 0,
                size=int(row.get("size") or 0), created_at=int(row.get("l_created_at") or 0),
            ))
        return entries

    def delete(self, path: str) -> None:
        try:
            self._request("POST", "/delete_file", params={"token": self.token}, json={"path": path})
        except NetdiskError as exc:
            if "未找到文件" in str(exc):
                exc.not_found = True
            raise

    def walk(self, root: str, max_depth: int = 8, workers: int = 8) -> tuple[list[Entry], int]:
        root = posixpath.normpath("/" + root.lstrip("/"))
        files, directories = [], 0
        frontier = [(root, 0)]
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            while frontier:
                futures = {pool.submit(self.ls, path): (path, depth) for path, depth in frontier}
                frontier = []
                for future in as_completed(futures):
                    path, depth = futures[future]
                    directories += 1
                    try:
                        children = future.result()
                    except Exception as exc:
                        logger.warning("目录扫描失败 %s: %s", path, exc)
                        continue
                    for child in children:
                        if child.is_dir:
                            if depth >= max_depth:
                                logger.warning("超过最大扫描深度，跳过目录: %s", child.path)
                            else:
                                frontier.append((child.path, depth + 1))
                        else:
                            files.append(child)
        return files, directories

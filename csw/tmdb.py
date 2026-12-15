"""TMDB v3 搜索客户端：按 API Key 搜索影视并生成海报地址。"""

from __future__ import annotations

import hashlib
import logging
import tempfile
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

_BASE = "https://api.themoviedb.org/3"
_IMG = "https://image.tmdb.org/t/p"
_POSTER_DIR = Path(tempfile.gettempdir()) / "csb_tmdb_posters"


class TMDBError(RuntimeError):
    pass


class TMDBClient:
    def __init__(self, api_key: str, timeout: int = 15) -> None:
        if not api_key:
            raise ValueError("TMDB API Key 未配置")
        self.api_key = api_key.strip()
        self.timeout = timeout

    def search(self, keyword: str, limit: int = 8) -> list[dict]:
        try:
            response = requests.get(
                f"{_BASE}/search/multi",
                params={"api_key": self.api_key, "query": keyword,
                        "language": "zh-CN", "page": 1},
                timeout=self.timeout,
            )
            if response.status_code != 200:
                logger.warning("TMDB 搜索返回 HTTP %s", response.status_code)
                return []
            rows = response.json().get("results") or []
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("TMDB 搜索失败：%s", exc)
            return []
        items: list[dict] = []
        for row in rows:
            if row.get("media_type") not in ("movie", "tv"):
                continue
            path = str(row.get("poster_path") or "")
            items.append({
                "title": str(row.get("title") or row.get("name") or "").strip(),
                "year": str((row.get("release_date") or row.get("first_air_date") or "")[:4]),
                "rate": str(row.get("vote_average") or ""),
                "img": f"{_IMG}/w500{path}" if path else "",
                "id": str(row.get("id") or ""),
                "type": row.get("media_type", ""),
            })
            if len(items) >= max(0, limit):
                break
        return items

    def download_poster(self, url: str) -> str | None:
        if not url:
            return None
        try:
            _POSTER_DIR.mkdir(parents=True, exist_ok=True)
            name = hashlib.md5(url.encode("utf-8")).hexdigest()[:16] + ".jpg"
            target = _POSTER_DIR / name
            if target.is_file() and target.stat().st_size > 512:
                return str(target)
            response = requests.get(url, timeout=self.timeout)
            if response.status_code == 200 and len(response.content) >= 512:
                target.write_bytes(response.content)
                return str(target)
        except (requests.RequestException, OSError, ValueError) as exc:
            logger.warning("TMDB 海报下载失败：%s", exc)
        return None

"""豆瓣电影搜索与详情查询。"""

from __future__ import annotations

import hashlib
import logging
import re
import tempfile
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Referer": "https://movie.douban.com/",
}

# 豆瓣图片有防盗链，平台直接抓会返回 418，必须先由本进程带 Referer 取回本地
_DEFAULT_POSTER_DIR = Path(tempfile.gettempdir()) / "csb_posters"

# 豆瓣标题常带 LTR 标记等零宽字符，并在结尾附「 (年份)」，与详情里的年份重复
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u200e\u200f\ufeff"), None)
_TRAILING_YEAR = re.compile(r"\s*[(（]\d{4}[)）]\s*$")


def clean_title(raw: str) -> str:
    """去掉净宽字符与结尾年份后缀，得到干净的片名。"""
    text = (raw or "").translate(_INVISIBLE).strip()
    while True:
        stripped = _TRAILING_YEAR.sub("", text).strip()
        if stripped == text:
            return text
        text = stripped


class DoubanClient:
    def __init__(self, timeout: int = 15) -> None:
        self.timeout = timeout

    def search(self, keyword: str, limit: int = 5) -> list[dict]:
        try:
            response = requests.get(
                "https://movie.douban.com/j/subject_suggest",
                params={"q": keyword},
                headers=_HEADERS,
                timeout=self.timeout,
            )
            if response.status_code != 200:
                logger.warning("豆瓣搜索返回 HTTP %s", response.status_code)
                return []
            payload = response.json()
            if not isinstance(payload, list):
                logger.warning("豆瓣搜索返回非数组 JSON")
                return []
            return [
                {
                    "title": clean_title(item.get("title", "")),
                    "img": item.get("img", ""),
                    "year": item.get("year", ""),
                    "id": str(item.get("id", "")),
                    "type": item.get("type", ""),
                    "sub_title": item.get("sub_title", ""),
                }
                for item in payload[:max(0, limit)]
                if isinstance(item, dict)
            ]
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("豆瓣搜索失败：%s", exc)
            return []

    def download_poster(self, url: str, cache_dir: str | Path | None = None) -> str | None:
        """把海报下载到本地并返回路径；平台直接抓豆瓣图会被 418 拒绝。"""
        if not url:
            return None
        root = Path(cache_dir) if cache_dir else _DEFAULT_POSTER_DIR
        try:
            root.mkdir(parents=True, exist_ok=True)
            if not cache_dir:
                try:  # 同一目录可能被别的用户先建过，插件写不进去
                    root.chmod(0o777)
                except OSError:
                    pass
            name = hashlib.md5(url.encode("utf-8")).hexdigest()[:16] + ".jpg"
            target = root / name
            if target.is_file() and target.stat().st_size > 1024:
                return str(target)

            response = requests.get(url, headers=_HEADERS, timeout=self.timeout)
            if response.status_code != 200:
                logger.warning("豆瓣海报返回 HTTP %s", response.status_code)
                return None
            content_type = response.headers.get("Content-Type", "")
            if not content_type.startswith("image/"):
                logger.warning("豆瓣海报 Content-Type 异常：%s", content_type)
                return None
            data = response.content
            if not data or len(data) < 512:
                logger.warning("豆瓣海报内容为空或过小")
                return None
            target.write_bytes(data)
            return str(target)
        except (requests.RequestException, OSError, ValueError) as exc:
            logger.warning("豆瓣海报下载失败：%s", exc)
            return None

    def detail(self, subject_id: str) -> dict | None:
        try:
            response = requests.get(
                "https://movie.douban.com/j/subject_abstract",
                params={"subject_id": subject_id},
                headers=_HEADERS,
                timeout=self.timeout,
            )
            if response.status_code != 200:
                logger.warning("豆瓣详情返回 HTTP %s", response.status_code)
                return None
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("r") != 0:
                logger.warning("豆瓣详情响应结构无效")
                return None
            subject = payload.get("subject") or {}
            if not isinstance(subject, dict):
                logger.warning("豆瓣详情缺少 subject 对象")
                return None
            return {
                "rate": subject.get("rate", ""),
                "types": subject.get("types") or [],
                "duration": subject.get("duration", ""),
                "year": subject.get("release_year", ""),
                "title": clean_title(subject.get("title", "")),
                "region": subject.get("region", ""),
                "actors": subject.get("actors") or [],
                "directors": subject.get("directors") or [],
            }
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("豆瓣详情查询失败：%s", exc)
            return None

"""PanSou search client."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone, timedelta

import requests

from .models import ResourceItem
from .utils import extract_uid

logger = logging.getLogger(__name__)
_NOTE_RE = re.compile(r"^(.*?)(?:[【\[]?(?:简介|介绍|描述)[】\]]?[:：]?)(.*)$")
_CST = timezone(timedelta(hours=8))


class PanSouError(RuntimeError):
    pass


def split_note(note: str) -> tuple[str, str]:
    value = str(note or "").strip()
    match = _NOTE_RE.match(value)
    if not match:
        return value, ""
    return match.group(1).strip(), match.group(2).strip()


def iso_to_cst(value: str) -> str:
    raw = str(value or "")
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(_CST).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OverflowError):
        return raw


class PanSouClient:
    def __init__(self, server: str, timeout: int = 20) -> None:
        if not server:
            raise ValueError("PanSou server 未配置")
        self.server = server.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def search(self, keyword: str, refresh: bool = False) -> list[ResourceItem]:
        params = {
            "kw": keyword,
            "cloud_types": "quark",
            "res": "merge",
            "refresh": "true" if refresh else "false",
        }
        try:
            response = self.session.get(
                f"{self.server}/api/search", params=params, timeout=self.timeout
            )
        except requests.RequestException as exc:
            raise PanSouError(f"请求 PanSou 失败: {exc}") from exc
        try:
            payload = response.json()
        except (ValueError, TypeError) as exc:
            raise PanSouError("PanSou 返回非 JSON") from exc
        if payload.get("code") != 0:
            logger.info("PanSou 搜索未返回结果: %s", payload.get("message") or "")
            return []

        entries = ((payload.get("data") or {}).get("merged_by_type") or {}).get("quark") or []
        items: list[ResourceItem] = []
        seen: set[str] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            url = str(entry.get("url") or "").strip()
            if not url or url in seen:
                continue
            seen.add(url)
            title, content = split_note(entry.get("note") or "")
            items.append(ResourceItem(
                uid=extract_uid(url), url=url, title=title, source="PanSou",
                channel=str(entry.get("source") or ""),
                published=iso_to_cst(entry.get("datetime") or ""),
                extra={"content": content},
            ))
        return items

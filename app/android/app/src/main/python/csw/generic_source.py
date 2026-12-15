# -*- coding: utf-8 -*-
"""通用资源站适配器：用 URL 模板接入任意返回 JSON 的搜索站。

模板里用 {keyword} 作为关键词占位符，请求后按以下优先级解析：
1. PanSou 兼容：data.merged_by_type.quark[]（note/url/datetime/source）
2. 通用数组：[{title,url,...}] 或 {data:[...]} / {results:[...]}
每条归一成 csw.models.ResourceItem，交给现有排序/探测/转存链路。
"""
from __future__ import annotations

import logging
from urllib.parse import quote

import requests

from .models import ResourceItem
from .utils import extract_uid

logger = logging.getLogger(__name__)


class GenericSourceError(RuntimeError):
    pass


def _first(mapping, *keys, default=""):
    for key in keys:
        if isinstance(mapping, dict) and mapping.get(key) not in (None, ""):
            return mapping.get(key)
    return default


def _extract_entries(payload) -> list[dict]:
    """从各类 JSON 结构里挖出条目数组。"""
    if isinstance(payload, list):
        return [e for e in payload if isinstance(e, dict)]
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if isinstance(data, dict):
        merged = (data.get("merged_by_type") or {}).get("quark") or []
        if merged:
            return [e for e in merged if isinstance(e, dict)]
        for key in ("results", "items", "list", "resources"):
            if isinstance(data.get(key), list):
                return [e for e in data[key] if isinstance(e, dict)]
    for key in ("results", "items", "list", "resources"):
        if isinstance(payload.get(key), list):
            return [e for e in payload[key] if isinstance(e, dict)]
    return []


class GenericSourceClient:
    def __init__(self, name: str, url_template: str, timeout: int = 15) -> None:
        if not url_template or "{keyword}" not in url_template:
            raise ValueError(f"资源站 {name} 的 URL 模板必须包含 {{keyword}} 占位符")
        self.name = name
        self.url_template = url_template
        self.timeout = timeout
        self.session = requests.Session()

    def search(self, keyword: str, refresh: bool = False) -> list[ResourceItem]:
        url = self.url_template.replace("{keyword}", quote(keyword))
        try:
            response = self.session.get(url, timeout=self.timeout)
            payload = response.json()
        except (requests.RequestException, ValueError, TypeError) as exc:
            raise GenericSourceError(f"资源站 {self.name} 请求失败：{exc}") from exc
        items: list[ResourceItem] = []
        seen: set[str] = set()
        for entry in _extract_entries(payload):
            raw_url = str(_first(entry, "url", "link", "share_url", "pan_url") or "").strip()
            if not raw_url:
                continue
            note = str(_first(entry, "note", "title", "name", "content", default=""))
            # PanSou note 形如「标题【简介】...」，取书名号前的部分做标题
            title = note.split("【", 1)[0].split("[", 1)[0].strip() or note[:60]
            uid = extract_uid(raw_url)
            if uid in seen:
                continue
            seen.add(uid)
            items.append(ResourceItem(
                uid=uid, url=raw_url, title=title, source=self.name,
                channel=str(_first(entry, "source", "channel", "site") or ""),
                published=str(_first(entry, "datetime", "date", "time") or ""),
                extra={"content": note},
            ))
        return items

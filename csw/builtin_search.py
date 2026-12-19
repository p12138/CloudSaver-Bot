# -*- coding: utf-8 -*-
"""内置搜索源：免配置、不依赖任何自建服务器的公开网盘搜索适配器。

设计目标：
- 默认启用，PanSou 等外部源挂掉后自动兜底，用户无需填任何地址。
- 可插拔多源：每个源是一个 search_<name>(session, keyword, timeout) 函数，
  注册进 _ADAPTERS 即可；将来某源复活/新增，加一行即可，无需改其它代码。
- 当前仅启用实测稳定可用的 yunso（小云，纯 JSON GET、无反爬、无认证）。
- 所有源并发执行、单独容错；结果归一成 ResourceItem 交给现有排序/去重链路。
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta

import requests

from .models import ResourceItem
from .utils import extract_uid

logger = logging.getLogger(__name__)
_CST = timezone(timedelta(hours=8))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def _ms_to_cst(value) -> str:
    try:
        ms = int(value)
        if ms > 10_000_000_000:  # 毫秒级时间戳
            ms = ms / 1000
        return datetime.fromtimestamp(ms, timezone.utc).astimezone(_CST).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _cloud_from_url(url: str) -> str:
    u = (url or "").lower()
    if "pan.quark.cn" in u:
        return "quark"
    if "pan.baidu.com" in u:
        return "baidu"
    if "aliyundrive.com" in u or "alipan.com" in u:
        return "aliyun"
    if "pan.xunlei.com" in u:
        return "xunlei"
    if "cloud.189.cn" in u:
        return "tianyi"
    if "drive.uc.cn" in u:
        return "uc"
    if "caiyun.139.com" in u:
        return "mobile"
    if "115.com" in u:
        return "115"
    if "123pan.com" in u:
        return "123"
    if "mypikpak.com" in u:
        return "pikpak"
    return "others"


def search_yunso(session, keyword: str, timeout: int) -> list:
    """小云搜索：实测纯 JSON GET，无反爬、无需认证，国内网络可达。"""
    url = "https://www.yunso.net/api/opensearch.php"
    resp = session.get(
        url,
        params={"wd": keyword, "mode": "90001"},
        headers={"User-Agent": UA, "Accept": "application/json, text/plain, */*"},
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json()
    rows = payload.get("Data") or []
    out: list = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        link = str(row.get("Scrurl") or "").strip()
        if not link or "://" not in link:
            continue
        title = str(row.get("ScrName") or "").strip() or link
        pwd = str(row.get("Scrpass") or "").strip()
        cloud = _cloud_from_url(link)
        out.append(ResourceItem(
            uid=extract_uid(link), url=link, title=title,
            source="builtin:yunso", channel=cloud,
            published=_ms_to_cst(row.get("addtime")),
            extra={"content": title, "password": pwd, "cloud": cloud},
        ))
    return out


# 可插拔适配器表：将来加源只需在此注册 (name, func)。
# func 签名：func(session, keyword: str, timeout: int) -> list[ResourceItem]
_ADAPTERS = [
    ("yunso", search_yunso),
]


class BuiltinSearchClient:
    """内置免配置搜索：并发跑所有适配器，单独容错，结果去重。"""

    def __init__(self, timeout: int = 20) -> None:
        self.timeout = timeout
        self.session = requests.Session()

    def search(self, keyword: str, refresh: bool = False) -> list:
        results: list = []
        if not _ADAPTERS:
            return results
        with ThreadPoolExecutor(max_workers=min(4, len(_ADAPTERS))) as pool:
            futures = {
                pool.submit(fn, self.session, keyword, self.timeout): name
                for name, fn in _ADAPTERS
            }
            for fut in as_completed(futures):
                name = futures[fut]
                try:
                    results.extend(fut.result() or [])
                except Exception as exc:  # noqa: BLE001
                    logger.warning("内置搜索源 %s 失败: %s", name, exc)
        seen: set = set()
        merged: list = []
        for item in results:
            if item.uid in seen:
                continue
            seen.add(item.uid)
            merged.append(item)
        return merged

"""CloudSaver 客户端（备选搜索源）。

线上实测（v0.10.1）：
- `/api/search` 返回 `data = [{channelInfo:{...}, list:[{cloudLinks:[{link,cloudType}], ...}], hasMore}]`
  与 v0.2.5 的三层结构一致。
- 鉴权为 `Authorization: Bearer <JWT>`，登录接口沿用 `/api/user/login`。

注意：CloudSaver 开源仓库停更在 v0.2.5，线上跑的是闭源镜像，所以这里的字段解析
一律用「多候选 + 容错」的写法，不假设某个字段一定存在。
"""

from __future__ import annotations

import logging

import requests

from .models import ResourceItem
from .utils import extract_uid

logger = logging.getLogger(__name__)


class CloudSaverError(RuntimeError):
    pass


class CloudSaverClient:
    def __init__(
        self,
        base_url: str,
        username: str = "",
        password: str = "",
        timeout: int = 30,
    ) -> None:
        if not base_url:
            raise ValueError("CloudSaver base_url 未配置")
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.timeout = timeout
        self.session = requests.Session()
        self._token: str = ""

    # ---------- 鉴权 ----------

    def login(self) -> str:
        """登录换 JWT。已登录则直接复用。"""
        if self._token:
            return self._token

        if not self.username or not self.password:
            raise CloudSaverError("CloudSaver 需要 username / password 才能登录")

        try:
            resp = self.session.post(
                f"{self.base_url}/api/user/login",
                json={"username": self.username, "password": self.password},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise CloudSaverError(f"登录请求失败: {exc}") from exc

        try:
            payload = resp.json()
        except ValueError as exc:
            raise CloudSaverError(f"登录返回非 JSON（{resp.status_code}）") from exc

        if not payload.get("success"):
            raise CloudSaverError(f"登录失败: {payload.get('message') or payload}")

        data = payload.get("data") or {}
        token = data.get("token") or data.get("accessToken") or data.get("access_token")
        if not token:
            raise CloudSaverError("登录成功但响应里没有 token 字段")
        self._token = token
        return token

    def _get(self, path: str, params: dict) -> dict:
        token = self.login()
        headers = {"Authorization": f"Bearer {token}"}
        try:
            resp = self.session.get(
                f"{self.base_url}{path}",
                params=params,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise CloudSaverError(f"请求 {path} 失败: {exc}") from exc

        if resp.status_code == 401:
            # token 过期，清掉重登一次
            self._token = ""
            token = self.login()
            resp = self.session.get(
                f"{self.base_url}{path}",
                params=params,
                headers={"Authorization": f"Bearer {token}"},
                timeout=self.timeout,
            )

        try:
            return resp.json()
        except ValueError as exc:
            raise CloudSaverError(f"{path} 返回非 JSON（{resp.status_code}）") from exc

    # ---------- 搜索 ----------

    def search(self, keyword: str) -> list[ResourceItem]:
        payload = self._get("/api/search", {"keyword": keyword, "channelId": ""})
        if not payload.get("success", True):
            raise CloudSaverError(f"搜索失败: {payload.get('message') or payload}")

        groups = payload.get("data") or []
        items: list[ResourceItem] = []

        for group in groups:
            if not isinstance(group, dict):
                continue
            channel_info = group.get("channelInfo") or {}
            channel_name = channel_info.get("name") or channel_info.get("channelId") or ""
            for entry in group.get("list") or []:
                picked = self._pick_link(entry)
                if not picked:
                    continue
                url, cloud_type = picked
                title = (
                    entry.get("title")
                    or entry.get("shareTitle")
                    or entry.get("text")
                    or entry.get("content")
                    or ""
                )
                items.append(
                    ResourceItem(
                        uid=extract_uid(url),
                        url=url,
                        title=str(title).strip()[:120],
                        source=channel_name,
                        channel=str(entry.get("channelName") or channel_name),
                        published=str(
                            entry.get("pubDate") or entry.get("datetime") or ""
                        ).strip(),
                        extra={"cloudType": cloud_type},
                    )
                )
        return items

    @staticmethod
    def _pick_link(entry: dict) -> tuple[str, str] | None:
        """从条目的 cloudLinks 里挑一个链接，夸克优先。"""
        links = entry.get("cloudLinks") or []
        candidates: list[tuple[str, str]] = []
        for link in links:
            if not isinstance(link, dict):
                continue
            url = (link.get("link") or "").strip()
            if not url:
                continue
            candidates.append((url, (link.get("cloudType") or "").strip()))

        if not candidates:
            # 有些条目把链接放在 firstShareUrl
            fallback = (entry.get("firstShareUrl") or "").strip()
            return (fallback, "") if fallback else None

        for url, cloud_type in candidates:
            if cloud_type == "quark" or "pan.quark.cn" in url:
                return url, cloud_type
        return candidates[0]

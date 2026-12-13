"""通知客户端：通过 AstrBot OpenAPI 主动发消息到任意已接入的平台。

实测要点：
- 路径是 `/api/v1/im/messages`（复数），`/api/v1/im/message` 会 404。
- 鉴权 `Authorization: Bearer abk_xxx`。
- 请求体 `{"umo": "<bot_id>:<MessageType>:<user_id>", "message": "文本"}`。
  UMO 第一段必须是 bot_id（如 `weixin_personal_suvy`），不是适配器类型名。
"""

from __future__ import annotations

import logging

import requests

logger = logging.getLogger(__name__)


class NotifyError(RuntimeError):
    pass


class AstrBotNotifier:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        umo: str,
        timeout: int = 60,
    ) -> None:
        if not base_url:
            raise ValueError("notify base_url 未配置")
        if not api_key:
            raise ValueError("notify api_key 未配置")
        if not umo:
            raise ValueError("notify umo 未配置")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.umo = umo
        self.timeout = timeout
        self.session = requests.Session()

    def send(self, text: str) -> bool:
        """发送一条纯文本消息。失败抛异常，由调用方决定是否中断主流程。"""
        url = f"{self.base_url}/api/v1/im/messages"
        try:
            resp = self.session.post(
                url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={"umo": self.umo, "message": text},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise NotifyError(f"通知请求失败: {exc}") from exc

        try:
            payload = resp.json()
        except ValueError as exc:
            raise NotifyError(f"通知返回非 JSON（{resp.status_code}）") from exc

        if resp.status_code >= 400 or payload.get("status") != "ok":
            raise NotifyError(
                f"通知发送失败（{resp.status_code}）: {payload.get('message')}"
            )
        return True

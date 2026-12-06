"""Tencent iLink Bot protocol client; protocol based on public iLink interfaces."""

from __future__ import annotations

import asyncio
import base64
import logging
import secrets
import uuid
from dataclasses import dataclass, field

try:
    import httpx
except ImportError:  # Keep module imports usable until declared dependencies are installed.
    httpx = None

BASE = "https://ilinkai.weixin.qq.com"
CHANNEL_VERSION = "0.1.0"
BOT_AGENT = "CloudSaver-Bot/0.1.0"
APP_CLIENT_VERSION = (0 << 16) | (1 << 8) | 0
logger = logging.getLogger(__name__)


class ILinkError(RuntimeError):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


class StaleTokenError(ILinkError):
    """iLink returned errcode -14: account token is no longer valid."""


@dataclass
class Account:
    bot_id: str
    token: str = field(repr=False)
    base_url: str = BASE
    user_id: str = ""
    note: str = ""
    stale: bool = False
    cursor: str = ""
    context_token: str = field(default="", repr=False)
    last_active_ms: int = 0


@dataclass
class Inbound:
    user_id: str
    context_token: str
    message_id: str
    text: str
    create_time_ms: int = 0


def _require_httpx():
    if httpx is None:
        raise RuntimeError("缺少依赖 httpx，请安装 requirements.txt 中的依赖")
    return httpx


def _headers(token: str = "") -> dict[str, str]:
    uin = base64.b64encode(str(secrets.randbits(32)).encode("ascii")).decode("ascii")
    headers = {
        "Content-Type": "application/json",
        "iLink-App-Id": "bot",
        "iLink-App-ClientVersion": str(APP_CLIENT_VERSION),
        "X-WECHAT-UIN": uin,
    }
    if token:
        headers["AuthorizationType"] = "ilink_bot_token"
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _base_info(body: dict) -> dict:
    return {**body, "base_info": {"channel_version": CHANNEL_VERSION, "bot_agent": BOT_AGENT}}


def _check_response(response, payload: dict) -> dict:
    if response.status_code != 200:
        raise ILinkError(f"iLink HTTP {response.status_code}", response.status_code)
    errcode = payload.get("errcode", 0)
    ret = payload.get("ret", 0)
    if errcode == -14:
        raise StaleTokenError("iLink token 已失效", -14)
    if ret != 0 or errcode != 0:
        code = errcode if errcode != 0 else ret
        raise ILinkError(str(payload.get("errmsg") or payload.get("message") or "iLink 请求失败"), code)
    return payload


class ILinkClient:
    def __init__(self, base_url: str, token: str = "", timeout: float = 15.0):
        self.base_url = (base_url or BASE).rstrip("/")
        self.token = token
        lib = _require_httpx()
        self._client = lib.AsyncClient(timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    @staticmethod
    async def fetch_qrcode(local_tokens: list[str]) -> dict:
        lib = _require_httpx()
        async with lib.AsyncClient(timeout=15.0) as client:
            try:
                response = await client.post(
                    f"{BASE}/ilink/bot/get_bot_qrcode", params={"bot_type": 3},
                    headers=_headers(), json=_base_info({"local_token_list": list(local_tokens or [])[:10]}),
                )
                response.raise_for_status()
                return response.json()
            except lib.TimeoutException as exc:
                raise ILinkError("获取二维码超时") from exc
            except lib.HTTPError as exc:
                raise ILinkError(f"获取二维码失败：{exc}") from exc

    @staticmethod
    async def poll_qr_status(qrcode: str, verify_code: str | None = None,
                             base_url: str | None = None) -> dict:
        lib = _require_httpx()
        params = {"qrcode": qrcode}
        if verify_code is not None:
            params["verify_code"] = verify_code
        async with lib.AsyncClient(timeout=40.0) as client:
            try:
                response = await client.get(
                    f"{(base_url or BASE).rstrip('/')}/ilink/bot/get_qrcode_status",
                    params=params, headers=_headers(),
                )
                response.raise_for_status()
                return response.json()
            except (lib.TimeoutException, lib.HTTPError, ValueError):
                return {"status": "wait"}

    async def _post(self, endpoint: str, body: dict, timeout: float | None = None) -> dict:
        lib = _require_httpx()
        try:
            request_options = {"headers": _headers(self.token), "json": _base_info(body)}
            if timeout is not None:
                request_options["timeout"] = timeout
            response = await self._client.post(f"{self.base_url}{endpoint}", **request_options)
            payload = response.json()
        except lib.TimeoutException:
            raise
        except lib.HTTPError as exc:
            raise ILinkError(f"iLink 请求失败：{exc}") from exc
        except ValueError as exc:
            raise ILinkError("iLink 返回了无效响应") from exc
        return _check_response(response, payload)

    async def get_updates(self, cursor: str, *, stop: asyncio.Event | None = None,
                          timeout_s: float = 40.0) -> dict:
        empty = {"ret": 0, "msgs": [], "get_updates_buf": ""}
        if stop is not None and stop.is_set():
            return empty
        request = asyncio.create_task(self._post(
            "/ilink/bot/getupdates", {"get_updates_buf": cursor or ""}, timeout=timeout_s
        ))
        if stop is None:
            try:
                return await request
            except _require_httpx().TimeoutException:
                return empty
        stopper = asyncio.create_task(stop.wait())
        done, _ = await asyncio.wait({request, stopper}, return_when=asyncio.FIRST_COMPLETED)
        if stopper in done and stop.is_set():
            request.cancel()
            await asyncio.gather(request, return_exceptions=True)
            return empty
        stopper.cancel()
        await asyncio.gather(stopper, return_exceptions=True)
        try:
            return request.result()
        except _require_httpx().TimeoutException:
            return empty

    async def send_text(self, to_user_id: str, text: str, context_token: str = "") -> None:
        msg = {
            "from_user_id": "", "to_user_id": to_user_id,
            "client_id": f"csb-{uuid.uuid4().hex[:16]}",
            "message_type": 2, "message_state": 2,
            "item_list": [{"type": 1, "text_item": {"text": text}}],
        }
        if context_token:
            msg["context_token"] = context_token
        await self._post("/ilink/bot/sendmessage", {"msg": msg})

    async def _notify(self, action: str) -> None:
        try:
            await self._post(f"/ilink/bot/msg/notify{action}", {})
        except Exception as exc:
            # Lifecycle notifications are best-effort by protocol design.
            logger.warning("iLink notify%s 失败：%s", action, exc)
            return

    async def notify_start(self) -> None:
        await self._notify("start")

    async def notify_stop(self) -> None:
        await self._notify("stop")

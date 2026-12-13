"""Multi-account async iLink channel service."""

from __future__ import annotations

import asyncio
import inspect
import logging
import time
from collections import deque
from dataclasses import dataclass
from typing import Awaitable, Callable, Iterable

from .accounts import AccountStore
from .ilink import Account, ILinkClient, ILinkError, Inbound, StaleTokenError


@dataclass
class BindSession:
    challenge_id: str = ""
    status: str = "created"
    message: str = ""
    qrcode_url: str = ""
    bot_id: str = ""
    user_id: str = ""


class ImService:
    def __init__(self, store: AccountStore,
                 on_message: Callable[[Account, Inbound], Awaitable[list[str] | str | None]], *,
                 logger=None, client_factory=None, base_url: str = "https://ilinkai.weixin.qq.com",
                 note: str = ""):
        self.store = store
        self.on_message = on_message
        self.logger = logger or logging.getLogger(__name__)
        self.client_factory = client_factory or ILinkClient
        self.base_url = base_url
        self.note = note
        self._recent_ids: deque[str] = deque(maxlen=500)
        self._recent_set: set[str] = set()

    async def bind(self, local_tokens=None, on_prompt=print, on_qr=print) -> Account:
        tokens = list(local_tokens if local_tokens is not None else self.store.tokens())[:10]
        started = time.monotonic()
        refreshes = 0
        verify_code = None
        qr_data = await ILinkClient.fetch_qrcode(tokens)
        qrcode = qr_data.get("qrcode")
        if not qrcode:
            raise ILinkError("获取二维码失败：响应中缺少 qrcode")
        qrcode_url = qr_data.get("qrcode_img_content") or ""
        await self._call(on_qr, qrcode_url)
        base_url = self.base_url
        while time.monotonic() - started < 300:
            status_data = await ILinkClient.poll_qr_status(qrcode, verify_code, base_url)
            status = status_data.get("status", "wait")
            if status == "confirmed":
                account = Account(
                    bot_id=status_data.get("ilink_bot_id", ""),
                    token=status_data.get("bot_token", ""),
                    base_url=status_data.get("baseurl") or status_data.get("base_url") or base_url,
                    user_id=status_data.get("ilink_user_id", ""), note=self.note,
                )
                if not account.bot_id or not account.token or not account.user_id:
                    raise ILinkError("绑定成功响应缺少 bot/user/token 字段")
                self.store.upsert(account)
                return account
            if status == "binded_redirect":
                raise ILinkError("该微信已绑定过本实例")
            if status == "verify_code_blocked":
                raise ILinkError("配对码验证失败次数过多")
            if status == "expired":
                refreshes += 1
                if refreshes > 3:
                    raise ILinkError("二维码刷新次数已达上限")
                qr_data = await ILinkClient.fetch_qrcode(tokens)
                qrcode = qr_data.get("qrcode")
                qrcode_url = qr_data.get("qrcode_img_content") or ""
                verify_code = None
                if not qrcode:
                    raise ILinkError("刷新二维码失败")
                await self._call(on_qr, qrcode_url)
                base_url = self.base_url
                continue
            if status == "scaned_but_redirect":
                host = status_data.get("redirect_host")
                if host:
                    base_url = host if host.startswith("https://") else f"https://{host}"
            elif status == "need_verifycode":
                value = await self._call(on_prompt, "请输入微信手机上显示的配对码：")
                verify_code = str(value or "").strip()
                if not verify_code:
                    raise ILinkError("配对码不能为空")
            await asyncio.sleep(1)
        raise ILinkError("扫码绑定超时（5 分钟）")

    async def run(
        self,
        stop: asyncio.Event,
        idle_poll: float = 5.0,
        only_bots: Iterable[str] | None = None,
    ) -> None:
        """常驻运行：没有账号就等着，账号任务全退了再看有没有新账号。

        这样「先把服务起起来、再拿手机扫码绑定」也能生效，不用重开进程——
        扫码成功后 ``im_accounts.json`` 一落盘，下一轮轮询就会把账号接起来。

        ``only_bots`` 用于限定只跑哪些账号：同一个 bot 被两个进程拉消息会
        互相抢游标，所以在 AstrBot 还占着主号时必须把范围收窄。
        """
        wanted = {str(bot_id) for bot_id in (only_bots or ()) if bot_id}
        while not stop.is_set():
            accounts = [
                account
                for account in self.store.load()
                if not account.stale and (not wanted or account.bot_id in wanted)
            ]
            if not accounts:
                self.logger.info(
                    "还没有可运行的微信账号，%.0f 秒后重试（期间可扫码绑定）", idle_poll
                )
                if await _sleep_or_stop(stop, idle_poll):
                    return
                continue
            tasks = [asyncio.create_task(self._safe_run_account(account, stop)) for account in accounts]
            try:
                await asyncio.gather(*tasks, return_exceptions=True)
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            if stop.is_set():
                return
            # 账号任务全部退出（令牌失效等）：稍等再重新加载账号列表
            if await _sleep_or_stop(stop, idle_poll):
                return

    async def _safe_run_account(self, account: Account, stop: asyncio.Event) -> None:
        try:
            await self._run_account(account, stop)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.logger.warning("iLink 账号任务退出（bot=%s）：%s", account.bot_id, exc)

    async def _run_account(self, account: Account, stop: asyncio.Event) -> None:
        client = self.client_factory(account.base_url, account.token, timeout=40.0)
        try:
            await client.notify_start()
            failures = 0
            while not stop.is_set() and not account.stale:
                try:
                    response = await client.get_updates(account.cursor, stop=stop, timeout_s=40.0)
                    failures = 0
                    new_cursor = response.get("get_updates_buf")
                    if new_cursor:
                        account.cursor = new_cursor
                        self.store.upsert(account)
                    for raw in response.get("msgs") or []:
                        if stop.is_set():
                            break
                        if raw.get("message_type") == 2:
                            continue
                        inbound = self._inbound(raw)
                        if not inbound:
                            continue
                        account.context_token = inbound.context_token or account.context_token
                        account.last_active_ms = inbound.create_time_ms or int(time.time() * 1000)
                        self.store.upsert(account)
                        if not self._remember(inbound.message_id):
                            continue
                        try:
                            replies = await self.on_message(account, inbound)
                        except Exception as exc:
                            self.logger.warning("iLink 消息处理失败（bot=%s）：%s", account.bot_id, exc)
                            continue
                        if isinstance(replies, str):
                            replies = [replies]
                        for reply in replies or []:
                            for chunk in split_text(str(reply)):
                                await client.send_text(inbound.user_id, chunk, inbound.context_token)
                except StaleTokenError as exc:
                    self.mark_stale(account.bot_id, str(exc))
                    return
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    failures += 1
                    delay = failures * 2 if failures <= 3 else 30
                    self.logger.warning("iLink 收消息失败（bot=%s，连续第 %s 次）：%s", account.bot_id, failures, exc)
                    if await _sleep_or_stop(stop, delay):
                        return
        finally:
            try:
                await client.notify_stop()
            finally:
                await client.aclose()

    @staticmethod
    def _inbound(raw: dict) -> Inbound | None:
        text_parts = []
        for item in raw.get("item_list") or []:
            item_type = item.get("type")
            if item_type == 1:
                text = (item.get("text_item") or {}).get("text") or ""
            elif item_type == 3:
                text = (item.get("voice_item") or {}).get("text") or ""
            else:
                continue
            if text:
                text_parts.append(text)
        if not text_parts:
            return None
        return Inbound(
            user_id=raw.get("from_user_id", ""), context_token=raw.get("context_token", ""),
            message_id=str(raw.get("message_id", "")), text="\n".join(text_parts),
            create_time_ms=int(raw.get("create_time_ms") or 0),
        )

    def _remember(self, message_id: str) -> bool:
        if not message_id:
            return True
        if message_id in self._recent_set:
            return False
        if len(self._recent_ids) == self._recent_ids.maxlen:
            oldest = self._recent_ids[0]
            self._recent_set.discard(oldest)
        self._recent_ids.append(message_id)
        self._recent_set.add(message_id)
        return True

    async def send_push(self, bot_id: str, user_id: str, text: str) -> bool:
        account = next((item for item in self.store.load() if item.bot_id == bot_id), None)
        if not account:
            self.logger.warning("主动推送失败：找不到 bot=%s", bot_id)
            return False
        if not account.context_token:
            self.logger.warning("主动推送失败：bot=%s 尚无会话令牌，请等待用户发来消息", bot_id)
            return False
        client = self.client_factory(account.base_url, account.token)
        try:
            for chunk in split_text(text):
                await client.send_text(user_id, chunk, account.context_token)
            return True
        except StaleTokenError as exc:
            self.mark_stale(bot_id, str(exc))
            return False
        except Exception as exc:
            self.logger.warning("主动推送失败（bot=%s）：%s", bot_id, exc)
            return False
        finally:
            await client.aclose()

    def mark_stale(self, bot_id: str, reason: str) -> None:
        for account in self.store.load():
            if account.bot_id == bot_id:
                account.stale = True
                self.store.upsert(account)
                self.logger.warning("iLink 账号需重新绑定（bot=%s）：%s", bot_id, reason)
                return

    @staticmethod
    async def _call(callback, *args):
        result = callback(*args)
        return await result if inspect.isawaitable(result) else result


async def _sleep_or_stop(stop: asyncio.Event, seconds: float) -> bool:
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
        return True
    except asyncio.TimeoutError:
        return stop.is_set()


def split_text(text: str, limit: int = 3800) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks = []
    current = ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        if len(current) + len(line) > limit:
            if current:
                chunks.append(current)
            current = line
        else:
            current += line
    if current:
        chunks.append(current)
    return chunks or [""]

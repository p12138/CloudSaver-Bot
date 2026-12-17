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
        idle_poll: float = 15.0,
        only_bots: Iterable[str] | None = None,
    ) -> None:
        """常驻协调：每 ``idle_poll`` 秒重载账号列表，热接入新账号、停掉失效账号。

        旧实现用 ``gather(*all_tasks)`` 等全部账号任务退出才重新读账号文件；
        只要有一个有效账号长期在线（正常情况就是这样），新绑定的账号就永远
        不会被接入，必须重启进程。现在改为协调器模型：账号任务各自常驻，
        协调循环只负责按账号文件增删/更新任务，新绑账号 15 秒内自动接入。

        ``only_bots`` 用于限定只跑哪些账号：同一个 bot 被两个进程拉消息会
        互相抢游标，所以在 AstrBot 还占着主号时必须把范围收窄。
        """
        wanted = {str(bot_id) for bot_id in (only_bots or ()) if bot_id}
        running: dict[str, tuple[asyncio.Task, tuple[str, str, str]]] = {}

        def fingerprint(account: Account) -> tuple[str, str, str]:
            # token 变化意味着重绑；base_url/user 变化也要重建连接
            return (account.token, account.base_url, account.user_id)

        def stop_task(bot_id: str) -> None:
            entry = running.pop(bot_id, None)
            if entry is not None and not entry[0].done():
                entry[0].cancel()

        try:
            while not stop.is_set():
                accounts = [
                    account
                    for account in self.store.load()
                    if not account.stale and (not wanted or account.bot_id in wanted)
                ]
                current_bots = {account.bot_id for account in accounts}

                # 已解绑 / 已 stale / 被范围排除的账号：停掉对应任务
                for bot_id in list(running):
                    if bot_id not in current_bots:
                        stop_task(bot_id)
                        self.logger.info("iLink 账号任务已停止（bot=%s）", bot_id)

                # 新账号补建；token/base_url/user 变化（重绑）则重建
                for account in accounts:
                    fp = fingerprint(account)
                    entry = running.get(account.bot_id)
                    if entry is not None and entry[0].done():
                        stop_task(account.bot_id)
                        entry = None
                    if entry is None or entry[1] != fp:
                        if entry is not None:
                            stop_task(account.bot_id)
                        task = asyncio.create_task(self._safe_run_account(account, stop))
                        running[account.bot_id] = (task, fp)
                        self.logger.info("iLink 账号任务已接入（bot=%s）", account.bot_id)

                if not accounts:
                    self.logger.info(
                        "还没有可运行的微信账号，%.0f 秒后重试（期间可扫码绑定）", idle_poll
                    )
                if await _sleep_or_stop(stop, idle_poll):
                    return
        finally:
            # 进程退出：取消所有账号任务并等待结束
            pending = [entry[0] for entry in running.values()]
            for task in pending:
                if not task.done():
                    task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)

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

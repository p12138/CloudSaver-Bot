from __future__ import annotations

import sys
import asyncio
import importlib
import json
import logging
import re
import time
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.core.message.components import Image, Plain



def _reply_to_chain(reply):
    chain = []
    for part in reply.parts:
        if part.kind == "text":
            chain.append(Plain(part.payload))
        elif part.kind == "image":
            path = str(part.payload)
            chain.append(Image.fromURL(path) if path.startswith("http") else Image.fromFileSystem(path))
    return chain


@register("cloud_saver_watch", "CloudSaver-Bot", "CloudSaver 追更插件", "1.0.0")
class CloudSaverWatchPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        configured_root = (config.get("repo_path") or "").strip()
        self.root = Path(configured_root).expanduser() if configured_root else Path(__file__).resolve().parents[1]
        self._mods = None
        self._pending: dict[str, dict] = {}
        self._dirs: dict[str, dict] = {}
        if (self.root / "config.json").is_file() and (self.root / "csw" / "__init__.py").is_file():
            if str(self.root) not in sys.path:
                sys.path.insert(0, str(self.root))
            # Plugin reloads do not reload csw.* automatically; clear stale modules first.
            for module_name in [name for name in sys.modules if name == "csw" or name.startswith("csw.")]:
                del sys.modules[module_name]
            importlib.invalidate_caches()
            from csw.runtime import build_mods
            self._mods = build_mods(self.root)
            self._mods.update({"push_text": self._push_text, "repo_root": self.root,
                               "allowed_drive_path": self._allowed_drive_path, "drive_client": self._drive_client,
                               "drive_error_text": self._drive_error_text, "list_drive_dir": self._list_drive_dir,
                               "store_path_provider": lambda cfg: self._store(cfg).path})
            router_module = importlib.import_module("csw.router")
            self._router = router_module.Router(self._mods, self._config)
            importlib.import_module("csw.commands").install_all(self._router)
            self._pending = self._router._pending_view
            self._dirs = self._router._dirs_view

    async def initialize(self):
        if self._mods is None:
            logger.error("Invalid CloudSaver-Bot repository root: %s. Set repo_path in the WebUI to the absolute repository path containing config.json and csw/.", self.root)

    def _config(self):
        if self._mods is None:
            raise RuntimeError(f"无效的仓库目录 {self.root}；请在 WebUI 填写 repo_path")
        return self._mods["AppConfig"].load(self.root / "config.json")

    def _ensure_router(self):
        """Build the same router lazily for lightweight test/plugin construction paths."""
        router_module = importlib.import_module("csw.router")
        if not hasattr(self, "_router"):
            self._mods.setdefault("push_text", self._push_text)
            self._mods.setdefault("repo_root", self.root)
            self._mods["allowed_drive_path"] = self._allowed_drive_path
            self._mods["drive_client"] = self._drive_client
            self._mods["drive_error_text"] = self._drive_error_text
            self._mods["list_drive_dir"] = self._list_drive_dir
            self._mods["store_path_provider"] = lambda cfg: self._store(cfg).path
            self._mods.setdefault("ManifestStore", importlib.import_module("csw.manifest").ManifestStore)
            self._mods.setdefault("manifest_root", self.root / "data" / "manifests")
            self._router = router_module.Router(self._mods, self._config)
            importlib.import_module("csw.commands").install_all(self._router)
            self._pending = self._router._pending_view
            self._dirs = self._router._dirs_view
        return router_module

    def _store(self, config):
        path = Path(config.watch.state_file)
        if not path.is_absolute(): path = self.root / path
        return self._mods["StateStore"](path)

    @filter.command("搜索")
    async def search(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("\u4fdd\u5b58")
    async def save_share(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("\u8ffd\u66f4")
    async def follow(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("追更列表")
    async def follow_list(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("追更状态")
    async def follow_status(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.regex(r"^(?:我想看|我要看|想看|找一下|帮我找|搜一下|有没有)\s*(.{1,40})$")
    async def nl_search(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.regex(r"^/?(?:删任务|删剧|确认删任务|确认删剧|只删任务|取消删除)(?:\s+.*)?$")
    async def cleanup_commands(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.regex(r"^(?:删掉|删除|移掉)\s*(.+)$")
    async def nl_delete(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.regex(r"^\s*(\d{1,2})\s*$")
    async def pick_number(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.regex(r"^\s*(下一页|下页|翻页|继续|上一页|上页|第\s*\d{1,2}\s*页)\s*$")
    async def flip_page(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("取消")
    async def cancel_pick(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    async def _push_text(self, ctx, text: str):
        try:
            from astrbot.api.message_components import Plain
            from astrbot.core.message.message_event_result import MessageChain
            umo = getattr(ctx, "origin", "") or getattr(ctx, "user_id", None) or ctx
            await self.context.send_message(umo, MessageChain([Plain(text)]))
        except Exception as exc:
            logger.warning("网盘管理消息推送失败: %s", exc)

    async def _drive_client(self, cfg):
        qas = self._mods["QasClient"](cfg.qas.base_url, cfg.qas.token)
        cookie = await asyncio.to_thread(qas.quark_cookie)
        if not cookie:
            raise self._mods["DriveError"]("qas 里没有夸克 cookie，请先在 qas 重新登录。")
        return self._mods["QuarkDrive"](cookie)

    def _drive_error_text(self, exc):
        if "qas 里没有夸克 cookie" in str(exc):
            return "qas 里没有夸克 cookie，请先在 qas 重新登录。"
        if getattr(exc, "code", 0) == 31001 or "登录" in str(exc):
            return "夸克登录已失效，请在 qas 重新登录后再试。"
        return str(exc)

    def _allowed_drive_path(self, path: str, roots: list[str]) -> bool:
        norm = self._mods["norm_path"]
        within = self._mods["is_within"]
        return any(within(root, norm(path)) for root in roots)

    async def _dispatch(self, event):
        router_types = self._ensure_router()
        ctx = router_types.Context(user_id=event.unified_msg_origin, channel="astrbot",
                                  origin=event.unified_msg_origin, raw=event)
        return await self._router.handle(event.get_message_str() or event.message_str, ctx)

    @filter.command("目录")
    async def drive_directory(self, event: AstrMessageEvent):
        reply = await self._dispatch(event)
        if reply is None:
            return
        event.stop_event()
        chain = _reply_to_chain(reply)
        if chain:
            yield event.chain_result(chain)

    def _list_drive_dir(self, drive, path):
        fid = drive.resolve_path(path)
        raw = drive.list_dir(fid)
        items = [self._mods["DriveItem"](it.fid, it.name, it.is_dir, it.size,
                                           self._mods["norm_path"](path + "/" + it.name)) for it in raw]
        items.sort(key=lambda it: (not it.is_dir, it.name.casefold()))
        return fid, items

    async def _drive_adapter(self, event):
        reply = await self._dispatch(event)
        if reply is None:
            return
        event.stop_event()
        chain = _reply_to_chain(reply)
        if chain:
            yield event.chain_result(chain)

    @filter.command("移动")
    async def drive_move(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("复制")
    async def drive_copy(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("重命名")
    async def drive_rename(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("确认操作")
    async def drive_confirm(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("取消操作")
    async def drive_cancel(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("归位")
    async def organize_preview(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("确认归位")
    async def organize_confirm(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("取消归位")
    async def organize_cancel(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("新建")
    async def drive_mkdir(self, event: AstrMessageEvent):
        async for result in self._drive_adapter(event): yield result

    @filter.command("清理")
    async def clean_start(self, event: AstrMessageEvent):
        router_types = self._ensure_router()
        ctx = router_types.Context(user_id=event.unified_msg_origin, channel="astrbot",
                                   origin=event.unified_msg_origin, raw=event)
        reply = await self._router.handle(event.get_message_str() or event.message_str, ctx)
        if reply is None:
            return
        event.stop_event()
        yield event.chain_result(_reply_to_chain(reply))

    @filter.regex(r"^(?:清理|清掉|清除|删除|删掉|扫描|扫)(?:一下|一遍)?\s*(?:网盘|所有|全部)?\s*(?:的)?\s*.{0,20}$")
    async def clean_start_nl(self, event: AstrMessageEvent):
        router_types = self._ensure_router()
        ctx = router_types.Context(user_id=event.unified_msg_origin, channel="astrbot",
                                   origin=event.unified_msg_origin, raw=event)
        reply = await self._router.handle(event.get_message_str() or event.message_str, ctx)
        if reply is None:
            return
        event.stop_event()
        yield event.chain_result(_reply_to_chain(reply))

    @filter.regex(r"^(?:清理|清掉|清除|删除|删掉|扫|扫描).{0,20}(?:文件|后缀|扩展名).{0,20}$")
    async def clean_help(self, event: AstrMessageEvent):
        router_types = self._ensure_router()
        ctx = router_types.Context(user_id=event.unified_msg_origin, channel="astrbot",
                                   origin=event.unified_msg_origin, raw=event)
        reply = await self._router.handle(event.get_message_str() or event.message_str, ctx)
        if reply is None:
            return
        event.stop_event()
        yield event.chain_result(_reply_to_chain(reply))

    @filter.command("确认清理")
    async def clean_confirm(self, event: AstrMessageEvent):
        router_types = self._ensure_router()
        ctx = router_types.Context(user_id=event.unified_msg_origin, channel="astrbot",
                                   origin=event.unified_msg_origin, raw=event)
        reply = await self._router.handle(event.get_message_str() or event.message_str, ctx)
        if reply is None:
            return
        event.stop_event()
        yield event.chain_result(_reply_to_chain(reply))

    @filter.command("取消清理")
    async def clean_cancel(self, event: AstrMessageEvent):
        router_types = self._ensure_router()
        ctx = router_types.Context(user_id=event.unified_msg_origin, channel="astrbot",
                                   origin=event.unified_msg_origin, raw=event)
        reply = await self._router.handle(event.get_message_str() or event.message_str, ctx)
        if reply is None:
            return
        event.stop_event()
        yield event.chain_result(_reply_to_chain(reply))

    @filter.regex(r"^(?:清空|删除|格式化)(?:整个|全部|所有)?(?:网盘|云盘|目录|文件)(?:的)?(?:所有)?(?:文件)?$")
    async def clean_dangerous(self, event: AstrMessageEvent):
        router_types = self._ensure_router()
        ctx = router_types.Context(user_id=event.unified_msg_origin, channel="astrbot",
                                   origin=event.unified_msg_origin, raw=event)
        reply = await self._router.handle(event.get_message_str() or event.message_str, ctx)
        if reply is None:
            return
        event.stop_event()
        yield event.chain_result(_reply_to_chain(reply))

    @filter.regex(r"^(?:还没(?:删除|清理)?(?:完成|删完|删好|好)(?:吗|么|没|呢)?[？?]?|(?:清理|删除)?(?:进度|到哪了|到哪|还差多少|还要多久|多久好|完成了吗|删完了吗|删好了吗|好了吗)[？?]?|(?:清理|清|删除|删)(?:完了|好了|完|没完)(?:吗|么|没|呢)?[？?]?)$")
    async def clean_progress(self, event: AstrMessageEvent):
        router_types = self._ensure_router()
        ctx = router_types.Context(user_id=event.unified_msg_origin, channel="astrbot",
                                   origin=event.unified_msg_origin, raw=event)
        reply = await self._router.handle(event.get_message_str() or event.message_str, ctx)
        if reply is None:
            return
        event.stop_event()
        yield event.chain_result(_reply_to_chain(reply))

    @filter.regex(r".+")
    async def clean_busy_fallback(self, event: AstrMessageEvent):
        router_types = self._ensure_router()
        ctx = router_types.Context(user_id=event.unified_msg_origin, channel="astrbot",
                                   origin=event.unified_msg_origin, raw=event)
        reply = await self._router.handle(event.get_message_str() or event.message_str, ctx)
        if reply is None:
            return
        event.stop_event()
        yield event.chain_result(_reply_to_chain(reply))

    async def terminate(self):
        if getattr(self, "_router", None) is None:
            return
        if getattr(self._router, "clean_flow", None):
            self._router.clean_flow.terminate()
        if getattr(self._router, "drive_flow", None):
            self._router.drive_flow.terminate()

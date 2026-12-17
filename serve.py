"""Standalone CLI and resident entry point for CloudSaver-Bot."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import time
from pathlib import Path
from types import SimpleNamespace

from csw.clean import filter_junk, summarize as summarize_junk
from csw.commands.write import follow_once
from csw.config import AppConfig, WatchItem
from csw.im import Account, AccountStore, ImService, ascii_qr, save_png
from csw.im.ilink import ILinkError
from csw.llm import LLMClient, ToolResponse, create_llm_client
from csw.router import Context, Router
from csw.commands import install_all
from csw.runtime import build_mods

logger = logging.getLogger("csw.im")

HELP_TEXT = (
    "直接说话就行，不用记指令。比如：\n"
    "我想看流浪地球2\n"
    "保存第2个\n"
    "删掉网盘里的 xxx 会跟你确认\n"
    "分享 xxx\n"
    "看看网盘目录\n"
    "把 xx 移到 xx\n"
    "追更 庆余年\n"
    "马上追更一遍\n"
    "看看有什么垃圾文件\n\n"
    "中文快捷词（不用斜杠，直接发）：目录、追更列表、追更状态、清理、取消"
)


def _store_for(config: AppConfig) -> AccountStore:
    path = Path(config.im.accounts_file)
    if not path.is_absolute():
        path = Path(config.source_path or ".").resolve().parent / path
    return AccountStore(path)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CloudSaver-Bot standalone service")
    subparsers = parser.add_subparsers(dest="command", required=True)
    commands = (
        ("bind", "Bind a personal WeChat account"),
        ("list", "List bound WeChat accounts"),
        ("unbind", "Remove a bound account"),
        ("test", "Send a test message"),
        ("run", "Run the resident IM service"),
        ("web", "Run the Web UI and resident IM service in one process"),
        ("import-astrbot", "Import accounts from AstrBot config"),
    )
    for name, help_text in commands:
        child = subparsers.add_parser(name, help=help_text)
        child.add_argument("--config", default="config.json", help="Config file path")
        child.add_argument("--verbose", action="store_true", help="Enable debug logging")
        if name == "bind":
            child.add_argument("--note", default="")
        elif name == "unbind":
            child.add_argument("account", help="bot_id or all")
        elif name == "test":
            child.add_argument("bot_id")
            child.add_argument("--text", default="CloudSaver-Bot 测试消息")
        elif name == "import-astrbot":
            child.add_argument("--source", default="", help="AstrBot cmd_config.json path")
        elif name == "run":
            child.add_argument(
                "--bot", action="append", default=[], metavar="BOT_ID",
                help="只运行指定 bot_id（可重复；默认运行全部账号）",
            )
        elif name == "web":
            child.add_argument("--host", default="127.0.0.1")
            child.add_argument("--port", type=int, default=8765)
            child.add_argument("--token", default="", help="Web access token; defaults to WEB_TOKEN")
            child.add_argument(
                "--bot", action="append", default=[], metavar="BOT_ID",
                help="只运行指定 bot_id（可重复；默认运行全部账号）",
            )

    return parser


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _account_list(store: AccountStore) -> int:
    accounts = store.load()
    if not accounts:
        print("还没有绑定任何微信")
        return 0
    print(f"{'bot_id':32}  {'备注':16}  {'绑定人':28}  {'状态':10}  最近活跃")
    for account in accounts:
        active = str(account.last_active_ms) if account.last_active_ms else "—"
        state = "需重新绑定" if account.stale else "正常"
        print(f"{account.bot_id:32.32}  {account.note:16.16}  {account.user_id:28.28}  {state:10}  {active}")
    return 0


def import_astrbot(source: str | Path, store: AccountStore) -> list[Account]:
    # AstrBot 的 cmd_config.json 实测带 UTF-8 BOM，必须用 utf-8-sig
    payload = json.loads(Path(source).read_text(encoding="utf-8-sig"))
    platforms = payload.get("platform") or payload.get("platforms") or []
    imported = []
    for platform in platforms:
        if platform.get("type") != "weixin_oc":
            continue
        token = platform.get("weixin_oc_token") or ""
        bot_id = platform.get("weixin_oc_account_id") or ""
        if not token or not bot_id:
            continue
        raw_contexts = platform.get("weixin_oc_context_tokens") or {}
        if isinstance(raw_contexts, str):
            try:
                raw_contexts = json.loads(raw_contexts)
            except ValueError:
                raw_contexts = {}
        contexts = raw_contexts if isinstance(raw_contexts, dict) else {}
        user_id = next(iter(contexts), "")
        context_token = contexts.get(user_id, "") if user_id else ""
        account = Account(
            bot_id=bot_id, token=token,
            base_url=(platform.get("weixin_oc_base_url") or "https://ilinkai.weixin.qq.com").rstrip("/"),
            user_id=user_id, note="AstrBot 导入",
            cursor=platform.get("weixin_oc_sync_buf") or "",
            context_token=context_token,
        )
        store.upsert(account)
        imported.append(account)
    return imported


async def make_drive_client(config: AppConfig, mods):
    """按统一顺序取夸克 cookie 再建 Drive。

    取值顺序由 ``mods["quark_cookie"]`` 实现：config.json 的
    ``search.quark_cookie`` → 环境变量 ``QUARK_COOKIE``。
    不依赖 AstrBot，个人微信模式也能直接跑。
    """

    def build():
        return mods["quark_cookie"](config, mods)

    cookie = await asyncio.to_thread(build)
    if not cookie:
        raise mods["DriveError"](
            "没有可用的夸克 cookie：请在设置页填写夸克 Cookie，或在 "
            "config.json 的 search.quark_cookie / 环境变量 QUARK_COOKIE 配置。"
        )
    return mods["QuarkDrive"](cookie)


async def _run_bind(config: AppConfig, store: AccountStore, note: str) -> int:
    root = Path(config.source_path).resolve().parent

    def on_qr(url: str) -> None:
        """二维码过期时 bind 会再调一次，所以这里每次都完整打印一遍。"""
        print("用手机微信扫码（5 分钟内有效）：")
        image = save_png(url, root / "data" / "bind-qr.png")
        if image:
            print(f"二维码图片：{image}")
        art = ascii_qr(url)
        if art:
            print(art)
        print(f"或复制到浏览器打开：{url}")

    service = ImService(store, _reply_not_configured, base_url=config.im.base_url, note=note)
    try:
        account = await service.bind(
            store.tokens(),
            on_qr=on_qr,
            on_prompt=lambda prompt: input(prompt),
        )
        print(f"绑定成功：{account.bot_id}（{account.user_id}）")
        return 0
    except ILinkError as exc:
        print(f"绑定失败：{exc}")
        return 1


async def _reply_not_configured(_account, _inbound):
    return None


def _build_llm_client(config: AppConfig, mods, llm_config, router, llm_tools: dict) -> LLMClient | None:
    client = create_llm_client(llm_config)
    if client is None:
        return None

    # 把网盘白名单根目录写进 system prompt，模型才知道从哪开始浏览/删除，
    # 否则它会从 "/" 列目录被拒，只能反复来问用户要准确路径。
    roots = [str(root) for root in (getattr(getattr(llm_config, "manage", None), "roots", None) or []) if root]
    if roots and hasattr(client, "system_prompt"):
        client.system_prompt = (
            f"{client.system_prompt}\n\n用户网盘允许操作的根目录（浏览/删除/分享只能在这些目录内）：\n"
            + "\n".join(f"- {root}" for root in roots)
            + "\n用户说片名要删除时，先用 list_drive 从这些根目录开始逐层查找准确路径。"
        )

    if getattr(client, "tools", None) is None:
        client.tools = {}
    if not hasattr(client, "register_tool"):
        return client

    async def config_provider():
        result = router.config_provider()
        if hasattr(result, "__await__"):
            result = await result
        if hasattr(result, "manage") and getattr(result.manage, "roots", None):
            nonlocal llm_config
            llm_config = result
        return result

    async def drive_client():
        result = mods["drive_client"](llm_config)
        if hasattr(result, "__await__"):
            result = await result
        return result

    def cache_key(origin: str, keyword: str) -> str:
        return f"{origin}|{keyword}"

    def prune_llm_state(now: float) -> None:
        for store in (llm_tools["search_cache"], llm_tools["pending_deletes"]):
            for key, value in list(store.items()):
                if now - value.get("at", value.get("created", now)) > 600:
                    store.pop(key, None)
        sessions = getattr(llm_tools.get("client"), "sessions", None)
        if sessions is not None:
            sessions.prune(now)
    llm_tools["prune"] = prune_llm_state
    llm_tools["client"] = client

    async def search_resource(keyword: str, origin: str = "") -> str:
        keyword = (keyword or "").strip()
        if not keyword:
            return "请先告诉我搜索什么。"
        try:
            cfg = await config_provider()
            service = mods["SearchService"](cfg, mods)
            results = await asyncio.to_thread(service.search, keyword)
            results = [item for item in results if mods["extract_uid"](item.url).startswith("quark:")]
            if cfg.filter.require_title_match:
                results = [item for item in results if keyword.lower() in (item.title or "").lower()]
            results = sorted(results, key=lambda item: (bool(item.published), item.published or ""), reverse=True)
            seen: set[str] = set()
            unique = []
            for item in results:
                key = item.title or item.url
                if key not in seen:
                    seen.add(key)
                    unique.append(item)
            entries = [
                {"title": mods["display_title"](item.title or ""), "url": item.url,
                 "size": "", "date": item.published or ""}
                for item in unique[:6]
            ]
            if not entries:
                return f"没有找到「{keyword}」的可转存夸克资源。"
            llm_tools["search_cache"][cache_key(origin, keyword)] = {
                "entries": entries, "at": time.time(),
            }
            lines = [f"「{keyword}」搜索结果（保存时用序号 1-{len(entries)}）："]
            for index, entry in enumerate(entries, 1):
                meta = " ".join(part for part in (entry["size"], entry["date"]) if part)
                lines.append(f"{index}. {entry['title']} | {meta} | {entry['url']}")
            return "\n".join(lines)
        except Exception as exc:
            logger.warning("LLM search_resource 失败：%s", exc)
            return f"搜索失败：{exc}"

    async def save_resource(keyword: str, index: int, origin: str = "") -> str:
        keyword = (keyword or "").strip()
        try:
            index = int(index)
        except (TypeError, ValueError):
            return "序号必须是数字。"
        cached = llm_tools["search_cache"].get(cache_key(origin, keyword))
        if not cached or asyncio.get_running_loop().time() - cached["at"] > 600:
            return "没有找到这次会话的搜索缓存，请先搜索资源。"
        entries = cached["entries"]
        if index < 1 or index > len(entries):
            return f"序号无效，当前只有 1-{len(entries)}。"
        entry = entries[index - 1]
        try:
            cfg = await config_provider()
            if cfg.save.engine != "quark":
                return "当前保存引擎不是 quark，LLM 转存暂不可用。"
            cookie = await asyncio.to_thread(mods["quark_cookie"], cfg, mods)
            if not cookie:
                return "没有可用的夸克 cookie，无法转存。"
            parent = (cfg.watch.items[0].save_path if cfg.watch.items else "") or "/"
            folder = mods["sanitize_name"](entry["title"])
            saver = mods["QuarkSaver"](cookie)

            def save():
                result = saver.save(
                    entry["url"], parent, folder,
                    max_wait=cfg.save.max_wait, batch_size=cfg.save.batch_size,
                    max_depth=cfg.save.max_depth,
                )
                try:
                    mods["ManifestStore"](mods["manifest_root"]).save(folder, result.folder, result.files)
                except Exception as exc:
                    logger.warning("保存文件清单失败：%s", exc)
                return result

            result = await asyncio.to_thread(save)
            return f"已保存「{entry['title']}」\n{result.summary()}"
        except Exception as exc:
            logger.warning("LLM save_resource 失败：%s", exc)
            return f"保存失败：{exc}"

    async def list_drive(path: str = "/", origin: str = "") -> str:
        path = mods["norm_path"](path or "/")
        try:
            cfg = await config_provider()
            if not mods["allowed_drive_path"](path, cfg.manage.roots):
                roots = "、".join(str(root) for root in cfg.manage.roots) or "（未配置）"
                return f"只能浏览配置允许的网盘目录。允许的根目录：{roots}。请从这些目录开始浏览。"
            drive = await drive_client()
            _fid, items = await asyncio.to_thread(mods["list_drive_dir"], drive, path)
            lines = [f"{path}（{len(items)} 项）："]
            for index, item in enumerate(items, 1):
                kind = "目录" if item.is_dir else "文件"
                size = mods["fmt_size"](int(item.size or 0)) if not item.is_dir else ""
                lines.append(f"{index}. {item.name} | {kind}" + (f" | {size}" if size else ""))
            return "\n".join(lines)
        except Exception as exc:
            logger.warning("LLM list_drive 失败：%s", exc)
            return f"列目录失败：{exc}"

    async def request_delete(path: str, origin: str = "") -> str:
        path = mods["norm_path"](path or "")
        try:
            if not origin:
                # 会话上下文缺失时无法做二次确认，宁可不执行也不能落空 key。
                return "无法确认发起会话，删除请求被拒绝。"
            cfg = llm_config
            roots = cfg.manage.roots
            if not mods["allowed_drive_path"](path, roots):
                return "这个路径不在允许操作的目录范围内，不能删除。"
            if path in roots:
                return "不允许删除白名单根目录本身。"
            drive = await drive_client()
            item = await asyncio.to_thread(drive.stat, path)
            if not mods["allowed_drive_path"](item.path or path, roots):
                return "这个路径不在允许操作的目录范围内，不能删除。"
            llm_tools["pending_deletes"][origin] = {
                "fids": [item.fid], "paths": [item.path or path],
                "names": [item.name], "created": time.time(),
            }
            return ("已向用户发起删除确认，请转告用户回复「确认删除」执行、"
                    f"「取消删除」放弃。待删除：{item.path or path}。")
        except Exception as exc:
            logger.warning("LLM request_delete 失败：%s", exc)
            return f"删除预览失败：{exc}"

    async def share_file(path: str, origin: str = "") -> str:
        path = mods["norm_path"](path or "")
        try:
            cfg = await config_provider()
            if not mods["allowed_drive_path"](path, cfg.manage.roots):
                return "只能分享配置允许的网盘目录内的文件。"
            drive = await drive_client()
            item = await asyncio.to_thread(drive.stat, path)
            result = await asyncio.to_thread(
                drive.share, [item.fid], item.name or mods["sanitize_name"](path),
            )
            message = f"分享链接：{result.url}"
            if result.passcode:
                message += f"\n提取码：{result.passcode}"
            return message
        except Exception as exc:
            logger.warning("LLM share_file 失败：%s", exc)
            return f"分享失败：{exc}"

    async def list_watch(origin: str = "") -> str:
        try:
            cfg = await config_provider()
            items = cfg.watch.items
            if not items:
                return "当前没有追更关键词，可以说“追更 名称”添加。"
            store_path = mods["store_path_provider"](cfg)
            try:
                def load_stats():
                    with mods["state_lock"](store_path, timeout=3):
                        store = mods["StateStore"](store_path)
                        return {keyword: store.stats(keyword) for keyword in [item.keyword for item in items]}

                stats = await asyncio.to_thread(load_stats)
            except TimeoutError:
                return "快照正忙，请稍后再试。"
            lines = ["已配置的追更项："]
            for item in items:
                state = "启用" if item.enabled else "停用"
                info = stats.get(item.keyword, {})
                lines.append(
                    f"- {item.keyword} | {state} | 保存到 {item.save_path or '/'} | 来源 {getattr(item, 'source', 'auto') or 'auto'}"
                    f" | 基线 {info.get('baseline', 0)} 已建 {info.get('created', 0)} 待转存 {info.get('pending', 0)} 失败 {info.get('failed', 0)}"
                )
            return "\n".join(lines)
        except Exception as exc:
            logger.warning("LLM list_watch 失败：%s", exc)
            return f"读取追更列表失败：{exc}"

    async def add_watch(keyword: str, save_path: str = "", origin: str = "") -> str:
        keyword = (keyword or "").strip()
        if not keyword:
            return "请先告诉我要追更的关键词。"
        try:
            cfg = await config_provider()
            if any(item.keyword == keyword for item in cfg.watch.items):
                return f"关键词“{keyword}”已在追更列表中，无需重复添加。"
            roots = [str(root) for root in (getattr(cfg.manage, "roots", None) or []) if root]
            target = mods["norm_path"](save_path or (roots[0] if roots else "/"))
            cfg.watch.items.append(WatchItem(keyword=keyword, save_path=target, source="auto", enabled=True))
            await asyncio.to_thread(cfg.atomic_save)
            return (
                f"已添加追更“{keyword}”，保存到 {target}。追更 cron 每天 09:00/21:00 自动运行，"
                f"也可以对我说“马上追更 {keyword}”。"
            )
        except Exception as exc:
            logger.warning("LLM add_watch 失败：%s", exc)
            return f"添加追更失败：{exc}"

    async def remove_watch(keyword: str, origin: str = "") -> str:
        keyword = (keyword or "").strip()
        if not keyword:
            return "请告诉我要移除的关键词。"
        try:
            cfg = await config_provider()
            match = next((item for item in cfg.watch.items if item.keyword == keyword), None)
            if match is None:
                return f"追更列表中没有关键词“{keyword}”。"
            cfg.watch.items.remove(match)
            await asyncio.to_thread(cfg.atomic_save)
            return f"已移除追更“{keyword}”。"
        except Exception as exc:
            logger.warning("LLM remove_watch 失败：%s", exc)
            return f"移除追更失败：{exc}"

    async def run_follow(keyword: str, origin: str = "") -> str:
        keyword = (keyword or "").strip()
        if not keyword:
            return "请告诉我要马上追更哪个关键词。"
        try:
            cfg = await config_provider()
            watch = next((item for item in cfg.watch.items if item.keyword == keyword), None)
            if watch is None:
                return f"配置中没有关键词“{keyword}”，请先说“追更 {keyword}”添加。"
            return await follow_once(rt=SimpleNamespace(mods=mods), config=cfg, keyword=keyword)
        except Exception as exc:
            logger.warning("LLM run_follow 失败：%s", exc)
            return f"追更失败：{exc}"

    def roots_text(cfg, action: str) -> str:
        roots = "、".join(str(root) for root in (getattr(cfg.manage, "roots", None) or [])) or "尚未配置"
        return f"只能{action}允许根目录下的文件，允许根目录：{roots}。请从这些目录开始操作。"

    async def move_file(path: str, target: str, origin: str = "") -> str:
        path = mods["norm_path"](path or "")
        target = mods["norm_path"](target or "")
        try:
            cfg = await config_provider()
            if not mods["allowed_drive_path"](path, cfg.manage.roots):
                return roots_text(cfg, "移动")
            if not mods["allowed_drive_path"](target, cfg.manage.roots):
                return roots_text(cfg, "移动到")
            drive = await drive_client()
            item = await asyncio.to_thread(drive.stat, path)
            target_fid = await asyncio.to_thread(drive.resolve_path, target)
            target_info = await asyncio.to_thread(drive.stat, target)
            if not target_info.is_dir:
                return f"目标 {target} 不是目录，无法移动。"
            task_id = await asyncio.to_thread(drive.move, [item.fid], target_fid)
            kind = "目录" if item.is_dir else "文件"
            return f"已将{kind} {item.path or path} 移动到 {target}，任务：{task_id}"
        except Exception as exc:
            logger.warning("LLM move_file 失败：%s", exc)
            return f"移动失败：{exc}"

    async def copy_file(path: str, target: str, origin: str = "") -> str:
        path = mods["norm_path"](path or "")
        target = mods["norm_path"](target or "")
        try:
            cfg = await config_provider()
            if not mods["allowed_drive_path"](path, cfg.manage.roots):
                return roots_text(cfg, "复制")
            if not mods["allowed_drive_path"](target, cfg.manage.roots):
                return roots_text(cfg, "复制到")
            drive = await drive_client()
            item = await asyncio.to_thread(drive.stat, path)
            target_fid = await asyncio.to_thread(drive.resolve_path, target)
            target_info = await asyncio.to_thread(drive.stat, target)
            if not target_info.is_dir:
                return f"目标 {target} 不是目录，无法复制。"
            task_id = await asyncio.to_thread(drive.copy, [item.fid], target_fid)
            kind = "目录" if item.is_dir else "文件"
            return f"已将{kind} {item.path or path} 复制到 {target}，任务：{task_id}"
        except Exception as exc:
            logger.warning("LLM copy_file 失败：%s", exc)
            return f"复制失败：{exc}"

    async def rename_file(path: str, new_name: str, origin: str = "") -> str:
        path = mods["norm_path"](path or "")
        new_name = (new_name or "").strip()
        if not new_name:
            return "请告诉我新的名称。"
        try:
            cfg = await config_provider()
            if not mods["allowed_drive_path"](path, cfg.manage.roots):
                return roots_text(cfg, "重命名")
            drive = await drive_client()
            item = await asyncio.to_thread(drive.stat, path)
            await asyncio.to_thread(drive.rename, item.fid, new_name)
            kind = "目录" if item.is_dir else "文件"
            return f"已将{kind} {item.path or path} 重命名为 {new_name}。"
        except Exception as exc:
            logger.warning("LLM rename_file 失败：%s", exc)
            return f"重命名失败：{exc}"

    async def scan_junk(path: str = "", origin: str = "") -> str:
        path = mods["norm_path"](path or "")
        try:
            cfg = await config_provider()
            roots = [str(root) for root in (getattr(cfg.manage, "roots", None) or []) if root]
            target = mods["norm_path"](path or (roots[0] if roots else "/"))
            if not mods["allowed_drive_path"](target, cfg.manage.roots):
                return roots_text(cfg, "扫描")
            drive = await drive_client()
            await asyncio.to_thread(drive.resolve_path, target)
            _fid, items = await asyncio.to_thread(mods["list_drive_dir"], drive, target)
            junk = filter_junk(items)
            summary = summarize_junk(junk)
            lines = [f"{target} 扫描到 {summary['count']} 个垃圾文件，共 {mods['fmt_size'](summary['bytes'])}。"]
            for entry in junk[:10]:
                lines.append(f"- {entry.path or entry.name} | {mods['fmt_size'](int(entry.size or 0))}")
            if summary["count"] > 10:
                lines.append(f"……另有 {summary['count'] - 10} 个未列出")
            lines.append("我只做只读扫描，不会删文件。要清理就说「清理网盘垃圾」，扫描完再回「确认清理」。")
            return "\n".join(lines)
        except Exception as exc:
            logger.warning("LLM scan_junk 失败：%s", exc)
            return f"扫描失败：{exc}"

    async def sync_tool(name: str, handler, arguments: dict):
        # origin 的剥除与强制注入已由 csw/llm.py 的 _run_tool 统一负责，
        # 这里原样透传（request_delete 等工具的签名都带 origin 形参）。
        arguments = dict(arguments or {})
        if asyncio.iscoroutinefunction(handler):
            return await handler(**arguments)
        return await asyncio.to_thread(handler, **arguments)

    def tool_handler(name: str, handler):
        async def wrapped(**arguments):
            arguments.setdefault("origin", "")
            tool: ToolResponse = await sync_tool(name, handler, arguments)
            if not isinstance(tool, ToolResponse):
                tool = ToolResponse(str(tool))
            if tool.pending_delete is not None:
                llm_tools["pending_deletes"][arguments.get("origin", "")] = tool.pending_delete
            return tool
        return wrapped

    object_tools = {
        "search_resource": search_resource,
        "save_resource": save_resource,
        "list_drive": list_drive,
        "request_delete": request_delete,
        "share_file": share_file,
        "list_watch": list_watch,
        "add_watch": add_watch,
        "remove_watch": remove_watch,
        "run_follow": run_follow,
        "move_file": move_file,
        "copy_file": copy_file,
        "rename_file": rename_file,
        "scan_junk": scan_junk,
    }
    # 每个工具只能声明它真实接受的参数，否则模型按 schema 传 keyword/index
    # 给只收 path 的 request_delete，直接 TypeError（真机实测踩过）。
    tool_schemas = {
        "search_resource": {
            "type": "object",
            "properties": {"keyword": {"type": "string", "description": "要搜索的片名/关键词"}},
            "required": ["keyword"],
        },
        "save_resource": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "之前搜索用过的关键词"},
                "index": {"type": "integer", "description": "搜索结果序号，从 1 开始"},
            },
            "required": ["keyword", "index"],
        },
        "list_drive": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "网盘目录路径，默认 /"}},
            "required": [],
        },
        "request_delete": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "要删除的网盘文件/目录的准确路径"}},
            "required": ["path"],
        },
        "share_file": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "要分享的网盘文件/目录的准确路径"}},
            "required": ["path"],
        },
        "list_watch": {"type": "object", "properties": {}, "required": []},
        "add_watch": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "要追更的关键词"},
                "save_path": {"type": "string", "description": "可选保存目录，默认使用允许根目录中的第一个"},
            },
            "required": ["keyword"],
        },
        "remove_watch": {
            "type": "object",
            "properties": {"keyword": {"type": "string", "description": "要移除的追更关键词"}},
            "required": ["keyword"],
        },
        "run_follow": {
            "type": "object",
            "properties": {"keyword": {"type": "string", "description": "要立即追更的关键词"}},
            "required": ["keyword"],
        },
        "move_file": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "要移动的准确路径"},
                "target": {"type": "string", "description": "目标目录的准确路径"},
            },
            "required": ["path", "target"],
        },
        "copy_file": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "要复制的准确路径"},
                "target": {"type": "string", "description": "目标目录的准确路径"},
            },
            "required": ["path", "target"],
        },
        "rename_file": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "要重命名的准确路径"},
                "new_name": {"type": "string", "description": "新名称"},
            },
            "required": ["path", "new_name"],
        },
        "scan_junk": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "可选扫描目录，默认第一个允许根目录"}},
            "required": [],
        },
    }
    tool_descriptions = {
        "search_resource": "搜索网盘转存资源，返回带标题的候选列表",
        "save_resource": "把之前搜索的关键字和结果编号转存到自己的网盘",
        "list_drive": "列出当前网盘目录中的文件和子目录，删除/移动前用于确认准确路径",
        "request_delete": "请求删除确认，不直接删除文件；调用后提示用户回复确认删除",
        "share_file": "为指定网盘文件生成分享链接",
        "list_watch": "列出已配置的追更关键词、启用状态、保存路径、来源和快照统计",
        "add_watch": "添加追更关键词，默认保存到允许根目录，已存在时必须拒绝重复添加",
        "remove_watch": "按关键词移除追更配置",
        "run_follow": "立即为指定关键词执行一轮追更转存",
        "move_file": "在允许的网盘根目录内移动文件或目录到目标目录",
        "copy_file": "在允许的网盘根目录内复制文件或目录到目标目录",
        "rename_file": "在允许的网盘根目录内重命名文件或目录",
        "scan_junk": "只读扫描垃圾文件并返回数量、大小和示例，不执行删除",
    }
    for name, handler in object_tools.items():
        client.register_tool(name, tool_descriptions[name], tool_schemas[name], tool_handler(name, handler))
    return client


def build_runtime(config: AppConfig, store: AccountStore):
    """Assemble config/store/mods/router/LLM/on_message shared by run and web."""
    logger = logging.getLogger("csw.im")
    repo_root = Path(config.source_path).resolve().parent
    state_file = Path(config.watch.state_file)
    if not state_file.is_absolute():
        state_file = repo_root / state_file

    async def drive_client(cfg):
        return await make_drive_client(cfg, mods)

    def drive_error_text(exc):
        if "没有可用的夸克 cookie" in str(exc):
            return ("没有可用的夸克 cookie：请在设置页填写夸克 Cookie，或在 "
                    "config.json 的 search.quark_cookie / 环境变量 QUARK_COOKIE 配置。")
        if getattr(exc, "code", 0) == 31001 or "登录" in str(exc):
            return "夸克登录已失效：请更新 config.json 的 search.quark_cookie，或在设置页粘贴新的 Cookie。"
        return str(exc)

    def allowed_drive_path(path, roots):
        return any(mods["is_within"](root, mods["norm_path"](path)) for root in roots)

    def list_drive_dir(drive, path):
        fid = drive.resolve_path(path)
        raw = drive.list_dir(fid)
        items = [mods["DriveItem"](it.fid, it.name, it.is_dir, it.size, mods["norm_path"](path + "/" + it.name)) for it in raw]
        items.sort(key=lambda it: (not it.is_dir, it.name.casefold()))
        return fid, items

    mods = build_mods(repo_root, extras={
        "drive_client": drive_client, "drive_error_text": drive_error_text,
        "allowed_drive_path": allowed_drive_path, "list_drive_dir": list_drive_dir,
        "store_path_provider": lambda _cfg: state_file,
    })
    mods["repo_root"] = repo_root
    router = Router(mods, lambda: AppConfig.load(config.source_path))
    install_all(router)
    llm_tools = {"search_cache": {}, "pending_deletes": {}}
    llm_client = _build_llm_client(config, mods, config, router, llm_tools)

    async def on_message(account: Account, inbound):
        allowed = config.im.allow_from or ([account.user_id] if account.user_id else [])
        if inbound.user_id not in allowed:
            return ["当前微信没有使用权限。"]
        text = inbound.text.strip()
        origin = f"ilink:{inbound.user_id}"
        normalized = text.replace(" ", "").replace("\u3000", "")
        now = time.time()
        prune = llm_tools.get("prune")
        if prune is not None:
            prune(now)
        for key, value in list(llm_tools["search_cache"].items()):
            if now - value.get("at", now) > 600:
                llm_tools["search_cache"].pop(key, None)
        pending = llm_tools["pending_deletes"].get(origin)
        if pending is not None and now - pending["created"] > 600:
            llm_tools["pending_deletes"].pop(origin, None)
            pending = None
        if normalized in ("确认删除", "/确认删除"):
            if pending is None:
                return ["没有待确认的删除操作。"]
            llm_tools["pending_deletes"].pop(origin, None)
            try:
                drive_result = mods["drive_client"](config)
                drive = await drive_result if hasattr(drive_result, "__await__") else drive_result
                await asyncio.to_thread(drive.delete_sync, pending["fids"])
                return [f"已删除：{'、'.join(pending['names'])}（已进回收站）"]
            except Exception as exc:
                logger.warning("LLM 确认删除失败：%s", exc)
                return [f"删除失败：{exc}"]
        if normalized in ("取消删除", "/取消删除"):
            llm_tools["pending_deletes"].pop(origin, None)
            if pending is None:
                return ["没有待确认的删除操作。"]
            return ["已取消删除操作。"]
        if pending is not None and normalized in ("取消", "/取消"):
            llm_tools["pending_deletes"].pop(origin, None)
            return ["已取消删除操作。"]
        if text == "/ping":
            return ["pong"]
        if text == "/id":
            return [f"user_id: {inbound.user_id}\nbot_id: {account.bot_id}\n备注: {account.note or '（无）'}"]
        if normalized in ("/help", "帮助", "help"):
            return [HELP_TEXT]
        ctx = Context(user_id=inbound.user_id, channel="ilink", origin=origin,
                      raw=SimpleNamespace(account=account, inbound=inbound))
        reply = await router.handle(text, ctx)
        if reply is None:
            if llm_client is not None:
                try:
                    reply_function = getattr(llm_client, "reply", lambda: None)
                    answer = await asyncio.to_thread(reply_function, inbound.text, origin)
                    if hasattr(answer, "__await__"):
                        answer = await answer
                    if callable(answer):
                        answer = None
                    if isinstance(answer, str) and answer:
                        return [answer]
                except Exception:
                    logger.warning("LLM 调用失败，降级为默认回复", exc_info=True)
            return [f"收到：{inbound.text}"]
        if not hasattr(reply, "parts"):
            return [str(reply)]
        output = []
        for part in reply.parts:
            if part.kind == "text":
                output.append(str(part.payload))
            elif part.kind == "image":
                path = str(part.payload)
                if path.startswith(("http://", "https://")):
                    output.append(f"海报：{path}")
                else:
                    client = service.client_factory(account.base_url, account.token)
                    try:
                        await client.send_image(
                            inbound.user_id, path, inbound.context_token
                        )
                    except Exception as exc:
                        logger.warning("iLink 发送本地图片失败：%s：%s", path, exc)
                    finally:
                        await client.aclose()
        return ["\n".join(output)] if output else []

    service = ImService(store, on_message, logger=logger, base_url=config.im.base_url)

    async def push_text(ctx, text):
        bot_id = getattr(getattr(ctx.raw, "account", None), "bot_id", "")
        if not bot_id:
            logger.warning("iLink 主动推送缺少 bot_id，跳过发送")
            return
        await service.send_push(bot_id, ctx.user_id, text)

    mods["push_text"] = push_text
    return SimpleNamespace(
        config=config, store=store, logger=logger, repo_root=repo_root,
        mods=mods, router=router, service=service, on_message=on_message,
        make_drive_client=lambda: make_drive_client(config, mods),
    )


async def _run_web(config: AppConfig, store: AccountStore, *, host: str, port: int, token: str,
                   only_bots: list[str] | None = None) -> int:
    token = (token or os.environ.get("WEB_TOKEN") or "").strip()

    try:
        from csw.web.app import create_app
        import uvicorn
    except ImportError as exc:
        raise RuntimeError("Web UI 需要可选依赖：pip install 'fastapi>=0.110' 'uvicorn>=0.27'") from exc

    runtime = build_runtime(config, store)
    app = create_app(runtime, token)
    uv_config = uvicorn.Config(app, host=host, port=port, log_level="info", lifespan="off")
    server = uvicorn.Server(uv_config)
    server.install_signal_handlers = lambda: None
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    runtime.logger.info("Web UI 已启动：http://%s:%s", host, port)

    async def run_im():
        await runtime.service.run(stop, only_bots=only_bots)
        server.should_exit = True

    await asyncio.gather(server.serve(), run_im())
    return 0


async def _run_service(config: AppConfig, store: AccountStore, only_bots: list[str] | None = None) -> int:
    runtime = build_runtime(config, store)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    runtime.logger.info("iLink 通道已启动；共享路由层已接入全部指令")
    if only_bots:
        runtime.logger.info("只运行指定账号：%s", ", ".join(only_bots))
    await runtime.service.run(stop, only_bots=only_bots)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    _setup_logging(args.verbose)
    try:
        config = AppConfig.load(args.config)
        store = _store_for(config)
        if args.command == "list":
            return _account_list(store)
        if args.command == "unbind":
            if args.account == "all":
                count = len(store.load())
                store.save([])
                print(f"已解绑 {count} 个账号")
                return 0
            if store.remove(args.account):
                print(f"已解绑 {args.account}")
            else:
                print(f"未找到账号：{args.account}")
            return 0
        if args.command == "import-astrbot":
            source = args.source
            if not source:
                print("请用 --source 指定 AstrBot 的 cmd_config.json 路径")
                print("例如：--source /vol1/@appdata/astrbot/data/cmd_config.json")
                return 1
            imported = import_astrbot(source, store)
            if not imported:
                print("没有导入任何账号：检查 --source 是否指向 AstrBot 数据目录下的 cmd_config.json，")
                print("且里面有 type=weixin_oc 且 enable=true 的平台项")
                return 1
            print(f"已导入 {len(imported)} 个账号")
            return 0
        if args.command == "bind":
            return asyncio.run(_run_bind(config, store, args.note))
        if args.command == "test":
            account = next((item for item in store.load() if item.bot_id == args.bot_id), None)
            if not account:
                print(f"未找到账号：{args.bot_id}")
                return 1

            async def send_test():
                service = ImService(store, _reply_not_configured)
                return await service.send_push(account.bot_id, account.user_id, args.text)

            if asyncio.run(send_test()):
                print("测试消息发送成功")
                return 0
            print("测试消息发送失败，请查看日志原因")
            return 1
        if args.command == "run":
            return asyncio.run(_run_service(config, store, args.bot))
        if args.command == "web":
            # 忽略 unit 遗留的 --bot 单号限制：监听 im_accounts.json 内全部有效账号。
            # 如需按账号隔离（避免同一 bot 被两进程拉取），改回 only_bots=args.bot。
            return asyncio.run(_run_web(config, store, host=args.host, port=args.port,
                                        token=args.token, only_bots=None))
    except (OSError, ValueError, ILinkError) as exc:
        logging.getLogger("csw.im").error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Standalone CLI and resident entry point for CloudSaver-Bot."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import signal
from pathlib import Path
from types import SimpleNamespace

from csw.config import AppConfig
from csw.im import Account, AccountStore, ImService, ascii_qr, save_png
from csw.im.ilink import ILinkError
from csw.router import Context, Router
from csw.commands import install_all
from csw.runtime import build_mods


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
            # 同一个 bot 只能有一个进程拉消息，否则会互相抢游标。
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
    ``search.quark_cookie`` → 环境变量 ``QUARK_COOKIE`` → qas 兜底。
    这里不再单独依赖 qas，否则「不装 AstrBot」的个人微信模式根本跑不起来。
    """

    def build():
        return mods["quark_cookie"](config, mods)

    cookie = await asyncio.to_thread(build)
    if not cookie:
        raise mods["DriveError"](
            "没有可用的夸克 cookie：请在 config.json 的 search.quark_cookie 里填，"
            "或配置 qas 让它提供。"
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


async def _run_service(config: AppConfig, store: AccountStore, only_bots: list[str] | None = None) -> int:
    logger = logging.getLogger("csw.im")
    repo_root = Path(config.source_path).resolve().parent
    state_file = Path(config.watch.state_file)
    if not state_file.is_absolute():
        state_file = repo_root / state_file

    async def drive_client(cfg):
        return await make_drive_client(cfg, mods)

    def drive_error_text(exc):
        if "没有可用的夸克 cookie" in str(exc) or "qas 里没有夸克 cookie" in str(exc):
            return ("没有可用的夸克 cookie：请在 config.json 的 search.quark_cookie 里填，"
                    "或配置 qas 让它提供。")
        if getattr(exc, "code", 0) == 31001 or "登录" in str(exc):
            return "夸克登录已失效：请更新 config.json 的 search.quark_cookie，或在 qas 重新登录。"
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

    async def on_message(account: Account, inbound):
        allowed = config.im.allow_from or ([account.user_id] if account.user_id else [])
        if inbound.user_id not in allowed:
            return ["当前微信没有使用权限。"]
        text = inbound.text.strip()
        if text == "/ping":
            return ["pong"]
        if text == "/id":
            return [f"user_id: {inbound.user_id}\nbot_id: {account.bot_id}\n备注: {account.note or '（无）'}"]
        if text == "/help":
            return ["可用指令：/ping /id /help /搜索 片名 /保存 链接 /追更 链接 /追更列表 /追更状态 /目录 路径 /移动 1,3 到 目录 /复制 /重命名 /确认操作 /取消操作 /归位 /确认归位 /取消归位 /新建 /清理 /确认清理 /清理进度 /取消清理"]
        ctx = Context(user_id=inbound.user_id, channel="ilink", origin=f"ilink:{inbound.user_id}",
                      raw=SimpleNamespace(account=account, inbound=inbound))
        reply = await router.handle(text, ctx)
        if reply is None:
            return [f"收到：{inbound.text}"]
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
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    logger.info("iLink 通道已启动；共享路由层已接入全部指令")
    if only_bots:
        logger.info("只运行指定账号：%s", ", ".join(only_bots))
    await service.run(stop, only_bots=only_bots)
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
    except (OSError, ValueError, ILinkError) as exc:
        logging.getLogger("csw.im").error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

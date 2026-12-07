"""Read-only directory browsing, page navigation, and search cancellation."""

from __future__ import annotations

import logging
import asyncio
import re
import time

from csw.router import Part, Reply, cmd, regex

log = logging.getLogger(__name__)
_PAGE = r"^\s*(下一页|下页|翻页|继续|上一页|上页|第\s*\d{1,2}\s*页)\s*$"


def register_netdisk(router, register_paging_only=False, register_commands_only=False) -> None:
    if not register_commands_only:
        async def flip_page(text, match, ctx, rt):
            mods, state = rt.mods, rt.state(ctx)
            command = mods["parse_page_command"](text)
            if command is None:
                return Reply.text("现在没有可翻页的内容。发‘目录’看网盘，或发‘我想看 片名’搜片。")
            pending = state.get("pending")
            if pending:
                direction, value = command
                current = pending["page"]
                pages = mods["total_pages"](len(pending["entries"]))
                target = current + value if direction == "next" else current - value if direction == "prev" else value - 1
                if target == current:
                    return Reply.text(f"已经在第 {current + 1} 页了")
                if target < 0 or target >= pages:
                    return Reply.text(f"只有 {pages} 页")
                pending["page"] = target
                text = _page_fallback(mods, pending, target, pages)
                from csw.commands.search import reply_style

                if reply_style(rt.config_provider()) == "card":
                    try:
                        image = await _render_page(mods, pending["entries"], target, pending["poster"], pending["info"],
                                                   pending["total_found"], pending["matched"],
                                                   pending["total_alive"], pending["total_dead"])
                        if image:
                            return Reply([Part("image", image),
                                          Part("text", f"第 {target + 1}/{pages} 页 · 共 {len(pending['entries'])} 条")])
                    except Exception:
                        log.exception("翻页卡片渲染失败，退回文字列表")
                poster = pending.get("poster")
                if poster:
                    return Reply([Part("image", poster), Part("text", text)])
                return Reply.text(text)

            directory = state.get("dirs")
            if directory:
                direction, value = command
                current = directory.get("page", 0)
                pages = mods["directory_total_pages"](len(directory["items"]))
                target = current + value if direction == "next" else current - value if direction == "prev" else value - 1
                if target == current:
                    return Reply.text(f"已经在第 {current + 1} 页了")
                if target < 0:
                    return Reply.text("已经是第一页了")
                if target >= pages:
                    return Reply.text(f"只有 {pages} 页")
                directory["page"] = target
                return Reply.text(_render_dir_page(mods, directory, target))
            return Reply.text("现在没有可翻页的内容。发‘目录’看网盘，或发‘我想看 片名’搜片。")

        router.register("paging", regex(_PAGE), flip_page)
    if register_paging_only:
        return

    async def directory_command(text, match, ctx, rt):
        mods = rt.mods
        cfg = rt.config_provider()
        arg = _command_arg(text, "目录")
        requested_page = 0
        page_match = re.search(r"(?:^|\s+)(\d+)$", arg)
        if page_match:
            prefix = arg[:page_match.start()].strip()
            requested_page = max(0, int(page_match.group(1)) - 1)
            arg = prefix
        root_match = mods["match_root"](cfg.manage.roots, arg) if arg and not arg.startswith("/") else None
        path = root_match or (mods["norm_path"](arg) if arg else cfg.manage.roots[0])
        if not rt.mods["allowed_drive_path"](path, cfg.manage.roots):
            return Reply.text("只能浏览这些目录：" + "、".join(cfg.manage.roots))
        try:
            drive = await rt.mods["drive_client"](cfg)
            stat = await asyncio.to_thread(drive.stat, path)
            if not stat.is_dir:
                return Reply.text(f"{path} 是文件，不是目录。发「目录 {path.rsplit('/', 1)[0] or '/'}」看它上一级。")
            fid, items = await asyncio.to_thread(rt.mods["list_drive_dir"], drive, path)
        except Exception as exc:
            if "找不到夸克网盘路径" in str(exc):
                return Reply.text(f"没找到这个目录：{path}")
            return Reply.text(rt.mods["drive_error_text"](exc))
        directory = {"path": path, "fid": fid, "items": items, "page": 0, "at": time.time()}
        rt.state(ctx)["dirs"] = directory
        if not items:
            return Reply.text("这个目录是空的。")
        pages = mods["directory_total_pages"](len(items))
        requested_page = min(requested_page, pages - 1)
        directory["page"] = requested_page
        return Reply.text(_render_dir_page(mods, directory, requested_page))

    router.register("directory", cmd("目录"), directory_command)


def register_cancel(router) -> None:
    async def cancel(text, match, ctx, rt):
        rt.clear_pending_expiration(ctx.user_id)
        removed = rt.state(ctx).pop("pending", None)
        return Reply.text("已取消待选。" if removed else "当前没有待选的搜索结果。")

    router.register("cancel", cmd("取消"), cancel)


def _command_arg(text: str, name: str) -> str:
    value = text.strip()
    if value.startswith("/"):
        value = value[1:]
    return value[len(name):].strip() if value.startswith(name) else ""


def _render_page(mods, entries, page, poster, info, total_found, matched, total_alive, total_dead):
    from csw.commands.search import _render_page as render
    return render(mods, entries, page, poster, info, total_found, matched, total_alive, total_dead)


def _page_fallback(mods, state, page, pages):
    from csw.commands.search import _page_fallback as fallback
    return fallback(mods, state["entries"], page, pages, state["total_found"], state["matched"],
                    state["total_alive"], state["total_dead"], state["unknown"], state["filtered"])


def _render_dir_page(mods, directory, page):
    items = directory["items"]
    pages = mods["directory_total_pages"](len(items))
    shown = mods["directory_page_entries"](items, page)
    offset = page * mods["DIR_PAGE_SIZE"]
    path = directory["path"]
    count_label = f"第 {page + 1}/{pages} 页" if pages > 1 else f"显示 {len(shown)} 项"
    lines = [f"{path}（共 {len(items)} 项，{count_label}）"]
    lines.extend(f"{offset + index:2d} {'/' if item.is_dir else ' '} {item.name}" for index, item in enumerate(shown, 1))
    if pages > 1:
        lines.append("发「下一页」「上一页」或「第 3 页」翻页（序号是全量序号）；"
                     "「移动 1,3 到 个人影视」按上面的序号操作")
    else:
        lines.append("发「移动 1,3 到 个人影视」「重命名 1 新名字」；目录加 / 前缀")
    return "\n".join(lines)

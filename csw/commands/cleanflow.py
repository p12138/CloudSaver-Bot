"""Shared cleanup command handlers."""

import re

from csw.clean import CLEAN_PROGRESS_PATTERN
from csw.cleanflow import CleanFlow
from csw.router import Reply, cmd, regex


def register_cleanflow(router):
    if getattr(router, "clean_flow", None) is None:
        CleanFlow(router)

    async def clean_start(text, match, ctx, rt):
        value = text[1:] if text.startswith("/") else text
        path_arg = value[len("清理"):].strip()
        depth = rt.mods["parse_clean_depth"](text)
        ext, rejected = ((None, False) if path_arg.startswith("/") else
                         rt.mods["parse_clean_ext"]("清理 " + path_arg))
        if rejected:
            return Reply.text(
                f"暂不支持批量删除 {ext} 文件（只支持 nfo/url/htm/html/db/log/txt 这类附属文件）。"
            )
        if ext:
            path_arg = ""
        return await rt.clean_flow.start(ctx, path_arg, exts=(ext,) if ext else None, depth=depth)

    async def clean_start_nl(text, match, ctx, rt):
        if re.fullmatch(CLEAN_PROGRESS_PATTERN, text):
            return None
        if re.fullmatch(r"^(?:清理|清掉|清除|删除|删掉|扫|扫描).{0,20}(?:文件|后缀|扩展名).{0,20}$", text):
            return None
        ext, rejected = rt.mods["parse_clean_ext"](text)
        depth = rt.mods["parse_clean_depth"](text)
        if rejected:
            return Reply.text(
                f"暂不支持批量删除 {ext} 文件（只支持 nfo/url/htm/html/db/log/txt 这类附属文件）。"
            )
        if ext:
            return await rt.clean_flow.start(ctx, "", exts=(ext,), depth=depth)
        if any(token in text for token in ("垃圾", "nfo", "扫描", "清理")):
            return await rt.clean_flow.start(ctx, "", depth=depth)
        return None

    async def clean_help(text, match, ctx, rt):
        if re.fullmatch(r"^(?:清空|删除|格式化)(?:整个|全部|所有)?(?:网盘|云盘|目录|文件)(?:的)?(?:所有)?(?:文件)?$", text):
            return None
        return Reply.text(
            "网盘文件清理请用这几种说法：\n"
            "- 清理网盘垃圾（扫描 nfo/url/htm/html/db/log/txt 等附属文件）\n"
            "- 清理 nfo（只清指定后缀）\n"
            "- 清理 nfo 只清这一层（不进子目录）\n"
            "- 清理 nfo 前2层（限定递归深度）\n"
            "- 删任务 <剧名> / 删剧 <剧名>（删除 qas 追更任务）"
        )

    async def clean_confirm(text, match, ctx, rt):
        return await rt.clean_flow.confirm(ctx)

    async def clean_cancel(text, match, ctx, rt):
        return await rt.clean_flow.cancel(ctx)

    async def clean_dangerous(text, match, ctx, rt):
        return await rt.clean_flow.dangerous()

    async def clean_progress(text, match, ctx, rt):
        return await rt.clean_flow.progress(ctx)

    async def clean_busy_fallback(text, match, ctx, rt):
        return await rt.clean_flow.busy(ctx, text)

    router.register("clean_start", cmd("清理"), clean_start)
    router.register("clean_confirm", cmd("确认清理"), clean_confirm)
    router.register("clean_cancel", cmd("取消清理"), clean_cancel)
    router.register(
        "clean_dangerous",
        regex(r"^(?:清空|删除|格式化)(?:整个|全部|所有)?(?:网盘|云盘|目录|文件)(?:的)?(?:所有)?(?:文件)?$"),
        clean_dangerous,
    )
    router.register("clean_progress", regex(CLEAN_PROGRESS_PATTERN), clean_progress)
    router.register(
        "clean_start_nl",
        regex(r"^(?:清理|清掉|清除|删除|删掉|扫描|扫)(?:一下|一遍)?\s*(?:网盘|所有|全部)?\s*(?:的)?\s*.{0,20}$"),
        clean_start_nl,
    )
    router.register(
        "clean_help",
        regex(r"^(?:清理|清掉|清除|删除|删掉|扫|扫描).{0,20}(?:文件|后缀|扩展名).{0,20}$"),
        clean_help,
    )
    router.register("clean_busy_fallback", regex(r".+"), clean_busy_fallback)

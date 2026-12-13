"""Task and drama deletion previews, confirmations, and safe manifest cleanup."""

from __future__ import annotations

import asyncio
import logging
import re
import time
import unicodedata

from csw.router import Reply, cmd, regex

log = logging.getLogger(__name__)
_NATURAL = r"^(?:删掉|删除|移掉)\s*(.+)$"
_NUMBER = r"^\s*(\d{1,2})\s*$"


def _normalized(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "").casefold()
    return re.sub(r"\s+", "", value)


def match_tasks(tasks: list[dict], query: str) -> list[dict]:
    needle = _normalized(query)
    if not needle:
        return []
    matches = []
    for task in tasks:
        name = str(task.get("taskname") or "")
        normalized = _normalized(name)
        if normalized and (needle in normalized or normalized in needle):
            matches.append(task)
    return matches


def register_cleanup(router) -> None:
    async def delete_task(text, match, ctx, rt):
        query = _command_arg(text, "删任务")
        return await _start_delete(rt, ctx, query, "task", explicit=True)

    async def delete_drama(text, match, ctx, rt):
        query = _command_arg(text, "删剧")
        return await _start_delete(rt, ctx, query, "drama", explicit=True)

    async def delete_nl(text, match, ctx, rt):
        query = match.group(1).strip()
        try:
            cfg, tasks = await _list_tasks(rt)
        except Exception:
            log.exception("读取追更任务失败，自然语言删除请求放行")
            return None
        matches = match_tasks(tasks, query)
        if not matches:
            return None
        return await _preview_or_choose(rt, ctx, matches, "drama")

    async def choose_delete(text, match, ctx, rt):
        state = rt.state(ctx)
        pending = state.get("pending_delete")
        if not pending or not pending.get("candidates"):
            return None
        index = int(match.group(1))
        candidates = pending["candidates"]
        if index < 1 or index > len(candidates):
            return Reply.text(f"序号无效，请回复 1-{len(candidates)}。")
        task = candidates[index - 1]
        return await _prepare_preview(rt, ctx, task, pending["kind"])

    async def confirm_task(text, match, ctx, rt):
        pending = _pending(rt, ctx)
        if pending is None:
            return Reply.text("没有待确认的删除操作")
        return await _delete_task_only(rt, ctx, pending)

    async def confirm_drama(text, match, ctx, rt):
        pending = _pending(rt, ctx)
        if pending is None:
            return Reply.text("没有待确认的删除操作")
        if pending.get("kind") != "drama":
            return Reply.text("当前待确认的是删任务操作，请回复「确认删任务」执行。")
        if pending.get("manifest_missing"):
            result = await _delete_task_only(rt, ctx, pending, clear_pending=False)
            if result.texts() and result.texts()[0].startswith("删除追更任务失败："):
                return result
            rt.state(ctx).pop("pending_delete", None)
            return Reply.text("没有文件清单，已只删除任务")
        return await _delete_drama(rt, ctx, pending)

    async def only_task(text, match, ctx, rt):
        pending = _pending(rt, ctx)
        if pending is None:
            return Reply.text("没有待确认的删除操作")
        return await _delete_task_only(rt, ctx, pending)

    async def cancel_delete(text, match, ctx, rt):
        pending = rt.state(ctx).pop("pending_delete", None)
        return Reply.text("已取消删除操作。" if pending else "没有待确认的删除操作")

    router.register("delete_task", cmd("删任务"), delete_task)
    router.register("delete_drama", cmd("删剧"), delete_drama)
    router.register("delete_nl", regex(_NATURAL), delete_nl)
    # The existing numeric save handler remains in main.py; only claim a number when delete candidates await selection.
    router.register("delete_number", regex(_NUMBER), choose_delete)
    router.register("confirm_delete_task", cmd("确认删任务"), confirm_task)
    router.register("confirm_delete_drama", cmd("确认删剧"), confirm_drama)
    router.register("delete_only_task", cmd("只删任务"), only_task)
    router.register("cancel_delete", cmd("取消删除"), cancel_delete)


def _command_arg(text: str, name: str) -> str:
    value = (text or "").strip()
    if value.startswith("/"):
        value = value[1:]
    return value[len(name):].strip() if value.startswith(name) else ""


def _remove_watch_task(rt, cfg, taskname):
    watch = getattr(cfg, "watch", None)
    items = list(getattr(watch, "items", None) or [])
    kept = [item for item in items if getattr(item, "keyword", "") != taskname]
    if len(kept) == len(items):
        return False
    cfg.watch.items = kept
    cfg.atomic_save()
    return True


async def _list_tasks(rt):
    cfg = rt.config_provider()
    tasks = [
        {"taskname": item.keyword, "savepath": item.save_path or "/"}
        for item in (getattr(cfg, "watch", None).items or [])
    ]
    return cfg, tasks


async def _start_delete(rt, ctx, query: str, kind: str, *, explicit: bool):
    try:
        _cfg, tasks = await _list_tasks(rt)
    except Exception as exc:
        return Reply.text(f"读取任务失败：{exc}") if explicit else None
    matches = match_tasks(tasks, query)
    if not matches:
        if not explicit:
            return None
        names = [str(task.get("taskname") or "") for task in tasks]
        suffix = "\n" + "\n".join(f"- {name}" for name in names) if names else ""
        return Reply.text("没有匹配的任务。现有任务：" + suffix)
    return await _preview_or_choose(rt, ctx, matches, kind)


async def _preview_or_choose(rt, ctx, matches: list[dict], kind: str):
    if len(matches) == 1:
        return await _prepare_preview(rt, ctx, matches[0], kind)
    rt.state(ctx)["pending_delete"] = {
        "kind": kind,
        "taskname": "",
        "files": [],
        "candidates": matches,
        "created": time.time(),
    }
    lines = ["找到多个匹配的任务，请回复序号选择："]
    lines.extend(f"- {index}. {task.get('taskname') or ''}" for index, task in enumerate(matches, 1))
    return Reply.text("\n".join(lines))


async def _prepare_preview(rt, ctx, task: dict, kind: str):
    taskname = str(task.get("taskname") or "")
    savepath = str(task.get("savepath") or "/")
    pending = {
        "kind": kind,
        "taskname": taskname,
        "files": [],
        "candidates": [],
        "created": time.time(),
    }
    if kind == "drama":
        store = rt.mods["ManifestStore"](rt.mods["manifest_root"])
        manifest = await asyncio.to_thread(store.load, taskname)
        pending["manifest_missing"] = manifest is None
        if manifest:
            pending["files"] = list(manifest.get("files") or [])
    rt.state(ctx)["pending_delete"] = pending
    if kind == "task":
        return Reply.text(
            "准备删除追更任务：\n"
            f"- 任务：{taskname}\n"
            f"- 保存目录：{savepath}\n"
            "- 网盘文件：保留\n"
            "回复「确认删任务」执行，「取消删除」放弃。"
        )
    if pending.get("manifest_missing"):
        return Reply.text(
            "准备删除：\n"
            f"- 任务：{taskname}\n"
            f"- 保存目录：{savepath}\n"
            "- 文件：没有保存清单（该任务是在清单记录上线前保存的），无法精准删除文件\n"
            "回复「确认删任务」只删追更任务；文件请在夸克 App 里手动删。"
        )
    files = pending["files"]
    lines = [
        "准备删除：",
        f"- 任务：{taskname}",
        f"- 保存目录：{savepath}",
        f"- 文件：{len(files)} 个（清单记录）",
    ]
    lines.extend(f"  - {path}" for path in files[:8])
    if len(files) > 8:
        lines.append(f"  - …另有 {len(files) - 8} 个")
    lines.extend([
        "回复「确认删剧」= 任务+文件一起删；回复「只删任务」= 只删追更任务；「取消删除」放弃。",
        "文件删除会进夸克回收站，可恢复。",
    ])
    return Reply.text("\n".join(lines))


def _pending(rt, ctx):
    pending = rt.state(ctx).get("pending_delete")
    if pending and time.time() - pending.get("created", time.time()) <= 300:
        return pending
    rt.state(ctx).pop("pending_delete", None)
    return None


async def _delete_task_only(rt, ctx, pending, *, clear_pending=True):
    try:
        cfg = rt.config_provider()
        taskname = pending["taskname"]
        await asyncio.to_thread(_remove_watch_task, rt, cfg, taskname)
        store = rt.mods["ManifestStore"](rt.mods["manifest_root"])
        await asyncio.to_thread(store.remove, taskname)
        if clear_pending:
            rt.state(ctx).pop("pending_delete", None)
        return Reply.text(f"已删除追更任务「{taskname}」，网盘文件保留。")
    except Exception as exc:
        return Reply.text(f"删除追更任务失败：{exc}")


async def _delete_drama(rt, ctx, pending):
    taskname = pending["taskname"]
    files = list(pending.get("files") or [])
    cfg = rt.config_provider()
    try:
        client = rt.mods["DriveWalker"](rt.mods["quark_cookie"](cfg, rt.mods))
    except Exception as exc:
        return Reply.text(f"删除追剧失败：{exc}")
    ok = fail = skipped = 0
    for offset in range(0, len(files), 10):
        batch = files[offset:offset + 10]
        results = await asyncio.gather(
            *(asyncio.to_thread(client.delete, path) for path in batch),
            return_exceptions=True,
        )
        for result in results:
            if result is None:
                ok += 1
            elif isinstance(result, rt.mods["DriveError"]) and result.not_found:
                skipped += 1
            else:
                fail += 1
    try:
        await asyncio.to_thread(_remove_watch_task, rt, cfg, taskname)
        store = rt.mods["ManifestStore"](rt.mods["manifest_root"])
        await asyncio.to_thread(store.remove, taskname)
    except Exception as exc:
        return Reply.text(f"文件处理完成（{ok} 个删除，{fail} 个失败，{skipped} 个已不存在），但删除追更任务失败：{exc}")
    rt.state(ctx).pop("pending_delete", None)
    if not files:
        message = f"已删除追更任务「{taskname}」，清单中没有文件需要清理。"
    elif ok == 0 and fail:
        message = f"已删除追更任务「{taskname}」，文件清理失败 {fail} 个，请手动检查网盘。"
    elif fail:
        message = f"已删除追更任务「{taskname}」，文件清理成功 {ok} 个、失败 {fail} 个；成功删除的文件已进夸克回收站，可恢复。"
    elif ok:
        message = f"已删除追更任务「{taskname}」并清理 {ok} 个文件（0 个失败）；文件在夸克回收站，可恢复。"
    else:
        message = f"已删除追更任务「{taskname}」，清单中的文件均已不存在。"
    return Reply.text(message)

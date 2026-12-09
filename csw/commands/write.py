"""Write commands shared by chat adapters."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, timedelta
from pathlib import Path

from csw.router import PENDING_TTL, Reply, cmd, regex

log = logging.getLogger(__name__)


def _store_path(rt, config):
    result = Path(config.watch.state_file)
    if not result.is_absolute():
        result = Path(config.source_path or ".").resolve().parent / result
    return result


def _command_arg(text, name):
    value = (text or "").strip()
    if value.startswith("/"):
        value = value[1:]
    return value[len(name):].strip() if value.startswith(name) else ""


def _save_receipt_manifest(rt, taskname, savepath, files):
    rt.mods["ManifestStore"](rt.mods["manifest_root"]).save(taskname, savepath, files)


def _engine(cfg) -> str:
    return getattr(getattr(cfg, "save", None), "engine", "quark") or "quark"


# ---------- 转存引擎：直连夸克 ----------


def _make_saver(rt, cfg):
    """返回 (saver, 错误文案)；engine=qas 时返回 (None, None)。有网络调用，要放线程里跑。"""
    if _engine(cfg) != "quark":
        return None, None
    cookie = rt.mods["quark_cookie"](cfg, rt.mods)
    if not cookie:
        return None, "没有可用的夸克 cookie：请在 config.json 的 search.quark_cookie 填，或配置 qas 让它提供。"
    return rt.mods["QuarkSaver"](cookie), None


def _save_via_quark(rt, cfg, url, parent, folder):
    saver, err = _make_saver(rt, cfg)
    if err:
        raise RuntimeError(err)
    result = saver.save(
        url, parent, folder,
        max_wait=cfg.save.max_wait, batch_size=cfg.save.batch_size, max_depth=cfg.save.max_depth,
    )
    try:
        _save_receipt_manifest(rt, folder, result.folder, result.files)
    except Exception as exc:
        log.warning("保存文件清单失败：%s", exc)
    return result


# ---------- 转存引擎：qas ----------


def _ensure_qas_task(rt, cfg, store_path, taskname, url, savepath, enddate):
    with rt.mods["state_lock"](store_path, timeout=30):
        qas = rt.mods["QasClient"](cfg.qas.base_url, cfg.qas.token)
        existing = {task.get("taskname") or "" for task in qas.list_tasks()}
        if taskname in existing:
            return True
        qas.add_task(taskname=taskname, shareurl=url, savepath=savepath, enddate=enddate)
        return False


def _save_number_via_qas(rt, ctx, cfg, picked, taskname):
    qas = rt.mods["QasClient"](cfg.qas.base_url, cfg.qas.token)
    savepath = cfg.watch.items[0].save_path if cfg.watch.items else "/"
    if not savepath:
        savepath = "/"
    store_path = _store_path(rt, cfg)
    enddate = (date.today() + timedelta(days=cfg.watch.task_enddate_days)).strftime("%Y-%m-%d") if cfg.watch.task_enddate_days > 0 else None
    exists = _ensure_qas_task(rt, cfg, store_path, taskname, picked["url"], savepath, enddate)
    rt.state(ctx).pop("pending", None)
    if exists:
        return Reply.text(f"qas 中已存在任务「{taskname}」，未重复创建。")
    try:
        receipt = qas.run_now(taskname)
        lines = receipt.lines
        if receipt.files:
            try:
                _save_receipt_manifest(rt, taskname, savepath, receipt.files)
            except Exception as exc:
                log.warning("保存文件清单失败：%s", exc)
    except rt.mods["QasError"] as exc:
        log.exception("qas 立即触发失败，任务已创建")
        return Reply.text(f"任务「{taskname}」已创建；立即触发失败（{exc}），后续由 qas 定时执行。")
    message = f"已保存「{picked['title']}」\n" + "\n".join(lines) if lines else f"已保存「{picked['title']}」到 {savepath}，qas 已开始转存。"
    return Reply.text(message)


def _save_share_via_qas(rt, config, name, url):
    qas = rt.mods["QasClient"](config.qas.base_url, config.qas.token)
    store_path = _store_path(rt, config)
    savepath = f"{config.watch.items[0].save_path.rstrip('/')}/{name}" if config.watch.items and config.watch.items[0].save_path else f"/{name}"
    enddate = (date.today() + timedelta(days=config.watch.task_enddate_days)).strftime("%Y-%m-%d") if config.watch.task_enddate_days > 0 else None
    exists = _ensure_qas_task(rt, config, store_path, name, url, savepath, enddate)
    if exists:
        return Reply.text(f"qas 中已存在任务“{name}”，未重复创建。")
    try:
        receipt = qas.run_now(name)
        lines = receipt.lines
        if receipt.files:
            try:
                _save_receipt_manifest(rt, name, savepath, receipt.files)
            except Exception as exc:
                log.warning("保存文件清单失败：%s", exc)
    except rt.mods["QasError"] as exc:
        return Reply.text(f"任务“{name}”已创建；立即触发失败（{exc}），后续由 qas 定时执行。")
    message = f"已创建任务“{name}”并请求 qas 立即执行，保存目录：{savepath}"
    if lines:
        message += "\n" + "\n".join(lines)
    return Reply.text(message)


# ---------- 序号保存 ----------


async def save_number(text, match, ctx, rt):
    if rt.state(ctx).get("pending_delete"):
        return None
    state = rt.state(ctx).get("pending")
    if not state:
        if rt.pending_recently_expired(ctx.user_id):
            return Reply.text('之前的搜索结果已过期（超过 30 分钟），发"我想看 片名"重新搜索。')
        return None
    if time.time() - state["created"] > PENDING_TTL:
        rt.mark_pending_expired(ctx.user_id)
        return Reply.text('之前的搜索结果已过期（超过 30 分钟），发"我想看 片名"重新搜索。')
    idx = int(match.group(1))
    entries = rt.mods["page_entries"](state["entries"], state["page"])
    if idx < 1 or idx > len(entries):
        return Reply.text(f"当前页只有 1-{len(entries)} 号。")
    picked = state["entries"][state["page"] * rt.mods["PAGE_SIZE"] + idx - 1]
    try:
        cfg = await asyncio.to_thread(rt.config_provider)
        taskname = rt.mods["sanitize_name"](picked["title"])
        if _engine(cfg) == "quark":
            parent = (cfg.watch.items[0].save_path if cfg.watch.items else "") or "/"
            result = await asyncio.to_thread(_save_via_quark, rt, cfg, picked["url"], parent, taskname)
            rt.state(ctx).pop("pending", None)
            return Reply.text(f"已保存「{picked['title']}」\n{result.summary()}")
        return await asyncio.to_thread(_save_number_via_qas, rt, ctx, cfg, picked, taskname)
    except Exception as exc:
        log.exception("序号保存失败")
        return Reply.text(f"保存失败：{exc}")


def register_write(router) -> None:
    async def save_share(text, match, ctx, rt):
        parts = _command_arg(text, "保存").split(maxsplit=1)
        if not parts or not rt.mods["extract_uid"](parts[0]).startswith("quark:"):
            return Reply.text("用法：/保存 <夸克分享链接> [任务名]")
        url = parts[0]
        try:
            config = await asyncio.to_thread(rt.config_provider)
            name = rt.mods["sanitize_name"](parts[1] if len(parts) > 1 else url.split("/s/")[-1].split("?")[0])
            if _engine(config) == "quark":
                parent = (config.watch.items[0].save_path if config.watch.items else "") or "/"
                result = await asyncio.to_thread(_save_via_quark, rt, config, url, parent, name)
                return Reply.text(f"已保存「{name}」\n{result.summary()}")
            return await asyncio.to_thread(_save_share_via_qas, rt, config, name, url)
        except Exception as exc:
            log.exception("保存指令发生异常")
            return Reply.text(f"保存失败：{exc}")

    async def follow(text, match, ctx, rt):
        keyword = _command_arg(text, "追更")
        if not keyword:
            return Reply.text("用法：/追更 <关键词>")
        try:
            config = await asyncio.to_thread(rt.config_provider)
            return Reply.text(await follow_once(rt, config, keyword))
        except (OSError, ValueError) as exc:
            log.warning("追更指令执行失败：%s", exc); return Reply.text(f"追更失败：{exc}")
        except Exception as exc:
            log.exception("追更指令发生异常"); return Reply.text(f"追更失败：{exc}")

    router.register("save_share", cmd("保存"), save_share)
    router.register("follow", cmd("追更"), follow)
    router.register("number", regex(r"^\s*(\d{1,2})\s*$"), save_number)


async def follow_once(rt, config, keyword: str) -> str:
    """Execute one follow round; shared by the command and LLM tool."""
    keyword = (keyword or "").strip()
    if not keyword:
        return "用法：/追更 <关键词>"
    watch = next((item for item in config.watch.items if item.keyword == keyword), None)
    if watch is None:
        return f"配置中没有关键词“{keyword}”，请先说“追更 {keyword}”添加监听项。"
    if _engine(config) != "quark" and (not config.qas.base_url or not config.qas.token):
        return "config.json 中未配置 qas.base_url 或 qas.token。"
    source = None if getattr(watch, "source", "auto") in ("", "auto") else watch.source
    suggestions = await asyncio.to_thread(rt.mods["SearchService"](config, rt.mods).search, keyword, source)
    if _engine(config) == "quark":
        lines = await _follow_via_quark(rt, config, keyword, watch, suggestions)
    else:
        lines = await _follow_via_qas(rt, config, keyword, suggestions)
    return "\n".join(lines)


def _with_lock(rt, store_path, callback):
    with rt.mods["state_lock"](store_path, timeout=30):
        return callback()


# ---------- 追更：候选筛选（两条引擎共用） ----------


def _pick_candidates(rt, config, keyword, suggestions):
    store_path = _store_path(rt, config)

    def pick():
        store = rt.mods["StateStore"](store_path)
        seen, candidates = set(), []
        for item in suggestions:
            if not item.uid or item.uid in seen:
                continue
            seen.add(item.uid)
            if config.filter.require_title_match and keyword.lower() not in (item.title or "").lower():
                continue
            if config.filter.max_age_days > 0 and item.published:
                cutoff = (date.today() - timedelta(days=config.filter.max_age_days)).strftime("%Y-%m-%d")
                if item.published[:10] < cutoff:
                    continue
            if not rt.mods["is_new_resource"](store, keyword, item.uid, item.title, item.url):
                continue
            candidates.append(item)
        if config.filter.dedupe_by_title:
            best = {}
            for item in candidates:
                key = "".join((item.title or "").split()) or item.uid
                if key not in best or (item.published or "") > (best[key].published or ""):
                    best[key] = item
            candidates = list(best.values())
        candidates.sort(key=lambda item: item.published or "", reverse=True)
        return candidates

    return _with_lock(rt, store_path, pick), store_path


def _mark(rt, store_path, keyword, item, **kwargs):
    def record():
        store = rt.mods["StateStore"](store_path)
        store.mark(keyword, item.uid, title=item.title, url=item.url, **kwargs)
        store.save()

    _with_lock(rt, store_path, record)


# ---------- 追更：直连夸克 ----------


async def _follow_via_quark(rt, config, keyword, watch, suggestions):
    candidates, store_path = await asyncio.to_thread(_pick_candidates, rt, config, keyword, suggestions)
    quota = max(0, int(watch.max_new_per_run))
    selected = candidates[:quota]
    created, failed = [], []
    total_added = total_pending = 0
    parent = watch.save_path or "/"
    for item in selected:
        folder = rt.mods["sanitize_name"](item.title or f"{keyword}-{item.uid[-8:]}")
        try:
            result = await asyncio.to_thread(_save_via_quark, rt, config, item.url, parent, folder)
        except Exception as exc:
            log.warning("追更转存失败（%s）：%s", folder, exc)
            await asyncio.to_thread(_mark, rt, store_path, keyword, item, status="failed", note=str(exc)[:200])
            failed.append(folder)
            continue
        await asyncio.to_thread(_mark, rt, store_path, keyword, item, status="created", taskname=folder)
        created.append((folder, result))
        total_added += result.added
        total_pending += result.pending
    deferred = candidates[len(selected):]
    for item in deferred:
        await asyncio.to_thread(_mark, rt, store_path, keyword, item, status="pending", note="超出本轮配额，下次继续")

    def finish():
        store = rt.mods["StateStore"](store_path)
        store.touch(keyword)
        store.save()

    await asyncio.to_thread(_with_lock, rt, store_path, finish)

    lines = [f"关键词“{keyword}”：搜索到 {len(suggestions)} 条，新增资源 {len(candidates)} 条。"]
    summary = f"已转存 {len(created)} 个，新增文件 {total_added} 个"
    if total_pending:
        summary += f"（{total_pending} 项还在夸克转存）"
    summary += f"；失败 {len(failed)} 个；超配额待下轮 {len(deferred)} 个。"
    lines.append(summary)
    for folder, result in created[:20]:
        piece = f"新增 {result.added} 个"
        if result.skipped:
            piece += f"，跳过 {result.skipped} 个"
        if result.pending:
            piece += f"，{result.pending} 项转存中"
        lines.append(f"{folder}：{piece}")
    if len(created) > 20:
        lines.append(f"…另有 {len(created) - 20} 个任务")
    if failed:
        lines.append("失败：" + "、".join(failed[:10]))
    return lines


# ---------- 追更：qas ----------


async def _follow_via_qas(rt, config, keyword, suggestions):
    qas = rt.mods["QasClient"](config.qas.base_url, config.qas.token)
    created, skipped, failed = [], [], []
    candidates, store_path = await asyncio.to_thread(_pick_candidates, rt, config, keyword, suggestions)

    def update_locked():
        nonlocal deferred, built
        store = rt.mods["StateStore"](store_path)
        existing_tasks = {task.get("taskname") or "" for task in qas.list_tasks()}
        for item in candidates:
            taskname = rt.mods["sanitize_name"](item.title or f"{keyword}-{item.uid[-8:]}")
            if taskname in existing_tasks:
                store.mark(keyword, item.uid, title=item.title, url=item.url, status="created", taskname=taskname, note="已存在同名任务，未重复创建")
                skipped.append(taskname); store.save(); continue
            if built >= quota:
                store.mark(keyword, item.uid, title=item.title, url=item.url, status="pending", note="超出本轮配额，下次继续")
                deferred += 1; store.save(); continue
            built += 1
            savepath = f"{watch.save_path.rstrip('/')}/{taskname}" if watch.save_path else f"/{taskname}"
            try:
                qas.add_task(taskname=taskname, shareurl=item.url, savepath=savepath,
                             enddate=(date.today() + timedelta(days=config.watch.task_enddate_days)).strftime("%Y-%m-%d") if config.watch.task_enddate_days > 0 else None)
            except rt.mods["QasError"] as exc:
                log.warning("追更任务创建失败（%s）：%s", taskname, exc)
                store.mark(keyword, item.uid, title=item.title, url=item.url, status="failed", note=str(exc)[:200])
                failed.append(taskname); store.save(); continue
            existing_tasks.add(taskname)
            store.mark(keyword, item.uid, title=item.title, url=item.url, status="created", taskname=taskname)
            created.append(taskname); store.save()
        store.touch(keyword); store.save()

    watch = next((item for item in config.watch.items if item.keyword == keyword), None)
    quota = max(0, int(watch.max_new_per_run)) if watch else 0
    deferred = 0
    built = 0
    await asyncio.to_thread(lambda: _with_lock(rt, store_path, update_locked))
    lines = [f"关键词“{keyword}”：搜索到 {len(suggestions)} 条，新增资源 {len(candidates)} 条。",
             f"已建任务 {len(created)} 个；跳过同名任务 {len(skipped)} 个；失败 {len(failed)} 个；超配额待下轮 {deferred} 个。"]
    lines.extend(f"✓ {name}" for name in created[:20])
    if len(created) > 20: lines.append(f"…另有 {len(created) - 20} 个任务")
    if failed: lines.append("失败：" + "、".join(failed[:10]))
    return lines

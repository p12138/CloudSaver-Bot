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


def _ensure_qas_task(rt, cfg, store_path, taskname, url, savepath, enddate):
    with rt.mods["state_lock"](store_path, timeout=30):
        qas = rt.mods["QasClient"](cfg.qas.base_url, cfg.qas.token)
        existing = {task.get("taskname") or "" for task in qas.list_tasks()}
        if taskname in existing:
            return True
        qas.add_task(taskname=taskname, shareurl=url, savepath=savepath, enddate=enddate)
        return False


def _save_receipt_manifest(rt, taskname, savepath, files):
    rt.mods["ManifestStore"](rt.mods["manifest_root"]).save(taskname, savepath, files)


def _command_arg(text, name):
    value = (text or "").strip()
    if value.startswith("/"):
        value = value[1:]
    return value[len(name):].strip() if value.startswith(name) else ""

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
        qas = rt.mods["QasClient"](cfg.qas.base_url, cfg.qas.token)
        taskname = rt.mods["sanitize_name"](picked["title"])
        savepath = cfg.watch.items[0].save_path if cfg.watch.items else "/"
        if not savepath:
            savepath = "/"
        store_path = _store_path(rt, cfg)
        enddate = (date.today() + timedelta(days=cfg.watch.task_enddate_days)).strftime("%Y-%m-%d") if cfg.watch.task_enddate_days > 0 else None
        exists = await asyncio.to_thread(_ensure_qas_task, rt, cfg, store_path, taskname, picked["url"], savepath, enddate)
        rt.state(ctx).pop("pending", None)
        if exists:
            return Reply.text(f"qas 中已存在任务「{taskname}」，未重复创建。")
        try:
            receipt = await asyncio.to_thread(qas.run_now, taskname)
            lines = receipt.lines
            if receipt.files:
                try:
                    await asyncio.to_thread(_save_receipt_manifest, rt, taskname, savepath, receipt.files)
                except Exception as exc:
                    log.warning("保存文件清单失败：%s", exc)
        except rt.mods["QasError"] as exc:
            log.exception("qas 立即触发失败，任务已创建")
            return Reply.text(f"任务「{taskname}」已创建；立即触发失败（{exc}），后续由 qas 定时执行。")
        message = f"已保存「{picked['title']}」\n" + "\n".join(lines) if lines else f"已保存「{picked['title']}」到 {savepath}，qas 已开始转存。"
        return Reply.text(message)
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
            qas = rt.mods["QasClient"](config.qas.base_url, config.qas.token)
            name = rt.mods["sanitize_name"](parts[1] if len(parts) > 1 else url.split("/s/")[-1].split("?")[0])
            store_path = _store_path(rt, config)
            savepath = f"{config.watch.items[0].save_path.rstrip('/')}/{name}" if config.watch.items and config.watch.items[0].save_path else f"/{name}"
            enddate = (date.today() + timedelta(days=config.watch.task_enddate_days)).strftime("%Y-%m-%d") if config.watch.task_enddate_days > 0 else None
            exists = await asyncio.to_thread(_ensure_qas_task, rt, config, store_path, name, url, savepath, enddate)
            if exists:
                return Reply.text(f"qas 中已存在任务“{name}”，未重复创建。")
            try:
                receipt = await asyncio.to_thread(qas.run_now, name)
                lines = receipt.lines
                if receipt.files:
                    try:
                        await asyncio.to_thread(_save_receipt_manifest, rt, name, savepath, receipt.files)
                    except Exception as exc:
                        log.warning("保存文件清单失败：%s", exc)
            except rt.mods["QasError"] as exc:
                return Reply.text(f"任务“{name}”已创建；立即触发失败（{exc}），后续由 qas 定时执行。")
            message = f"已创建任务“{name}”并请求 qas 立即执行，保存目录：{savepath}"
            if lines:
                message += "\n" + "\n".join(lines)
            return Reply.text(message)
        except Exception as exc:
            log.exception("保存指令发生异常")
            return Reply.text(f"保存失败：{exc}")

    async def follow(text, match, ctx, rt):
        keyword = _command_arg(text, "追更")
        if not keyword:
            return Reply.text("用法：/追更 <关键词>")
        try:
            config = await asyncio.to_thread(rt.config_provider)
            watch = next((item for item in config.watch.items if item.keyword == keyword), None)
            if watch is None:
                return Reply.text(f"配置中没有关键词“{keyword}”，请先在 config.json 的 watch.items 添加该监听项。")
            if not config.qas.base_url or not config.qas.token:
                return Reply.text("config.json 中未配置 qas.base_url 或 qas.token。")
            qas = rt.mods["QasClient"](config.qas.base_url, config.qas.token)
            source = None if getattr(watch, "source", "auto") in ("", "auto") else watch.source
            suggestions = await asyncio.to_thread(rt.mods["SearchService"](config, rt.mods).search, keyword, source)
            created, skipped, failed, deferred = [], [], [], 0
            quota = max(0, int(watch.max_new_per_run))
            built = 0
            store_path = _store_path(rt, config)

            def update_locked():
                nonlocal deferred, built
                store = rt.mods["StateStore"](store_path)
                existing_tasks = {task.get("taskname") or "" for task in qas.list_tasks()}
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
                return candidates

            candidates = await asyncio.to_thread(lambda: _with_lock(rt, store_path, update_locked))
            lines = [f"关键词“{keyword}”：搜索到 {len(suggestions)} 条，新增资源 {len(candidates)} 条。",
                     f"已建任务 {len(created)} 个；跳过同名任务 {len(skipped)} 个；失败 {len(failed)} 个；超配额待下轮 {deferred} 个。"]
            lines.extend(f"✓ {name}" for name in created[:20])
            if len(created) > 20: lines.append(f"…另有 {len(created) - 20} 个任务")
            if failed: lines.append("失败：" + "、".join(failed[:10]))
            return Reply.text("\n".join(lines))
        except (OSError, ValueError) as exc:
            log.warning("追更指令执行失败：%s", exc); return Reply.text(f"追更失败：{exc}")
        except Exception as exc:
            log.exception("追更指令发生异常"); return Reply.text(f"追更失败：{exc}")


    router.register("save_share", cmd("保存"), save_share)
    router.register("follow", cmd("追更"), follow)
    router.register("number", regex(r"^\s*(\d{1,2})\s*$"), save_number)


def _with_lock(rt, store_path, callback):
    with rt.mods["state_lock"](store_path, timeout=30):
        return callback()

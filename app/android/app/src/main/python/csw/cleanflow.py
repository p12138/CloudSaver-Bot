"""Shared cleanup scan and deletion state machine."""

from __future__ import annotations

import asyncio
import json
import logging
import posixpath
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from csw.router import Reply

log = logging.getLogger(__name__)
DELETE_BATCH = 40


class CleanFlow:
    def __init__(self, router):
        self.rt = router
        self.states: dict[str, dict] = {}
        self.tasks: dict[str, asyncio.Task] = {}
        router.clean_flow = self

    @staticmethod
    def _key(ctx):
        return str(ctx.origin or ctx.user_id)

    async def push(self, ctx, text):
        callback = self.rt.mods.get("push_text")
        if callback is None:
            log.warning("cleanflow 推送回调未配置，跳过主动推送")
            return
        result = callback(ctx, text)
        if hasattr(result, "__await__"):
            await result

    async def start(self, ctx, path_arg: str, exts=None, depth=None) -> Reply:
        cfg = await asyncio.to_thread(self.rt.config_provider)
        roots = cfg.manage.roots
        root = self.rt.mods["norm_path"](path_arg) if path_arg else roots[0]
        if not any(self.rt.mods["is_within"](allowed, root) for allowed in roots):
            return Reply.text("只能操作这些目录：" + "、".join(roots))
        key = self._key(ctx)
        task = self.tasks.get(key)
        if task and not task.done():
            return Reply.text("上一个清理任务还在跑，等它结束再发起。")
        if not cfg.manage.enabled:
            return Reply.text("网盘管理功能已关闭。")
        self.states[key] = {
            "status": "scanning", "root": root, "exts": exts, "depth": depth,
            "started_at": time.time(),
        }
        self.tasks[key] = asyncio.create_task(self._scan(ctx, key, root, exts, depth))
        return Reply.text(f"开始扫描 {root}，大目录要 1-3 分钟。扫完我直接推给你，回「取消清理」可中止。")

    async def _scan(self, ctx, key, root, exts, depth):
        try:
            cfg = await asyncio.to_thread(self.rt.config_provider)
            client = self.rt.mods["DriveWalker"](self.rt.mods["quark_cookie"](cfg, self.rt.mods))
            files, dirs = await asyncio.to_thread(client.walk, root, workers=cfg.manage.scan_workers)
            if exts is None:
                junk = self.rt.mods["filter_junk"](files)
            else:
                junk = [f for f in files if not f.is_dir and posixpath.splitext(f.name.lower())[1] in exts]
            junk = self.rt.mods["filter_by_depth"](junk, root, depth)
            limit = cfg.manage.max_files_per_run
            truncated = len(junk) > limit
            junk = junk[:limit]
            stat = self.rt.mods["summarize"](junk)
            self.states[key] = {
                "status": "ready", "root": root, "exts": exts, "depth": depth,
                "files": junk, "stat": stat, "dirs": dirs, "scanned_at": time.time(),
            }
            ext_label = "、".join(exts or ())
            scope = (f"（只清 {root} 本级，不进子目录）" if depth == 1
                     else f"（只清前 {depth} 层）" if depth is not None and depth > 1 else "")
            if not stat["count"]:
                message = (f"扫描完成：没发现 {ext_label} 文件{scope}。" if exts
                           else f"扫描完成：没发现垃圾文件{scope}。")
            else:
                kind_label = f"{ext_label} 文件" if exts else "垃圾文件"
                lines = [f"扫描完成：{stat['count']} 个 {kind_label}，共 {self.rt.mods['fmt_size'](stat['bytes'])}{scope}"]
                leaders = []
                for name, count in self.rt.mods["top_dirs"](junk, 3, root):
                    if count < 10:
                        continue
                    short = name if len(name) <= 12 else name[:11] + "…"
                    leaders.append(f"{short}({count})")
                if leaders:
                    lines.append(("文件最多的：" if exts else "垃圾最多的：") + "、".join(leaders))
                lines.append("回「确认清理」删除（进夸克回收站，可恢复），10 分钟内有效。")
                if truncated:
                    lines.append(f"（超过单次上限 {limit}，这次只处理前 {limit} 个）")
                message = "\n".join(lines)
            await self.push(ctx, message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.states.pop(key, None)
            await self.push(ctx, f"扫描失败：{exc}")
        finally:
            self.tasks.pop(key, None)

    async def confirm(self, ctx) -> Reply:
        key = self._key(ctx)
        state = self.states.get(key)
        cfg = await asyncio.to_thread(self.rt.config_provider)
        if not state or state.get("status") != "ready" or time.time() - state["scanned_at"] > cfg.manage.state_ttl_seconds:
            self.states.pop(key, None)
            return Reply.text("没有待清理的扫描结果，先发「清理网盘垃圾」。")
        started = time.time()
        total = len(state["files"])
        state["status"] = "deleting"
        state["progress"] = {
            "done": 0, "total": total, "ok": 0, "fail": 0,
            "started_at": started, "last_push": started, "last_milestone": 0,
        }
        self.tasks[key] = asyncio.create_task(self._delete(ctx, key))
        eta = self.rt.mods["eta_text"](self.rt.mods["estimate_delete_seconds"](total))
        return Reply.text(f"开始删除 {total} 个文件，{eta}，删完推给你。中途发「清理进度」可查看。")

    async def _maybe_push_progress(self, ctx, progress):
        now = time.time()
        done, total = progress["done"], progress["total"]
        milestones = (25, 50, 75)
        crossed = next((mark for mark in milestones
                        if mark > progress.get("last_milestone", 0) and done * 100 >= total * mark), None)
        due = now - progress["last_push"] >= 60
        if not total or done >= total or (not due and crossed is None):
            return
        eta = self.rt.mods["eta_text"](self.rt.mods["estimate_delete_seconds"](total - done))
        await self.push(ctx, f"已删 {done}/{total}（失败 {progress['fail']}），{eta}")
        progress["last_push"] = now
        if crossed is not None:
            progress["last_milestone"] = crossed

    def _manage_log(self, **row):
        root = self.rt.mods.get("repo_root")
        if not root:
            log.warning("manage_log 路径未配置，跳过清理日志")
            return
        path = Path(root) / "data" / "manage_log.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    async def _delete(self, ctx, key):
        state = self.states.get(key)
        if not state:
            return
        root, files = state["root"], state["files"]
        progress = state.setdefault("progress", {
            "done": 0, "total": len(files), "ok": 0, "fail": 0,
            "started_at": time.time(), "last_push": time.time(), "last_milestone": 0,
        })
        bytes_freed = 0
        errors = []

        def delete_one(entry):
            if entry.is_dir or not self.rt.mods["is_within"](root, entry.path):
                return "error", entry, "安全校验失败"
            try:
                client.delete(entry.path)
                return "ok", entry, ""
            except self.rt.mods["DriveError"] as exc:
                return ("missing" if exc.not_found else "error"), entry, str(exc)
            except Exception as exc:
                return "error", entry, str(exc)

        try:
            cfg = await asyncio.to_thread(self.rt.config_provider)
            client = self.rt.mods["DriveWalker"](self.rt.mods["quark_cookie"](cfg, self.rt.mods))
            for offset in range(0, len(files), DELETE_BATCH):
                batch = files[offset:offset + DELETE_BATCH]

                def delete_batch():
                    results = []
                    with ThreadPoolExecutor(max_workers=cfg.manage.delete_workers) as pool:
                        futures = [pool.submit(delete_one, entry) for entry in batch]
                        for future in as_completed(futures):
                            results.append(future.result())
                    return results

                results = await asyncio.to_thread(delete_batch)
                for status, entry, error in results:
                    succeeded = status in ("ok", "missing")
                    await asyncio.to_thread(
                        self._manage_log, ts=int(time.time()), action="delete", root=root,
                        path=entry.path, ok=succeeded, error=error,
                    )
                    progress["done"] += 1
                    if succeeded:
                        progress["ok"] += 1
                        bytes_freed += entry.size
                    else:
                        progress["fail"] += 1
                        if len(errors) < 3:
                            errors.append(error)
                    await self._maybe_push_progress(ctx, progress)
            message = (f"清理完成：成功 {progress['ok']} 个，失败 {progress['fail']} 个，"
                       f"释放 {self.rt.mods['fmt_size'](bytes_freed)}")
            if errors:
                message += "\n失败原因：" + "；".join(errors)
            message += "\n（已进夸克回收站，30 天内可恢复）"
            await self.push(ctx, message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("清理删除阶段中断")
            await self.push(ctx, f"清理中断：已删 {progress['done']}/{progress['total']}，失败 {progress['fail']}，原因：{exc}")
        finally:
            self.states.pop(key, None)
            self.tasks.pop(key, None)

    async def cancel(self, ctx) -> Reply:
        key = self._key(ctx)
        task = self.tasks.pop(key, None)
        if task:
            task.cancel()
            self.states.pop(key, None)
            return Reply.text("已取消清理任务。")
        if self.states.pop(key, None):
            return Reply.text("已清空扫描结果。")
        return Reply.text("当前没有清理任务或扫描结果。")

    async def progress(self, ctx) -> Reply:
        state = self.states.get(self._key(ctx))
        if not state:
            message = "当前没有清理任务。"
        elif state.get("status") == "scanning":
            message = f"还在扫描 {state['root']}，大目录要一会儿，扫完我直接推给你。"
        elif state.get("status") == "deleting":
            progress = state.get("progress")
            if not progress:
                message = "正在删除，稍等。"
            else:
                elapsed = int((time.time() - progress["started_at"]) // 60)
                eta = self.rt.mods["eta_text"](
                    self.rt.mods["estimate_delete_seconds"](progress["total"] - progress["done"])
                )
                message = (f"已删 {progress['done']}/{progress['total']}（失败 {progress['fail']}），"
                           f"已跑 {elapsed} 分钟，还要 {eta}。")
        elif state.get("status") == "ready":
            message = (f"扫描结果还等你确认：{state['stat']['count']} 个文件，"
                       "回「确认清理」执行（10 分钟内有效）。")
        else:
            message = f"清理状态：{state.get('status')}"
        return Reply.text(message)

    async def busy(self, ctx, text) -> Reply | None:
        if text.startswith("/"):
            return None
        state = self.states.get(self._key(ctx))
        if not state or state.get("status") not in ("scanning", "deleting"):
            return None
        if state["status"] == "scanning":
            phase = "扫描中"
        else:
            progress = state.get("progress") or {}
            phase = f"已删 {progress.get('done', 0)}/{progress.get('total', len(state.get('files', [])))}"
        return Reply.text(f"清理任务还在跑（{phase}），跑完我推给你，别急。")

    async def dangerous(self) -> Reply:
        return Reply.text("只能删 .nfo/.txt/.url/.htm/Thumbs.db 这类垃圾文件，不提供整目录删除。")

    def terminate(self):
        for task in self.tasks.values():
            task.cancel()
        self.tasks.clear()
        self.states.clear()

"""Shared netdisk write operations and their confirmation state machine."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from pathlib import Path

from csw.router import Reply

log = logging.getLogger(__name__)


class DriveFlow:
    def __init__(self, router):
        self.rt = router
        self.tasks: dict[str, asyncio.Task] = {}
        self.organize_tasks: dict[str, asyncio.Task] = {}
        router.drive_flow = self

    @staticmethod
    def _key(ctx):
        return str(ctx.origin or ctx.user_id)

    async def push(self, ctx, text):
        callback = self.rt.mods.get("push_text")
        if callback is None:
            log.warning("driveflow 推送回调未配置，跳过主动推送")
            return
        result = callback(ctx, text)
        if hasattr(result, "__await__"):
            await result

    async def _drive(self, cfg):
        return await self.rt.mods["drive_client"](cfg)

    def _error_text(self, exc):
        return self.rt.mods["drive_error_text"](exc)

    def _allowed(self, path, roots):
        return self.rt.mods["allowed_drive_path"](path, roots)

    def _find_matches(self, drive, roots, query, dirs_only=False, exact=False, stop_at_first=False):
        matches, frontier, visited = [], [], 0
        for root in roots:
            root_fid = drive.resolve_path(root)
            frontier.append((root, root_fid, 0))
        while frontier and visited < 200:
            next_frontier, layer_found = [], False
            for path, fid, depth in frontier:
                if visited >= 200:
                    break
                visited += 1
                for item in drive.list_dir(fid):
                    item_path = self.rt.mods["norm_path"](path + "/" + item.name)
                    enriched = self.rt.mods["DriveItem"](item.fid, item.name, item.is_dir, item.size, item_path)
                    left, right = item.name.strip(), query.strip()
                    name_matches = left == right if exact else (left == right or right.casefold() in left.casefold())
                    if (not dirs_only or item.is_dir) and name_matches:
                        matches.append(enriched)
                        layer_found = True
                    if item.is_dir and depth < 2 and visited + len(next_frontier) < 200:
                        next_frontier.append((item_path, item.fid, depth + 1))
            if stop_at_first and layer_found:
                break
            frontier = next_frontier
        return matches

    async def _resolve_target(self, drive, roots, directory, spec):
        if self.rt.mods["is_index"](spec):
            if not directory:
                raise ValueError("先发「目录」看一下有哪些文件。")
            selected = self.rt.mods["pick_indices"](directory["items"], spec)
            if len(selected) != 1 or not selected[0].is_dir:
                raise ValueError("目标序号必须对应一个目录。")
            return selected[0]
        if spec.startswith("/"):
            item = await asyncio.to_thread(drive.stat, spec)
            return self.rt.mods["DriveItem"](item.fid, item.name, item.is_dir, item.size,
                                                self.rt.mods["norm_path"](spec))
        root_path = self.rt.mods["match_root"](roots, spec)
        if root_path:
            item = await asyncio.to_thread(drive.stat, root_path)
            return self.rt.mods["DriveItem"](item.fid, item.name, item.is_dir, item.size,
                                                self.rt.mods["norm_path"](root_path))
        current = [it for it in (directory or {}).get("items", [])
                   if it.is_dir and it.name.strip() == spec.strip()]
        found = current or await asyncio.to_thread(self._find_matches, drive, roots, spec, True, True, True)
        if len(found) > 1:
            raise ValueError("找到多个目标目录，请用完整路径：" + "、".join(it.path for it in found[:10]))
        if not found:
            raise ValueError(f"没找到目标目录 {spec}，可用「目录 父路径」先看一眼")
        return found[0]

    async def _manage_log(self, **row):
        await asyncio.to_thread(self.rt.mods["manage_log"], **row)

    async def prepare(self, ctx, kind: str, text: str) -> Reply:
        cfg = await asyncio.to_thread(self.rt.config_provider)
        value = text[1:] if text.startswith("/") else text
        parsed = self.rt.mods["parse_move"](value.strip())
        if not parsed:
            return Reply.text(f"用法：{kind == 'move' and '移动' or '复制'} 1,3 到 目标目录")
        source_specs, target_spec = parsed
        state = self.rt.state(ctx)
        directory = state.get("dirs")
        if any(self.rt.mods["is_index"](spec) for spec in source_specs) and not directory:
            return Reply.text("先发「目录」看一下有哪些文件。")
        try:
            drive = await self._drive(cfg)
            sources = []
            for spec in source_specs:
                if spec == "*" or spec.casefold() == "全部" or (spec.startswith("*.") and len(spec) > 2):
                    if not directory:
                        raise ValueError("先发「目录」看一下有哪些文件。")
                    view_files = [it for it in directory["items"] if not it.is_dir]
                    if spec == "*" or spec.casefold() == "全部":
                        selected = view_files
                    else:
                        extension = spec[1:].casefold()
                        selected = [it for it in view_files if Path(it.name).suffix.casefold() == extension]
                    if not selected:
                        raise ValueError(f"当前目录没有匹配 {spec} 的文件。")
                    sources.extend(selected)
                elif self.rt.mods["is_index"](spec):
                    picked = self.rt.mods["pick_indices"](directory["items"], spec)
                    if not picked:
                        raise ValueError(f"序号无效：{spec}")
                    sources.extend(picked)
                elif spec.startswith("/"):
                    item = await asyncio.to_thread(drive.stat, spec)
                    sources.append(self.rt.mods["DriveItem"](item.fid, item.name, item.is_dir, item.size,
                                                               self.rt.mods["norm_path"](spec)))
                else:
                    in_view = [it for it in (directory or {}).get("items", [])
                               if it.name.strip() == spec.strip() or spec.strip().casefold() in it.name.strip().casefold()]
                    found = in_view or await asyncio.to_thread(
                        self._find_matches, drive, cfg.manage.roots, spec, False
                    )
                    if len(found) > 1:
                        raise ValueError("找到多个匹配项，请改用序号或完整路径：" + "、".join(it.path for it in found[:10]))
                    if not found:
                        raise ValueError(f"没找到源项目 {spec}")
                    sources.extend(found)
            target = await self._resolve_target(drive, cfg.manage.roots, directory, target_spec)
            if not target.is_dir:
                raise ValueError("目标必须是目录。")
            clipped = len(sources) > cfg.manage.max_ops_per_run
            sources = sources[:cfg.manage.max_ops_per_run]
            for source in sources:
                if not self._allowed(source.path, cfg.manage.roots):
                    raise ValueError(f"源路径不在允许范围内：{source.path}")
                if source.path in cfg.manage.roots:
                    raise ValueError("不能操作白名单根目录本身。")
                if not self._allowed(target.path, cfg.manage.roots):
                    raise ValueError(f"目标路径不在允许范围内：{target.path}")
                if target.path == source.path or self.rt.mods["is_within"](source.path, target.path) and target.path != source.path:
                    raise ValueError("不能把项目移动或复制到自身或其子目录。")
            sizes = [int(it.size or 0) for it in sources]
            state["ops"] = {"kind": kind, "fids": [it.fid for it in sources],
                             "names": [it.path for it in sources], "target_fid": target.fid,
                             "target_path": target.path, "sizes": sizes, "at": time.time()}
            total_size = sum(size for source, size in zip(sources, sizes) if not source.is_dir and size > 0)
            size_text = f"、共 {self.rt.mods['fmt_size'](total_size)} " if total_size else ""
            lines = [f"将{'移动' if kind == 'move' else '复制'} {len(sources)} 项{size_text}到 {target.path}："]
            lines.extend(f" {i}. {source.path}" + (f"（{self.rt.mods['fmt_size'](size)}）" if size > 0 else "")
                         for i, (source, size) in enumerate(zip(sources, sizes), 1))
            if kind == "copy" and total_size:
                lines.append(f"复制会额外占用 {self.rt.mods['fmt_size'](total_size)} 空间。")
            lines.append("回「确认操作」执行，/取消操作 放弃（5 分钟内有效）。")
            if clipped:
                lines.insert(-1, f"（超过单次上限 {cfg.manage.max_ops_per_run}，已截断）")
            return Reply.text("\n".join(lines))
        except Exception as exc:
            return Reply.text(self._error_text(exc))

    async def rename(self, ctx, text: str) -> Reply:
        cfg = await asyncio.to_thread(self.rt.config_provider)
        state = self.rt.state(ctx)
        parsed = self.rt.mods["parse_rename"]((text[1:] if text.startswith("/") else text).strip())
        if not parsed:
            return Reply.text("用法：重命名 序号 新名字")
        spec, new_name = parsed
        directory = state.get("dirs")
        try:
            drive = await self._drive(cfg)
            if self.rt.mods["is_index"](spec):
                if not directory:
                    raise ValueError("先发「目录」看一下有哪些文件。")
                picked = self.rt.mods["pick_indices"](directory["items"], spec)
                if len(picked) != 1:
                    raise ValueError("重命名一次只能指定一个序号。")
                item = picked[0]
            elif spec.startswith("/"):
                item = await asyncio.to_thread(drive.stat, spec)
                item = self.rt.mods["DriveItem"](item.fid, item.name, item.is_dir, item.size, self.rt.mods["norm_path"](spec))
            else:
                matches = [it for it in (directory or {}).get("items", [])
                           if it.name.strip() == spec.strip() or spec.strip().casefold() in it.name.strip().casefold()]
                matches = matches or await asyncio.to_thread(self._find_matches, drive, cfg.manage.roots, spec, False)
                if len(matches) > 1:
                    raise ValueError("找到多个匹配项，请使用序号或完整路径：" + "、".join(it.path for it in matches[:10]))
                if not matches:
                    raise ValueError(f"没找到源项目 {spec}")
                item = matches[0]
            if not new_name or "/" in new_name or len(new_name) > 100:
                raise ValueError("新名字必须非空、不含 / 且不超过 100 字。")
            parent_path = item.path.rsplit("/", 1)[0] or "/"
            parent_fid = await asyncio.to_thread(drive.resolve_path, parent_path)
            siblings = await asyncio.to_thread(drive.list_dir, parent_fid)
            if any(sibling.name.strip() == new_name.strip() and sibling.fid != item.fid for sibling in siblings):
                raise ValueError("同目录已存在这个名字。")
            if not self._allowed(item.path, cfg.manage.roots):
                raise ValueError("源路径不在允许范围内。")
            if item.path in cfg.manage.roots:
                raise ValueError("不能操作白名单根目录本身。")
            state["ops"] = {"kind": "rename", "fids": [item.fid], "names": [item.path],
                            "new_name": new_name, "sizes": [item.size], "at": time.time()}
            return Reply.text(f"将把 {item.path} 重命名为 {new_name}。回「确认操作」执行，/取消操作 放弃（5 分钟内有效）。")
        except Exception as exc:
            return Reply.text(self._error_text(exc))

    async def confirm(self, ctx) -> Reply:
        key, state = self._key(ctx), self.rt.state(ctx)
        running = self.tasks.get(key)
        if running and not running.done():
            return Reply.text("上一个操作还在跑。")
        op = state.get("ops")
        cfg = await asyncio.to_thread(self.rt.config_provider)
        if not op or time.time() - op["at"] > cfg.manage.ops_preview_ttl:
            state.pop("ops", None)
            return Reply.text("没有待确认的操作。")
        self.tasks[key] = asyncio.create_task(self._run_op(ctx, key))
        return Reply.text(f"开始执行 {len(op['fids'])} 项，完成后推给你。")

    async def cancel(self, ctx) -> Reply:
        key, state = self._key(ctx), self.rt.state(ctx)
        task = self.tasks.get(key)
        if task and not task.done():
            task.cancel()
        self.tasks.pop(key, None)
        state.pop("ops", None)
        return Reply.text("已取消。")

    async def _run_op(self, ctx, key):
        state = self.rt.state(ctx)
        op = state.get("ops")
        if not op:
            return
        try:
            cfg = await asyncio.to_thread(self.rt.config_provider)
            drive = await self._drive(cfg)
            kind = op["kind"]
            if kind in ("move", "copy"):
                task_id = await asyncio.to_thread(getattr(drive, kind), op["fids"], op["target_fid"])
                done = await asyncio.to_thread(drive.wait_task, task_id)
                action = "移动" if kind == "move" else "复制"
                result = (f"{action}完成：{len(op['fids'])} 项已{'移到' if kind == 'move' else '复制到'} {op['target_path']}。"
                          if done else f"{action}已提交，可能还在后台处理。")
                for path in op["names"]:
                    await self._manage_log(ts=int(time.time()), action=kind, root=op["target_path"], path=path,
                                           ok=done, error="" if done else "task timeout")
            else:
                failures = []
                for fid, old_path in zip(op["fids"], op["names"]):
                    try:
                        await asyncio.to_thread(drive.rename, fid, op["new_name"])
                        await self._manage_log(ts=int(time.time()), action="rename", root=old_path.rsplit("/", 1)[0], path=old_path, ok=True, error="")
                    except Exception as exc:
                        failures.append(str(exc))
                        await self._manage_log(ts=int(time.time()), action="rename", root=old_path.rsplit("/", 1)[0], path=old_path, ok=False, error=str(exc))
                success = len(op["fids"]) - len(failures)
                result = f"重命名完成：成功 {success} 项，失败 {len(failures)} 项"
                if failures:
                    result += "\n失败原因：" + "；".join(failures[:3])
            await self.push(ctx, result)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self.push(ctx, self._error_text(exc))
        finally:
            state.pop("ops", None)
            self.tasks.pop(key, None)
            state.pop("dirs", None)

    async def organize_preview(self, ctx) -> Reply:
        state = self.rt.state(ctx)
        directory = state.get("dirs")
        cfg = await asyncio.to_thread(self.rt.config_provider)
        if not directory:
            try:
                parent_path = cfg.manage.roots[0]
                drive = await self._drive(cfg)
                fid, items = await asyncio.to_thread(self.rt.mods["list_drive_dir"], drive, parent_path)
                directory = {"path": parent_path, "fid": fid, "items": items, "page": 0, "at": time.time()}
                state["dirs"] = directory
            except Exception as exc:
                return Reply.text(self._error_text(exc))
        parent_path = directory["path"]
        if not self._allowed(parent_path, cfg.manage.roots):
            return Reply.text("当前目录不在允许范围内，不能归位。")
        groups, skipped = self.rt.mods["group_files"](directory["items"])
        existing_dirs = {item.name.strip() for item in directory["items"] if item.is_dir}
        kept = []
        for group in groups:
            if group["dir_name"].strip() in existing_dirs:
                skipped["conflict"].append(group["dir_name"])
            else:
                kept.append(group)
        limit = cfg.manage.max_ops_per_run
        truncated = len(kept) > limit
        groups = kept[:limit]
        if not groups:
            return Reply.text(f"没有可归位的文件。跳过：纯数字散集 {len(skipped['episodes'])} 个、无视频的孤立文件 {len(skipped['orphan'])} 个、已存在同名目录 {len(skipped['conflict'])} 个。")
        state["organize"] = {"groups": groups, "parent_fid": directory["fid"], "parent_path": parent_path,
                             "at": time.time(), "truncated": truncated}
        total_files = sum(len(group["files"]) for group in groups)
        total_bytes = sum(group["bytes"] for group in groups)
        lines = [f"当前目录：{parent_path}", f"归位预览：将新建 {len(groups)} 个目录、归入 {total_files} 个文件（共 {self.rt.mods['fmt_size'](total_bytes)}）："]
        for index, group in enumerate(groups[:8], 1):
            names = "、".join(item.name for item in group["files"][:3])
            if len(group["files"]) > 3:
                names += "、…"
            lines.append(f" {index}. {group['dir_name']}/  ← {names}")
        if len(groups) > 8:
            lines.append(f" … 还有 {len(groups) - 8} 组")
        lines.append(f"跳过：纯数字散集 {len(skipped['episodes'])} 个、无视频的孤立文件 {len(skipped['orphan'])} 个、已存在同名目录 {len(skipped['conflict'])} 个")
        if truncated:
            lines.append(f"（超过单次上限 {limit} 组，本次只处理前 {limit} 组）")
        lines.append("回「确认归位」执行，/取消归位 放弃（5 分钟内有效）。")
        return Reply.text("\n".join(lines))

    async def organize_confirm(self, ctx) -> Reply:
        key, state = self._key(ctx), self.rt.state(ctx)
        running = self.organize_tasks.get(key)
        if running and not running.done():
            return Reply.text("上一个归位还在跑。")
        preview = state.get("organize")
        cfg = await asyncio.to_thread(self.rt.config_provider)
        if not preview or time.time() - preview["at"] > cfg.manage.ops_preview_ttl:
            state.pop("organize", None)
            return Reply.text("没有待确认的归位。")
        self.organize_tasks[key] = asyncio.create_task(self._run_organize(ctx, key))
        return Reply.text(f"开始归位 {len(preview['groups'])} 组，完成后推给你。")

    async def organize_cancel(self, ctx) -> Reply:
        key, state = self._key(ctx), self.rt.state(ctx)
        task = self.organize_tasks.get(key)
        if task and not task.done():
            task.cancel()
        self.organize_tasks.pop(key, None)
        state.pop("organize", None)
        return Reply.text("已取消。")

    async def _run_organize(self, ctx, key):
        state = self.rt.state(ctx)
        preview = state.get("organize")
        if not preview:
            return
        succeeded, file_count, failures = 0, 0, []
        try:
            cfg = await asyncio.to_thread(self.rt.config_provider)
            if not self._allowed(preview["parent_path"], cfg.manage.roots):
                raise ValueError("当前目录不在允许范围内，已拒绝归位。")
            drive = await self._drive(cfg)
            for group in preview["groups"]:
                error = ""
                try:
                    new_fid = await asyncio.to_thread(drive.mkdir, preview["parent_fid"], group["dir_name"])
                    fids = [item.fid for item in group["files"]]
                    task_id = await asyncio.to_thread(drive.move, fids, new_fid)
                    ok = await asyncio.to_thread(drive.wait_task, task_id, 60)
                    if not ok:
                        raise TimeoutError("夸克任务超时")
                    succeeded += 1
                    file_count += len(fids)
                except Exception as exc:
                    error = self._error_text(exc)
                    failures.append(f"{group['dir_name']}（{error}）")
                await self._manage_log(ts=int(time.time()), action="organize", root=preview["parent_path"],
                                       path=group["dir_name"], ok=not error, error=error)
            message = f"归位完成：{succeeded} 组 / {file_count} 个文件。"
            if failures:
                message += f"\n失败 {len(failures)} 组：" + "、".join(failures)
            if preview.get("truncated"):
                message += '\n（本轮受单次上限限制，还有未处理的组，再发「归位」可继续。）'
            await self.push(ctx, message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self.push(ctx, self._error_text(exc))
        finally:
            state.pop("organize", None)
            self.organize_tasks.pop(key, None)
            state.pop("dirs", None)

    async def mkdir(self, ctx, text: str) -> Reply:
        cfg = await asyncio.to_thread(self.rt.config_provider)
        state = self.rt.state(ctx)
        value = text[1:] if text.startswith("/") else text
        name_or_path = re.sub(r"^新建\s*", "", value).strip()
        if not name_or_path:
            return Reply.text("用法：新建 目录名，或新建 /绝对/路径/目录名")
        if name_or_path.startswith("/"):
            full_path = self.rt.mods["norm_path"](name_or_path)
            parent_path, name = full_path.rsplit("/", 1)
            parent_path = parent_path or "/"
        else:
            directory = state.get("dirs")
            if not directory:
                return Reply.text("先发「目录」选择要新建目录的父目录。")
            parent_path, name = directory["path"], name_or_path
            full_path = self.rt.mods["norm_path"](parent_path + "/" + name)
        if not name or "/" in name or len(name) > 100:
            return Reply.text("目录名必须非空、不含 / 且不超过 100 字。")
        if not self._allowed(parent_path, cfg.manage.roots):
            return Reply.text("只能在这些目录内新建：" + "、".join(cfg.manage.roots))
        try:
            drive = await self._drive(cfg)
            parent_fid = await asyncio.to_thread(drive.resolve_path, parent_path)
            siblings = await asyncio.to_thread(drive.list_dir, parent_fid)
            if any(item.name.strip() == name.strip() for item in siblings):
                return Reply.text(f"这个目录下已经有 {name} 了。")
            await asyncio.to_thread(drive.mkdir, parent_fid, name)
            state.pop("dirs", None)
            return Reply.text(f"已新建 {full_path}，发「目录 {full_path}」看看。")
        except Exception as exc:
            return Reply.text(self._error_text(exc))

    def terminate(self):
        for task in (*self.tasks.values(), *self.organize_tasks.values()):
            task.cancel()
        self.tasks.clear()
        self.organize_tasks.clear()



# --- DriveWalker: direct Quark-drive walk/delete without qas ---
import posixpath
from dataclasses import dataclass

from csw.quark_drive import DriveError as _QuarkDriveError
from csw.quark_drive import QuarkDrive

DriveError = _QuarkDriveError


@dataclass(frozen=True)
class DriveEntry:
    fid: str
    name: str
    path: str
    is_dir: bool
    size: int = 0
    created_at: int = 0


class DriveWalker:
    """Walk and delete files directly via the Quark drive API."""

    def __init__(self, cookie, timeout=25):
        if not cookie:
            raise DriveError("没有可用的夸克 cookie")
        self.drive = QuarkDrive(cookie, timeout)

    def _ls(self, path):
        fid = self.drive.resolve_path(path)
        children = self.drive.list_dir(fid)
        entries = []
        for item in children:
            child_path = posixpath.join(path.rstrip("/"), item.name)
            if not child_path.startswith("/"):
                child_path = "/" + child_path
            entries.append(
                DriveEntry(
                    fid=item.fid,
                    name=item.name,
                    path=child_path,
                    is_dir=bool(item.is_dir),
                    size=int(item.size or 0),
                )
            )
        return entries

    def walk(self, root, max_depth=8, workers=8):
        """BFS traversal, sequential per level (avoid Quark rate limits).

        Returns (files, directories) as lists of DriveEntry.
        """
        files = []
        directories = []
        try:
            root_fid = self.drive.resolve_path(root)
        except DriveError:
            raise
        root_entry = DriveEntry(
            fid=root_fid,
            name=posixpath.basename(root) or root,
            path=root,
            is_dir=True,
        )
        directories.append(root_entry)
        level = [(root, 0)]
        visited = set()
        while level:
            next_level = []
            for path, depth in level:
                key = path.rstrip("/") or "/"
                if key in visited:
                    continue
                visited.add(key)
                try:
                    entries = self._ls(path)
                except DriveError as exc:
                    log.warning("列出目录 %s 失败: %s", path, exc)
                    continue
                for entry in entries:
                    if entry.is_dir:
                        if depth + 1 <= max_depth:
                            directories.append(entry)
                            next_level.append((entry.path, depth + 1))
                        else:
                            continue
                    else:
                        files.append(entry)
            level = next_level
        return files, directories

    def delete(self, path):
        try:
            fid = self.drive.resolve_path(path)
        except DriveError as exc:
            raise DriveError(str(exc), not_found=True) from exc
        self.drive.delete_sync([fid], timeout=30)
        return None

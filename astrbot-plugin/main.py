from __future__ import annotations

import sys
import asyncio
import importlib
import json
import logging
import re
import time
from datetime import date, timedelta
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register


@register("cloud_saver_watch", "CloudSaver-Bot", "CloudSaver 追更插件", "1.0.0")
class CloudSaverWatchPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        configured_root = (config.get("repo_path") or "").strip()
        self.root = Path(configured_root).expanduser() if configured_root else Path(__file__).resolve().parents[1]
        self._mods = None
        self._pending: dict[str, dict] = {}
        self._clean: dict[str, dict] = {}
        self._clean_tasks: dict[str, asyncio.Task] = {}
        self._dirs: dict[str, dict] = {}
        self._ops: dict[str, dict] = {}
        self._op_tasks: dict[str, asyncio.Task] = {}
        self._organize: dict[str, dict] = {}
        self._organize_tasks: dict[str, asyncio.Task] = {}
        if (self.root / "config.json").is_file() and (self.root / "csw" / "__init__.py").is_file():
            if str(self.root) not in sys.path:
                sys.path.insert(0, str(self.root))
            # 插件重载不会重载 csw.*，清掉旧缓存才能读到仓库里的最新代码
            for module_name in [name for name in sys.modules if name == "csw" or name.startswith("csw.")]:
                del sys.modules[module_name]
            importlib.invalidate_caches()
            qas = importlib.import_module("csw.qas")
            cloudsaver = importlib.import_module("csw.cloudsaver")
            douban = importlib.import_module("csw.douban")
            rank = importlib.import_module("csw.rank")
            labels = importlib.import_module("csw.labels")
            card = importlib.import_module("csw.card")
            quark_share = importlib.import_module("csw.quark_share")
            paging = importlib.import_module("csw.paging")
            dedupe = importlib.import_module("csw.dedupe")
            netdisk = importlib.import_module("csw.netdisk")
            clean = importlib.import_module("csw.clean")
            drive = importlib.import_module("csw.quark_drive")
            ops = importlib.import_module("csw.ops")
            self._mods = {
                "AppConfig": importlib.import_module("csw.config").AppConfig,
                "QasClient": qas.QasClient,
                "QasError": qas.QasError,
                "CloudSaverClient": cloudsaver.CloudSaverClient,
                "CloudSaverError": cloudsaver.CloudSaverError,
                "DoubanClient": douban.DoubanClient,
                "rank_items": rank.rank_items,
                "score_title": rank.score_title,
                "QuarkShareProbe": quark_share.QuarkShareProbe,
                "ShareInfo": quark_share.ShareInfo,
                "Card": card.Card,
                "render_grid": card.render_grid,
                "render_sheet": card.render_sheet,
                "resolve_tags": labels.resolve_tags,
                "card_meta": labels.card_meta,
                "card_note": labels.card_note,
                "format_size": labels.format_size,
                "episode_count": labels.episode_count,
                "PAGE_SIZE": paging.PAGE_SIZE,
                "note_for": paging.note_for,
                "page_entries": paging.page_entries,
                "merge_pairs": dedupe.merge_pairs,
                "NetdiskClient": netdisk.NetdiskClient,
                "NetdiskError": netdisk.NetdiskError,
                "Entry": netdisk.Entry,
                "is_junk": clean.is_junk,
                "filter_junk": clean.filter_junk,
                "summarize": clean.summarize,
                "top_dirs": clean.top_dirs,
                "is_within": clean.is_within,
                "norm_path": clean.norm_path,
                "QuarkDrive": drive.QuarkDrive,
                "DriveError": drive.DriveError,
                "DriveItem": drive.DriveItem,
                "parse_move": ops.parse_move,
                "parse_rename": ops.parse_rename,
                "is_index": ops.is_index,
                "pick_indices": ops.pick_indices,
                "fmt_size": ops.fmt_size,
                "match_root": ops.match_root,
                "group_files": ops.group_files,
                "is_episode_name": ops.is_episode_name,
                "parse_page_command": paging.parse_page_command,
                "directory_total_pages": paging.directory_total_pages,
                "directory_page_entries": paging.directory_page_entries,
                "DIR_PAGE_SIZE": paging.DIR_PAGE_SIZE,
                "total_pages": paging.total_pages,
                "StateStore": importlib.import_module("csw.store").StateStore,
                "state_lock": importlib.import_module("csw.store").state_lock,
                "is_new_resource": importlib.import_module("csw.store").is_new_resource,
                "sanitize_name": importlib.import_module("csw.utils").sanitize_name,
                "display_title": importlib.import_module("csw.utils").display_title,
                "short_title": importlib.import_module("csw.utils").short_title,
                "extract_uid": importlib.import_module("csw.utils").extract_uid,
            }

    async def initialize(self):
        if self._mods is None:
            logger.error("Invalid CloudSaver-Bot repository root: %s. Set repo_path in the WebUI to the absolute repository path containing config.json and csw/.", self.root)

    def _config(self):
        if self._mods is None:
            raise RuntimeError(f"无效的仓库目录 {self.root}；请在 WebUI 填写 repo_path")
        return self._mods["AppConfig"].load(self.root / "config.json")

    def _store(self, config):
        path = Path(config.watch.state_file)
        if not path.is_absolute():
            path = self.root / path
        return self._mods["StateStore"](path)

    def _ensure_qas_task(self, qas, store_path, taskname, shareurl, savepath, enddate):
        """把同步锁和锁内 HTTP 请求放在同一工作线程，避免等待锁时卡住事件循环。"""
        with self._mods["state_lock"](store_path, timeout=30):
            existing = {task.get("taskname") or "" for task in qas.list_tasks()}
            if taskname in existing:
                return True
            qas.add_task(taskname=taskname, shareurl=shareurl, savepath=savepath, enddate=enddate)
            return False

    @filter.command("搜索")
    async def search(self, event: AstrMessageEvent):
        keyword = (event.message_str or "").strip()[len("/搜索"):].strip()
        if not keyword:
            yield event.plain_result("用法：/搜索 <关键词>")
            return
        try:
            async for result in self._do_interactive_search(event, keyword):
                yield result
        except Exception as exc:
            logger.exception("搜索指令发生异常")
            yield event.plain_result(f"搜索失败：{exc}")

    @filter.command("保存")
    async def save_share(self, event: AstrMessageEvent):
        parts = (event.message_str or "").strip()[len("/保存"):].strip().split(maxsplit=1)
        if not parts or not self._mods["extract_uid"](parts[0]).startswith("quark:"):
            yield event.plain_result("用法：/保存 <夸克分享链接> [任务名]")
            return
        url = parts[0]
        try:
            config = self._config()
            qas = self._mods["QasClient"](config.qas.base_url, config.qas.token)
            name = self._mods["sanitize_name"](parts[1] if len(parts) > 1 else url.split("/s/")[-1].split("?")[0])
            store_path = self._store(config).path
            savepath = f"{config.watch.items[0].save_path.rstrip('/')}/{name}" if config.watch.items and config.watch.items[0].save_path else f"/{name}"
            enddate = (date.today() + timedelta(days=config.watch.task_enddate_days)).strftime("%Y-%m-%d") if config.watch.task_enddate_days > 0 else None
            already_exists = await asyncio.to_thread(
                self._ensure_qas_task, qas, store_path, name, url, savepath, enddate
            )
            if already_exists:
                yield event.plain_result(f"qas 中已存在任务“{name}”，未重复创建。")
                return
            try:
                await asyncio.to_thread(qas.run_now)
            except self._mods["QasError"] as exc:
                yield event.plain_result(f"任务“{name}”已创建；立即触发失败（{exc}），后续由 qas 定时执行。")
                return
            yield event.plain_result(f"已创建任务“{name}”并请求 qas 立即执行，保存目录：{savepath}")
        except Exception as exc:
            logger.exception("保存指令发生异常")
            yield event.plain_result(f"保存失败：{exc}")
    @filter.command("追更")
    async def follow(self, event: AstrMessageEvent):
        message = (event.message_str or "").strip()
        keyword = message[len("/追更"):].strip()
        if not keyword:
            yield event.plain_result("用法：/追更 <关键词>")
            return

        try:
            config = self._config()
            watch = next((item for item in config.watch.items if item.keyword == keyword), None)
            if watch is None:
                yield event.plain_result(f"配置中没有关键词“{keyword}”，请先在 config.json 的 watch.items 添加该监听项。")
                return
            if not config.qas.base_url or not config.qas.token:
                yield event.plain_result("config.json 中未配置 qas.base_url 或 qas.token。")
                return

            qas = self._mods["QasClient"](config.qas.base_url, config.qas.token)
            suggestions = qas.suggestions(keyword)
            created, skipped, failed, deferred = [], [], [], 0
            quota = max(0, int(watch.max_new_per_run))
            built = 0
            store_path = self._store(config).path
            with self._mods["state_lock"](store_path, timeout=30):
                store = self._store(config)
                existing_tasks = {task.get("taskname") or "" for task in qas.list_tasks()}
                seen: set[str] = set()
                candidates = []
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
                    if not self._mods["is_new_resource"](store, keyword, item.uid, item.title, item.url):
                        continue
                    candidates.append(item)
                if config.filter.dedupe_by_title:
                    best = {}
                    for item in candidates:
                        title_key = "".join((item.title or "").split()) or item.uid
                        current = best.get(title_key)
                        if current is None or (item.published or "") > (current.published or ""):
                            best[title_key] = item
                    candidates = list(best.values())
                candidates.sort(key=lambda item: item.published or "", reverse=True)
                for item in candidates:
                    taskname = self._mods["sanitize_name"](item.title or f"{keyword}-{item.uid[-8:]}")
                    if taskname in existing_tasks:
                        store.mark(keyword, item.uid, title=item.title, url=item.url,
                                   status="created", taskname=taskname,
                                   note="已存在同名任务，未重复创建")
                        skipped.append(taskname)
                        store.save()
                        continue
                    if built >= quota:
                        store.mark(keyword, item.uid, title=item.title, url=item.url,
                                   status="pending", note="超出本轮配额，下次继续")
                        deferred += 1
                        store.save()
                        continue
                    built += 1
                    savepath = f"{watch.save_path.rstrip('/')}/{taskname}" if watch.save_path else f"/{taskname}"
                    try:
                        qas.add_task(
                            taskname=taskname,
                            shareurl=item.url,
                            savepath=savepath,
                            enddate=(date.today() + timedelta(days=config.watch.task_enddate_days)).strftime("%Y-%m-%d")
                            if config.watch.task_enddate_days > 0 else None,
                        )
                    except self._mods["QasError"] as exc:
                        logger.warning("追更任务创建失败（%s）：%s", taskname, exc)
                        store.mark(keyword, item.uid, title=item.title, url=item.url,
                                   status="failed", note=str(exc)[:200])
                        failed.append(taskname)
                        store.save()
                        continue
                    existing_tasks.add(taskname)
                    store.mark(keyword, item.uid, title=item.title, url=item.url,
                               status="created", taskname=taskname)
                    created.append(taskname)
                    store.save()

                store.touch(keyword)
                store.save()
            lines = [f"关键词“{keyword}”：搜索到 {len(suggestions)} 条，新增资源 {len(candidates)} 条。",
                     f"已建任务 {len(created)} 个；跳过同名任务 {len(skipped)} 个；失败 {len(failed)} 个；"
                     f"超配额待下轮 {deferred} 个。"]
            lines.extend(f"✓ {name}" for name in created[:20])
            if len(created) > 20:
                lines.append(f"…另有 {len(created) - 20} 个任务")
            if failed:
                lines.append("失败：" + "、".join(failed[:10]))
            yield event.plain_result("\n".join(lines))
        except (OSError, ValueError) as exc:
            logger.warning("追更指令执行失败：%s", exc)
            yield event.plain_result(f"追更失败：{exc}")
        except Exception as exc:
            logger.exception("追更指令发生异常")
            yield event.plain_result(f"追更失败：{exc}")

    @filter.command("追更列表")
    async def follow_list(self, event: AstrMessageEvent):
        try:
            config = self._config()
            items = config.watch.items
            if not items:
                yield event.plain_result("config.json 的 watch.items 中没有监听关键词。")
                return
            lines = ["配置的监听关键词："]
            for item in items:
                state = "启用" if item.enabled else "停用"
                lines.append(f"- {item.keyword}（{state}，保存到 {item.save_path or '/'}）")
            yield event.plain_result("\n".join(lines))
        except Exception as exc:
            logger.exception("读取追更列表失败")
            yield event.plain_result(f"读取追更列表失败：{exc}")

    @filter.command("追更状态")
    async def follow_status(self, event: AstrMessageEvent):
        try:
            config = self._config()
            store_path = self._store(config).path
            try:
                with self._mods["state_lock"](store_path, timeout=3):
                    store = self._store(config)
                    keywords = list(dict.fromkeys(
                        [item.keyword for item in config.watch.items]
                        + list(store.data.get("keywords", {}).keys())
                    ))
                    if not keywords:
                        yield event.plain_result("暂无监听关键词或快照记录。")
                        return
                    lines = ["追更快照状态："]
                    for keyword in keywords:
                        stats = store.stats(keyword)
                        lines.append(
                            f"- {keyword}：基线 {stats['baseline']}，已建 {stats['created']}，"
                            f"待建 {stats['pending']}，失败 {stats['failed']}（上次运行：{stats['last_run']}）"
                        )
                    yield event.plain_result("\n".join(lines))
            except TimeoutError:
                yield event.plain_result("快照正被占用，请稍后再试")
        except Exception as exc:
            logger.exception("读取追更状态失败")
            yield event.plain_result(f"读取追更状态失败：{exc}")

    async def _do_interactive_search(self, event, keyword: str):
        config = self._config()
        qas = self._mods["QasClient"](config.qas.base_url, config.qas.token)
        douban = self._mods["DoubanClient"]()
        dlist = await asyncio.to_thread(douban.search, keyword, limit=3)
        # 豆瓣 suggest 按热度排序，首条未必是用户要的那一部（如搜「流浪地球」首条是第二部）
        exact = [item for item in dlist if item.get("title") == keyword]
        main_movie = (exact or dlist or [None])[0]
        detail = (
            await asyncio.to_thread(douban.detail, main_movie["id"])
            if main_movie and main_movie.get("id")
            else None
        )
        results = await asyncio.to_thread(qas.suggestions, keyword)
        results = [item for item in results if self._mods["extract_uid"](item.url).startswith("quark:")]
        if config.filter.require_title_match:
            results = [item for item in results if keyword.lower() in (item.title or "").lower()]

        # 同一标题可能对应多个分享链接，只留最新的一条再参与排序
        unique: dict[str, object] = {}
        for item in results:
            key = item.title or item.url
            current = unique.get(key)
            if current is None or (item.published or "") > (current.published or ""):
                unique[key] = item
        results = list(unique.values())

        cores = [keyword]
        for movie in (main_movie or {}, detail or {}):
            title = movie.get("title")
            if title and title not in cores:
                cores.append(title)
        year = (detail or {}).get("year") or (main_movie or {}).get("year")
        total_found = len(results)
        ranked = self._mods["rank_items"](results, cores, year, limit=60)
        if not ranked:
            yield event.plain_result(f"没有找到「{keyword}」的可转存资源，换个片名或稍后再试。")
            return

        # 只留跟最佳候选同一档位的候选
        score_title = self._mods["score_title"]
        best_score = score_title(ranked[0].title or "", cores, year) or 0
        same_tier = [
            item for item in ranked
            if (score_title(item.title or "", cores, year) or 0) >= best_score - 70
        ][:60]
        # 探测真实体积，顺手把已失效的链接挑出去
        pairs = await self._probe_shares(qas, same_tier)
        pairs = self._mods["merge_pairs"](pairs)
        alive = [pair for pair in pairs if pair[1].alive is not False]
        total_alive = sum(pair[1].alive is True for pair in pairs)
        total_dead = sum(pair[1].alive is False for pair in pairs)
        unknown = len(pairs) - total_alive - total_dead
        matched = len(pairs)
        filtered = total_found - matched
        chosen = alive or pairs
        entries = []
        for item, info in chosen:
            clean = self._mods["display_title"](item.title or "")
            name = self._mods["short_title"](clean) or "未命名资源"
            episodes = self._mods["episode_count"](clean)
            entries.append({
                "title": name,
                "url": item.url,
                "tags": self._mods["resolve_tags"](clean, info.hint_text(), info.size, info.files),
                "size": self._mods["format_size"](info.size) or "未知",
                "meta": self._mods["card_meta"](info.size, episodes, info.files),
                "note": self._mods["card_note"](info.size, episodes, info.files, item.published or ""),
                "dead": info.alive is False,
            })

        if detail:
            title = detail.get("title") or main_movie.get("title") or keyword
            info = f"《{title}》"
            if detail.get("year"):
                info += f"({detail['year']})"
            extras = []
            if detail.get("rate"):
                extras.append(f"★{detail['rate']}")
            if detail.get("types"):
                extras.append("/".join(detail["types"]) if isinstance(detail["types"], list) else str(detail["types"]))
            if detail.get("duration"):
                extras.append(str(detail["duration"]))
            if extras:
                info += " " + " ".join(extras)
        elif main_movie:
            title = main_movie.get("title") or keyword
            info = f"《{title}》({main_movie.get('year')})" if main_movie.get("year") else f"《{title}》"
        else:
            info = f"「{keyword}」搜索结果"

        # 豆瓣图有防盗链，平台直连会被 418 拒绝，必须先下载到本地再发
        poster = None
        if main_movie and main_movie.get("img"):
            poster = await asyncio.to_thread(douban.download_poster, main_movie["img"])
            if not poster:
                logger.warning("海报下载失败，本次仅发送文字列表：%s", main_movie["img"])

        pages = self._mods["total_pages"](len(entries))
        self._pending[event.unified_msg_origin] = {
            "keyword": keyword,
            "poster": poster,
            "info": info,
            "entries": entries,
            "page": 0,
            "total_found": total_found,
            "total_alive": total_alive,
            "total_dead": total_dead,
            "unknown": unknown,
            "matched": matched,
            "filtered": filtered,
            "probed": len(pairs),
            "created": time.time(),
        }
        grid = None
        try:
            grid = await self._render_page(
                entries, 0, poster, info, total_found, matched, total_alive, total_dead,
            )
        except Exception:
            logger.exception("海报墙渲染失败，退回文字列表")

        if grid:
            yield event.image_result(grid)
            first_line = self._stats_line(
                0, pages, total_found, matched, total_alive, total_dead, unknown, filtered
            )
            turn_page = '，回"下一页"翻页' if pages > 1 else ""
            yield event.plain_result(first_line + f'\n回复序号保存{turn_page}，/取消 退出。')
            return

        yield event.plain_result(self._page_fallback(
            entries, 0, pages, total_found, matched, total_alive, total_dead, unknown, filtered
        ))

    def _cards_for_page(self, entries, page: int):
        start = page * self._mods["PAGE_SIZE"]
        return [
            self._mods["Card"](
                index=index,
                title=entry["title"],
                tags=entry["tags"],
                size=entry["size"],
                meta=entry["meta"],
                note=entry["note"],
                dead=entry["dead"],
            )
            for index, entry in enumerate(self._mods["page_entries"](entries, page), 1)
        ]

    async def _render_page(
        self, entries, page: int, poster, header: str, total_found: int,
        matched: int, total_alive: int, total_dead: int,
    ):
        cards = self._cards_for_page(entries, page)
        pages = self._mods["total_pages"](len(entries))
        subheader = f"第 {page + 1}/{pages} 页" if pages > 1 else ""
        stats_note = f"共 {total_found} · 匹配 {matched} · 有效 {total_alive} · 失效 {total_dead}"
        note = stats_note + "\n" + self._mods["note_for"](page + 1, pages)
        return await asyncio.to_thread(
            self._mods["render_sheet"], cards, poster, header, subheader,
            note,
        )

    def _stats_line(self, page: int, pages: int, total_found: int, matched: int,
                    total_alive: int, total_dead: int, unknown: int, filtered: int) -> str:
        tail = f"（其余 {filtered} 条与本片无关或重复，已跳过）" if filtered else ""
        if total_alive == 0 and total_dead == 0 and unknown > 0:
            body = f"共 {total_found} 条资源，匹配本片 {matched} 条：有效性未确认（探测超时），可逐条尝试"
        elif total_alive == 0 and unknown == 0:
            body = f"共 {total_found} 条资源，匹配本片 {matched} 条：失效 {total_dead} 条，全部已失效"
        else:
            body = f"共 {total_found} 条资源，匹配本片 {matched} 条：有效 {total_alive} 条、失效 {total_dead} 条"
            if unknown:
                body += f"、超时未确认 {unknown} 条"
        return f"{body}{tail}。第 {page + 1}/{pages} 页。"

    def _page_fallback(self, entries, page: int, pages: int, total_found: int, matched: int,
                       total_alive: int, total_dead: int, unknown: int, filtered: int) -> str:
        current = self._mods["page_entries"](entries, page)
        lines = [self._stats_line(page, pages, total_found, matched, total_alive, total_dead, unknown, filtered)]
        for index, entry in enumerate(current, 1):
            lines.append(f"{index}. {entry['title']}  |  {'/'.join(entry['tags'])}  |  {entry['meta']}")
        hint = '，回"下一页"翻页' if pages > 1 else ""
        lines.append(f"回复序号保存{hint}，/取消 退出。")
        return "\n".join(lines)

    async def _probe_shares(self, qas, items):
        """并发探测夸克分享的真实体积；失败时返回「未知」而不是中断整次搜索。"""
        if not items:
            return []
        try:
            cookie = await asyncio.to_thread(qas.quark_cookie)
            probe = self._mods["QuarkShareProbe"](cookie, timeout=5)
            infos = await asyncio.to_thread(probe.probe_many, [item.url for item in items], workers=14)
        except Exception:
            logger.exception("探测夸克分享体积失败，本次仅按标题展示")
            infos = [self._mods["ShareInfo"]() for _ in items]
        return list(zip(items, infos))


    @filter.regex(r"^(?:我想看|我要看|想看|找一下|帮我找|搜一下|有没有)\s*(.{1,40})$")
    async def nl_search(self, event: AstrMessageEvent):
        match = re.match(r"^(?:我想看|我要看|想看|找一下|帮我找|搜一下|有没有)\s*(.{1,40})$", event.get_message_str().strip())
        keyword = match.group(1) if match else ""
        keyword = re.sub(r"(?:的资源|电视剧|电影|的剧|的|吧|呢|啊)+$", "", keyword).strip()
        if not keyword:
            yield event.plain_result("想看什么？直接说片名就行，比如「我想看流浪地球」")
            event.stop_event()
            return
        try:
            async for result in self._do_interactive_search(event, keyword):
                yield result
        except Exception as exc:
            logger.exception("自然语言搜索失败")
            yield event.plain_result(f"搜索失败：{exc}")
        event.stop_event()

    @filter.regex(r"^\s*(\d{1,2})\s*$")
    async def pick_number(self, event: AstrMessageEvent):
        origin = event.unified_msg_origin
        state = self._pending.get(origin)
        if not state:
            return
        if time.time() - state["created"] > 600:
            self._pending.pop(origin, None)
            return
        match = re.match(r"^\s*(\d{1,2})\s*$", event.get_message_str())
        idx = int(match.group(1)) if match else 0
        current_entries = self._mods["page_entries"](state["entries"], state["page"])
        if idx < 1 or idx > len(current_entries):
            yield event.plain_result(f"当前页只有 1-{len(current_entries)} 号。")
            event.stop_event()
            return
        picked = state["entries"][state["page"] * self._mods["PAGE_SIZE"] + idx - 1]
        try:
            config = self._config()
            qas = self._mods["QasClient"](config.qas.base_url, config.qas.token)
            taskname = self._mods["sanitize_name"](picked["title"])
            savepath = config.watch.items[0].save_path if config.watch.items else "/"
            if not savepath:
                savepath = "/"
            store_path = self._store(config).path
            enddate = (date.today() + timedelta(days=config.watch.task_enddate_days)).strftime("%Y-%m-%d") if config.watch.task_enddate_days > 0 else None
            already_exists = await asyncio.to_thread(
                self._ensure_qas_task, qas, store_path, taskname, picked["url"], savepath, enddate
            )
            self._pending.pop(origin, None)
            if already_exists:
                yield event.plain_result(f"qas 中已存在任务「{taskname}」，未重复创建。")
                event.stop_event()
                return
            await asyncio.to_thread(qas.run_now)
            yield event.plain_result(f"已保存「{picked['title']}」到 {savepath}，qas 已开始转存。")
        except Exception as exc:
            logger.exception("序号保存失败")
            yield event.plain_result(f"保存失败：{exc}")
        event.stop_event()

    @filter.regex(r"^\s*(下一页|下页|翻页|继续|上一页|上页|第\s*\d{1,2}\s*页)\s*$")
    async def flip_page(self, event: AstrMessageEvent):
        origin = event.unified_msg_origin
        command = self._mods["parse_page_command"](event.get_message_str())
        if command is None:
            yield event.plain_result("现在没有可翻页的内容。发‘目录’看网盘，或发‘我想看 片名’搜片。")
            event.stop_event()
            return
        state = self._pending.get(origin)
        if state and time.time() - state["created"] <= 600:
            direction, value = command
            current = state["page"]
            pages = self._mods["total_pages"](len(state["entries"]))
            target = current + value if direction == "next" else current - value if direction == "prev" else value - 1
            if target == current:
                yield event.plain_result(f"已经在第 {current + 1} 页了")
                event.stop_event()
                return
            if target < 0 or target >= pages:
                yield event.plain_result(f"只有 {pages} 页")
                event.stop_event()
                return
            state["page"] = target
            try:
                image = await self._render_page(state["entries"], target, state["poster"], state["info"],
                    state["total_found"], state["matched"], state["total_alive"], state["total_dead"])
                if image:
                    yield event.image_result(image)
                    yield event.plain_result(f"第 {target + 1}/{pages} 页 · 共 {len(state['entries'])} 条")
                else:
                    yield event.plain_result(self._page_fallback(state["entries"], target, pages,
                        state["total_found"], state["matched"], state["total_alive"], state["total_dead"],
                        state["unknown"], state["filtered"]))
            except Exception:
                logger.exception("翻页卡片渲染失败，退回文字列表")
                yield event.plain_result(self._page_fallback(state["entries"], target, pages,
                    state["total_found"], state["matched"], state["total_alive"], state["total_dead"],
                    state["unknown"], state["filtered"]))
            event.stop_event()
            return
        directory = self._dirs.get(origin)
        if directory:
            direction, value = command
            current = directory.get("page", 0)
            pages = self._mods["directory_total_pages"](len(directory["items"]))
            target = current + value if direction == "next" else current - value if direction == "prev" else value - 1
            if target == current:
                yield event.plain_result(f"已经在第 {current + 1} 页了")
            elif target < 0:
                yield event.plain_result("已经是第一页了")
            elif target >= pages:
                yield event.plain_result(f"只有 {pages} 页")
            else:
                directory["page"] = target
                yield event.plain_result(self._render_dir_page(origin, target))
            event.stop_event()
            return
        yield event.plain_result("现在没有可翻页的内容。发‘目录’看网盘，或发‘我想看 片名’搜片。")
        event.stop_event()

    @filter.command("取消")
    async def cancel_pick(self, event: AstrMessageEvent):
        removed = self._pending.pop(event.unified_msg_origin, None)
        yield event.plain_result("已取消待选。" if removed else "当前没有待选的搜索结果。")

    async def _send_clean(self, umo: str, text: str):
        try:
            from astrbot.api.message_components import Plain
            from astrbot.core.message.message_event_result import MessageChain
            await self.context.send_message(umo, MessageChain([Plain(text)]))
        except Exception as exc:
            logger.warning("网盘管理消息推送失败: %s", exc)

    def _manage_log(self, **row):
        try:
            path = self.root / "data" / "manage_log.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        except Exception as exc:
            logger.warning("网盘管理日志写入失败: %s", exc)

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

    @filter.command("目录")
    async def drive_directory(self, event: AstrMessageEvent):
        cfg = self._config()
        text = (event.message_str or "").strip()
        arg = text[len("/目录"):].strip()
        requested_page = 0
        page_match = re.search(r"(?:^|\s+)(\d+)$", arg)
        if page_match:
            prefix = arg[:page_match.start()].strip()
            requested_page = max(0, int(page_match.group(1)) - 1)
            arg = prefix
        root_match = self._mods["match_root"](cfg.manage.roots, arg) if arg and not arg.startswith("/") else None
        path = root_match or (self._mods["norm_path"](arg) if arg else cfg.manage.roots[0])
        if not self._allowed_drive_path(path, cfg.manage.roots):
            yield event.plain_result("只能浏览这些目录：" + "、".join(cfg.manage.roots))
            return
        try:
            drive = await self._drive_client(cfg)
            stat = await asyncio.to_thread(drive.stat, path)
            if not stat.is_dir:
                yield event.plain_result(f"{path} 是文件，不是目录。发「目录 {path.rsplit('/', 1)[0] or '/'}」看它上一级。")
                return
            fid, items = await asyncio.to_thread(self._list_drive_dir, drive, path)
        except Exception as exc:
            if "找不到夸克网盘路径" in str(exc):
                yield event.plain_result(f"没找到这个目录：{path}")
                return
            yield event.plain_result(self._drive_error_text(exc))
            return
        umo = event.unified_msg_origin
        self._dirs[umo] = {"path": path, "fid": fid, "items": items, "page": 0, "at": time.time()}
        if not items:
            yield event.plain_result("这个目录是空的。")
            return
        pages = self._mods["directory_total_pages"](len(items))
        requested_page = min(requested_page, pages - 1)
        self._dirs[umo]["page"] = requested_page
        yield event.plain_result(self._render_dir_page(umo, requested_page))

    def _render_dir_page(self, umo, page):
        directory = self._dirs[umo]
        items = directory["items"]
        pages = self._mods["directory_total_pages"](len(items))
        shown = self._mods["directory_page_entries"](items, page)
        offset = page * self._mods["DIR_PAGE_SIZE"]
        path = directory["path"]
        count_label = f"第 {page + 1}/{pages} 页" if pages > 1 else f"显示 {len(shown)} 项"
        lines = [f"{path}（共 {len(items)} 项，{count_label}）"]
        lines.extend(f"{offset + index:2d} {'/' if item.is_dir else ' '} {item.name}" for index, item in enumerate(shown, 1))
        if pages > 1:
            lines.append(f"发「下一页」「上一页」或「第 3 页」翻页（序号是全量序号）；"
                         f"「移动 1,3 到 个人影视」按上面的序号操作")
        else:
            lines.append("发「移动 1,3 到 个人影视」「重命名 1 新名字」；目录加 / 前缀")
        return "\n".join(lines)

    def _list_drive_dir(self, drive, path):
        fid = drive.resolve_path(path)
        raw = drive.list_dir(fid)
        items = [self._mods["DriveItem"](it.fid, it.name, it.is_dir, it.size,
                                           self._mods["norm_path"](path + "/" + it.name)) for it in raw]
        items.sort(key=lambda it: (not it.is_dir, it.name.casefold()))
        return fid, items

    @filter.command("移动")
    async def drive_move(self, event: AstrMessageEvent):
        async for result in self._prepare_op(event, "move"):
            yield result

    @filter.command("复制")
    async def drive_copy(self, event: AstrMessageEvent):
        async for result in self._prepare_op(event, "copy"):
            yield result

    def _find_drive_matches(self, drive, roots, query, dirs_only=False, exact=False, stop_at_first: bool = False):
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
                    item_path = self._mods["norm_path"](path + "/" + item.name)
                    enriched = self._mods["DriveItem"](item.fid, item.name, item.is_dir, item.size, item_path)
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

    async def _prepare_op(self, event, kind: str):
        cfg = self._config()
        umo = event.unified_msg_origin
        text = (event.message_str or "").strip()
        parsed = self._mods["parse_move"](text)
        if not parsed:
            yield event.plain_result(f"用法：{kind == 'move' and '移动' or '复制'} 1,3 到 目标目录")
            return
        source_specs, target_spec = parsed
        directory = self._dirs.get(umo)
        if any(self._mods["is_index"](spec) for spec in source_specs) and not directory:
            yield event.plain_result("先发「目录」看一下有哪些文件。")
            return
        try:
            drive = await self._drive_client(cfg)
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
                elif self._mods["is_index"](spec):
                    picked = self._mods["pick_indices"](directory["items"], spec)
                    if not picked:
                        raise ValueError(f"序号无效：{spec}")
                    sources.extend(picked)
                elif spec.startswith("/"):
                    item = await asyncio.to_thread(drive.stat, spec)
                    sources.append(self._mods["DriveItem"](item.fid, item.name, item.is_dir, item.size,
                                                            self._mods["norm_path"](spec)))
                else:
                    in_view = [it for it in (directory or {}).get("items", [])
                               if it.name.strip() == spec.strip() or spec.strip().casefold() in it.name.strip().casefold()]
                    found = in_view or await asyncio.to_thread(
                        self._find_drive_matches, drive, cfg.manage.roots, spec, False
                    )
                    if len(found) > 1:
                        raise ValueError("找到多个匹配项，请改用序号或完整路径：" + "、".join(it.path for it in found[:10]))
                    if not found:
                        raise ValueError(f"没找到源项目 {spec}")
                    sources.extend(found)
            target = await self._resolve_op_target(drive, cfg.manage.roots, directory, target_spec)
            if not target.is_dir:
                raise ValueError("目标必须是目录。")
            if len(sources) > cfg.manage.max_ops_per_run:
                sources = sources[:cfg.manage.max_ops_per_run]
                clipped = True
            else:
                clipped = False
            for source in sources:
                if not self._allowed_drive_path(source.path, cfg.manage.roots):
                    raise ValueError(f"源路径不在允许范围内：{source.path}")
                if source.path in cfg.manage.roots:
                    raise ValueError("不能操作白名单根目录本身。")
                if not self._allowed_drive_path(target.path, cfg.manage.roots):
                    raise ValueError(f"目标路径不在允许范围内：{target.path}")
                if target.path == source.path or self._mods["is_within"](source.path, target.path) and target.path != source.path:
                    raise ValueError("不能把项目移动或复制到自身或其子目录。")
            sizes = [int(it.size or 0) for it in sources]
            self._ops[umo] = {"kind": kind, "fids": [it.fid for it in sources],
                              "names": [it.path for it in sources], "target_fid": target.fid,
                              "target_path": target.path, "sizes": sizes, "at": time.time()}
            total_size = sum(size for source, size in zip(sources, sizes) if not source.is_dir and size > 0)
            size_text = f"、共 {self._mods['fmt_size'](total_size)} " if total_size else ""
            lines = [f"将{'移动' if kind == 'move' else '复制'} {len(sources)} 项{size_text}到 {target.path}："]
            lines.extend(
                f" {i}. {source.path}" + (f"（{self._mods['fmt_size'](size)}）" if size > 0 else "")
                for i, (source, size) in enumerate(zip(sources, sizes), 1)
            )
            if kind == "copy" and total_size:
                lines.append(f"复制会额外占用 {self._mods['fmt_size'](total_size)} 空间。")
            lines.append("回「确认操作」执行，/取消操作 放弃（5 分钟内有效）。")
            if clipped:
                lines.insert(-1, f"（超过单次上限 {cfg.manage.max_ops_per_run}，已截断）")
            yield event.plain_result("\n".join(lines))
        except Exception as exc:
            yield event.plain_result(self._drive_error_text(exc))

    async def _resolve_op_target(self, drive, roots, directory, spec):
        if self._mods["is_index"](spec):
            if not directory:
                raise ValueError("先发「目录」看一下有哪些文件。")
            selected = self._mods["pick_indices"](directory["items"], spec)
            if len(selected) != 1 or not selected[0].is_dir:
                raise ValueError("目标序号必须对应一个目录。")
            return selected[0]
        if spec.startswith("/"):
            item = await asyncio.to_thread(drive.stat, spec)
            return self._mods["DriveItem"](item.fid, item.name, item.is_dir, item.size,
                                            self._mods["norm_path"](spec))
        root_path = self._mods["match_root"](roots, spec)
        if root_path:
            item = await asyncio.to_thread(drive.stat, root_path)
            return self._mods["DriveItem"](item.fid, item.name, item.is_dir, item.size,
                                            self._mods["norm_path"](root_path))
        current = [it for it in (directory or {}).get("items", [])
                   if it.is_dir and it.name.strip() == spec.strip()]
        found = current or await asyncio.to_thread(self._find_drive_matches, drive, roots, spec, True, True, True)
        if len(found) > 1:
            raise ValueError("找到多个目标目录，请用完整路径：" + "、".join(it.path for it in found[:10]))
        if not found:
            raise ValueError(f"没找到目标目录 {spec}，可用「目录 父路径」先看一眼")
        return found[0]

    @filter.command("重命名")
    async def drive_rename(self, event: AstrMessageEvent):
        cfg = self._config()
        umo = event.unified_msg_origin
        parsed = self._mods["parse_rename"]((event.message_str or "").strip())
        if not parsed:
            yield event.plain_result("用法：重命名 序号 新名字")
            return
        spec, new_name = parsed
        directory = self._dirs.get(umo)
        try:
            drive = await self._drive_client(cfg)
            if self._mods["is_index"](spec):
                if not directory:
                    raise ValueError("先发「目录」看一下有哪些文件。")
                picked = self._mods["pick_indices"](directory["items"], spec)
                if len(picked) != 1:
                    raise ValueError("重命名一次只能指定一个序号。")
                item = picked[0]
            elif spec.startswith("/"):
                item = await asyncio.to_thread(drive.stat, spec)
                item = self._mods["DriveItem"](item.fid, item.name, item.is_dir, item.size,
                                               self._mods["norm_path"](spec))
            else:
                matches = [it for it in (directory or {}).get("items", [])
                           if it.name.strip() == spec.strip() or spec.strip().casefold() in it.name.strip().casefold()]
                matches = matches or await asyncio.to_thread(
                    self._find_drive_matches, drive, cfg.manage.roots, spec, False
                )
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
            if not self._allowed_drive_path(item.path, cfg.manage.roots):
                raise ValueError("源路径不在允许范围内。")
            if item.path in cfg.manage.roots:
                raise ValueError("不能操作白名单根目录本身。")
            self._ops[umo] = {"kind": "rename", "fids": [item.fid], "names": [item.path],
                              "new_name": new_name, "sizes": [item.size], "at": time.time()}
            yield event.plain_result(f"将把 {item.path} 重命名为 {new_name}。回「确认操作」执行，/取消操作 放弃（5 分钟内有效）。")
        except Exception as exc:
            yield event.plain_result(self._drive_error_text(exc))

    @filter.command("确认操作")
    async def drive_confirm(self, event: AstrMessageEvent):
        umo = event.unified_msg_origin
        running = self._op_tasks.get(umo)
        if running and not running.done():
            yield event.plain_result("上一个操作还在跑。")
            return
        op = self._ops.get(umo)
        cfg = self._config()
        if not op or time.time() - op["at"] > cfg.manage.ops_preview_ttl:
            self._ops.pop(umo, None)
            yield event.plain_result("没有待确认的操作。")
            return
        self._op_tasks[umo] = asyncio.create_task(self._run_op(umo))
        yield event.plain_result(f"开始执行 {len(op['fids'])} 项，完成后推给你。")

    @filter.command("取消操作")
    async def drive_cancel(self, event: AstrMessageEvent):
        umo = event.unified_msg_origin
        task = self._op_tasks.get(umo)
        if task and not task.done():
            task.cancel()
        self._op_tasks.pop(umo, None)
        self._ops.pop(umo, None)
        yield event.plain_result("已取消。")

    async def _run_op(self, umo: str):
        op = self._ops.get(umo)
        if not op:
            return
        cfg = self._config()
        try:
            drive = await self._drive_client(cfg)
            kind = op["kind"]
            if kind in ("move", "copy"):
                task_id = await asyncio.to_thread(getattr(drive, kind), op["fids"], op["target_fid"])
                done = await asyncio.to_thread(drive.wait_task, task_id)
                action = "移动" if kind == "move" else "复制"
                result = (f"{action}完成：{len(op['fids'])} 项已{'移到' if kind == 'move' else '复制到'} {op['target_path']}。"
                          if done else f"{action}已提交，可能还在后台处理。")
                for path in op["names"]:
                    self._manage_log(ts=int(time.time()), action=kind, root=op["target_path"], path=path,
                                     ok=done, error="" if done else "task timeout")
            else:
                failures = []
                for fid, old_path in zip(op["fids"], op["names"]):
                    try:
                        await asyncio.to_thread(drive.rename, fid, op["new_name"])
                        self._manage_log(ts=int(time.time()), action="rename", root=old_path.rsplit("/", 1)[0],
                                         path=old_path, ok=True, error="")
                    except Exception as exc:
                        failures.append(str(exc))
                        self._manage_log(ts=int(time.time()), action="rename", root=old_path.rsplit("/", 1)[0],
                                         path=old_path, ok=False, error=str(exc))
                success = len(op["fids"]) - len(failures)
                result = f"重命名完成：成功 {success} 项，失败 {len(failures)} 项"
                if failures:
                    result += "\n失败原因：" + "；".join(failures[:3])
            await self._send_clean(umo, result)
        except Exception as exc:
            await self._send_clean(umo, self._drive_error_text(exc))
        finally:
            self._ops.pop(umo, None)
            self._op_tasks.pop(umo, None)
            self._dirs.pop(umo, None)

    @filter.command("归位")
    async def organize_preview(self, event: AstrMessageEvent):
        umo = event.unified_msg_origin
        directory = self._dirs.get(umo)
        cfg = self._config()
        if not directory:
            try:
                parent_path = cfg.manage.roots[0]
                drive = await self._drive_client(cfg)
                fid, items = await asyncio.to_thread(self._list_drive_dir, drive, parent_path)
                directory = {"path": parent_path, "fid": fid, "items": items, "page": 0, "at": time.time()}
                self._dirs[umo] = directory
            except Exception as exc:
                yield event.plain_result(self._drive_error_text(exc))
                return
        parent_path = directory["path"]
        if not self._allowed_drive_path(parent_path, cfg.manage.roots):
            yield event.plain_result("当前目录不在允许范围内，不能归位。")
            return
        groups, skipped = self._mods["group_files"](directory["items"])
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
            yield event.plain_result(
                f"没有可归位的文件。跳过：纯数字散集 {len(skipped['episodes'])} 个、"
                f"无视频的孤立文件 {len(skipped['orphan'])} 个、已存在同名目录 {len(skipped['conflict'])} 个。"
            )
            return
        self._organize[umo] = {"groups": groups, "parent_fid": directory["fid"],
                               "parent_path": parent_path, "at": time.time(), "truncated": truncated}
        total_files = sum(len(group["files"]) for group in groups)
        total_bytes = sum(group["bytes"] for group in groups)
        lines = [f"\u5f53\u524d\u76ee\u5f55\uff1a{parent_path}", f"归位预览：将新建 {len(groups)} 个目录、归入 {total_files} 个文件（共 {self._mods['fmt_size'](total_bytes)}）："]
        for index, group in enumerate(groups[:8], 1):
            names = "、".join(item.name for item in group["files"][:3])
            if len(group["files"]) > 3:
                names += "、…"
            lines.append(f" {index}. {group['dir_name']}/  ← {names}")
        if len(groups) > 8:
            lines.append(f" … 还有 {len(groups) - 8} 组")
        lines.append(
            f"跳过：纯数字散集 {len(skipped['episodes'])} 个、无视频的孤立文件 {len(skipped['orphan'])} 个、"
            f"已存在同名目录 {len(skipped['conflict'])} 个"
        )
        if truncated:
            lines.append(f"（超过单次上限 {limit} 组，本次只处理前 {limit} 组）")
        lines.append("回「确认归位」执行，/取消归位 放弃（5 分钟内有效）。")
        yield event.plain_result("\n".join(lines))

    @filter.command("确认归位")
    async def organize_confirm(self, event: AstrMessageEvent):
        umo = event.unified_msg_origin
        running = self._organize_tasks.get(umo)
        if running and not running.done():
            yield event.plain_result("上一个归位还在跑。")
            return
        state = self._organize.get(umo)
        cfg = self._config()
        if not state or time.time() - state["at"] > cfg.manage.ops_preview_ttl:
            self._organize.pop(umo, None)
            yield event.plain_result("没有待确认的归位。")
            return
        self._organize_tasks[umo] = asyncio.create_task(self._run_organize(umo))
        yield event.plain_result(f"开始归位 {len(state['groups'])} 组，完成后推给你。")

    @filter.command("取消归位")
    async def organize_cancel(self, event: AstrMessageEvent):
        umo = event.unified_msg_origin
        task = self._organize_tasks.get(umo)
        if task and not task.done():
            task.cancel()
        self._organize_tasks.pop(umo, None)
        self._organize.pop(umo, None)
        yield event.plain_result("已取消。")

    async def _run_organize(self, umo: str):
        state = self._organize.get(umo)
        if not state:
            return
        succeeded = 0
        file_count = 0
        failures = []
        try:
            cfg = self._config()
            if not self._allowed_drive_path(state["parent_path"], cfg.manage.roots):
                raise ValueError("当前目录不在允许范围内，已拒绝归位。")
            drive = await self._drive_client(cfg)
            for group in state["groups"]:
                error = ""
                try:
                    new_fid = await asyncio.to_thread(drive.mkdir, state["parent_fid"], group["dir_name"])
                    fids = [item.fid for item in group["files"]]
                    task_id = await asyncio.to_thread(drive.move, fids, new_fid)
                    ok = await asyncio.to_thread(drive.wait_task, task_id, 60)
                    if not ok:
                        raise TimeoutError("夸克任务超时")
                    succeeded += 1
                    file_count += len(fids)
                except Exception as exc:
                    error = self._drive_error_text(exc)
                    failures.append(f"{group['dir_name']}（{error}）")
                self._manage_log(ts=int(time.time()), action="organize", root=state["parent_path"],
                                 path=group["dir_name"], ok=not error, error=error)
            message = f"归位完成：{succeeded} 组 / {file_count} 个文件。"
            if failures:
                message += f"\n失败 {len(failures)} 组：" + "、".join(failures)
            if state.get("truncated"):
                message += '\n（本轮受单次上限限制，还有未处理的组，再发「归位」可继续。）'
            await self._send_clean(umo, message)
        except Exception as exc:
            await self._send_clean(umo, self._drive_error_text(exc))
        finally:
            self._organize.pop(umo, None)
            self._organize_tasks.pop(umo, None)
            self._dirs.pop(umo, None)

    @filter.command("新建")
    async def drive_mkdir(self, event: AstrMessageEvent):
        cfg = self._config()
        umo = event.unified_msg_origin
        text = (event.message_str or "").strip()
        name_or_path = re.sub(r"^/?新建\s*", "", text).strip()
        if not name_or_path:
            yield event.plain_result("用法：新建 目录名，或新建 /绝对/路径/目录名")
            return
        if name_or_path.startswith("/"):
            full_path = self._mods["norm_path"](name_or_path)
            parent_path, name = full_path.rsplit("/", 1)
            parent_path = parent_path or "/"
        else:
            directory = self._dirs.get(umo)
            if not directory:
                yield event.plain_result("先发「目录」选择要新建目录的父目录。")
                return
            parent_path = directory["path"]
            name = name_or_path
            full_path = self._mods["norm_path"](parent_path + "/" + name)
        if not name or "/" in name or len(name) > 100:
            yield event.plain_result("目录名必须非空、不含 / 且不超过 100 字。")
            return
        if not self._allowed_drive_path(parent_path, cfg.manage.roots):
            yield event.plain_result("只能在这些目录内新建：" + "、".join(cfg.manage.roots))
            return
        try:
            drive = await self._drive_client(cfg)
            parent_fid = await asyncio.to_thread(drive.resolve_path, parent_path)
            siblings = await asyncio.to_thread(drive.list_dir, parent_fid)
            if any(item.name.strip() == name.strip() for item in siblings):
                yield event.plain_result(f"这个目录下已经有 {name} 了。")
                return
            await asyncio.to_thread(drive.mkdir, parent_fid, name)
            self._dirs.pop(umo, None)
            yield event.plain_result(f"已新建 {full_path}，发「目录 {full_path}」看看。")
        except Exception as exc:
            yield event.plain_result(self._drive_error_text(exc))

    @filter.command("清理")
    async def clean_start(self, event: AstrMessageEvent):
        text = (event.message_str or "").strip()
        path_arg = text[len("/清理"):].strip()
        async for result in self._start_clean(event, path_arg):
            yield result

    @filter.regex(r"^(?:清理|扫描)(?:一下)?(?:网盘)?(?:的)?(?:垃圾文件|垃圾|nfo|\.nfo)$")
    async def clean_start_nl(self, event: AstrMessageEvent):
        async for result in self._start_clean(event, ""):
            yield result

    async def _start_clean(self, event, path_arg: str):
        cfg = self._config()
        roots = cfg.manage.roots
        root = self._mods["norm_path"](path_arg) if path_arg else roots[0]
        if not any(self._mods["is_within"](allowed, root) for allowed in roots):
            yield event.plain_result("只能操作这些目录：" + "、".join(roots))
            return
        umo = event.unified_msg_origin
        task = self._clean_tasks.get(umo)
        if task and not task.done():
            yield event.plain_result("上一个清理任务还在跑，等它结束再发起。")
            return
        if not cfg.manage.enabled:
            yield event.plain_result("网盘管理功能已关闭。")
            return
        self._clean[umo] = {"status": "scanning", "root": root, "started_at": time.time()}
        self._clean_tasks[umo] = asyncio.create_task(self._clean_scan(umo, root))
        yield event.plain_result(f"开始扫描 {root}，大目录要 1-3 分钟。扫完我直接推给你，回「取消清理」可中止。")

    async def _clean_scan(self, umo: str, root: str):
        try:
            cfg = self._config()
            client = self._mods["NetdiskClient"](cfg.qas.base_url, cfg.qas.token)
            files, dirs = await asyncio.to_thread(client.walk, root, workers=cfg.manage.scan_workers)
            junk = self._mods["filter_junk"](files)
            limit = cfg.manage.max_files_per_run
            truncated = len(junk) > limit
            junk = junk[:limit]
            stat = self._mods["summarize"](junk)
            self._clean[umo] = {"status": "ready", "root": root, "files": junk, "stat": stat,
                                "dirs": dirs, "scanned_at": time.time()}
            if not stat["count"]:
                message = f"扫描完成：{dirs} 个目录，没发现垃圾文件。"
            else:
                lines = [f"扫描完成：{dirs} 个目录，{stat['count']} 个垃圾文件，共 {self._format_bytes(stat['bytes'])}"]
                lines.extend(f"· {ext} {count}" for ext, count in sorted(stat["by_ext"].items()))
                leaders = []
                for name, count in self._mods["top_dirs"](junk, 3, root):
                    if count < 10:
                        continue
                    short = name if len(name) <= 12 else name[:11] + "…"
                    leaders.append(f"{short}({count})")
                if leaders:
                    lines.append("垃圾最多的：" + "、".join(leaders))
                lines.append("回「确认清理」删除（进夸克回收站，可恢复），10 分钟内有效。")
                if truncated:
                    lines.append(f"（超过单次上限 {limit}，这次只处理前 {limit} 个）")
                message = "\n".join(lines)
            await self._send_clean(umo, message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._clean.pop(umo, None)
            await self._send_clean(umo, f"扫描失败：{exc}")
        finally:
            self._clean_tasks.pop(umo, None)

    def _format_bytes(self, size: int) -> str:
        return self._mods["fmt_size"](size)

    @filter.command("确认清理")
    async def clean_confirm(self, event: AstrMessageEvent):
        umo = event.unified_msg_origin
        state = self._clean.get(umo)
        cfg = self._config()
        if not state or state.get("status") != "ready" or time.time() - state["scanned_at"] > cfg.manage.state_ttl_seconds:
            self._clean.pop(umo, None)
            yield event.plain_result("没有待清理的扫描结果，先发「清理网盘垃圾」。")
            return
        state["status"] = "deleting"
        task = asyncio.create_task(self._clean_delete(umo))
        self._clean_tasks[umo] = task
        yield event.plain_result(f"开始删除 {state['stat']['count']} 个文件，预计 1-3 分钟，删完推给你。")

    async def _clean_delete(self, umo: str):
        from concurrent.futures import ThreadPoolExecutor, as_completed
        state = self._clean.get(umo)
        if not state:
            return
        cfg = self._config()
        client = self._mods["NetdiskClient"](cfg.qas.base_url, cfg.qas.token)
        root, files = state["root"], state["files"]
        ok = fail = bytes_freed = 0
        errors = []

        def delete_one(entry):
            if entry.is_dir or not self._mods["is_within"](root, entry.path):
                return "error", entry, "安全校验失败"
            try:
                client.delete(entry.path)
                return "ok", entry, ""
            except self._mods["NetdiskError"] as exc:
                return ("missing" if exc.not_found else "error"), entry, str(exc)
            except Exception as exc:
                return "error", entry, str(exc)

        try:
            def delete_batch():
                results = []
                with ThreadPoolExecutor(max_workers=cfg.manage.delete_workers) as pool:
                    futures = [pool.submit(delete_one, entry) for entry in files]
                    for future in as_completed(futures):
                        results.append(future.result())
                return results

            for status, entry, error in await asyncio.to_thread(delete_batch):
                    if status in ("ok", "missing"):
                        ok += 1
                        bytes_freed += entry.size
                    else:
                        fail += 1
                        if len(errors) < 3:
                            errors.append(error)
                    self._manage_log(ts=int(time.time()), action="delete", root=root, path=entry.path,
                                     ok=status in ("ok", "missing"), error=error)
            message = f"清理完成：成功 {ok} 个，失败 {fail} 个，释放 {self._format_bytes(bytes_freed)}"
            if errors:
                message += "\n失败原因：" + "；".join(errors)
            message += "\n（已进夸克回收站，30 天内可恢复）"
            await self._send_clean(umo, message)
        finally:
            self._clean.pop(umo, None)
            self._clean_tasks.pop(umo, None)

    @filter.command("取消清理")
    async def clean_cancel(self, event: AstrMessageEvent):
        umo = event.unified_msg_origin
        task = self._clean_tasks.pop(umo, None)
        if task:
            task.cancel()
            self._clean.pop(umo, None)
            yield event.plain_result("已取消清理任务。")
        elif self._clean.pop(umo, None):
            yield event.plain_result("已清空扫描结果。")
        else:
            yield event.plain_result("当前没有清理任务或扫描结果。")

    @filter.regex(r"^(?:清空|删除|格式化)(?:整个|全部|所有)?(?:网盘|云盘|目录|文件)(?:的)?(?:所有)?(?:文件)?$")
    async def clean_dangerous(self, event: AstrMessageEvent):
        yield event.plain_result("只能删 .nfo/.txt/.url/.htm/Thumbs.db 这类垃圾文件，不提供整目录删除。")

    async def terminate(self):
        logger.warning("网盘管理：插件重载会中断正在跑的清理任务")
        for task in self._clean_tasks.values():
            task.cancel()
        self._clean_tasks.clear()
        self._clean.clear()
        for task in self._op_tasks.values():
            task.cancel()
        self._op_tasks.clear()
        for task in self._organize_tasks.values():
            task.cancel()
        self._organize_tasks.clear()
        self._organize.clear()

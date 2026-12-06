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
                "parse_page_command": paging.parse_page_command,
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
        state = self._pending.get(origin)
        if not state or time.time() - state["created"] > 600:
            return
        command = self._mods["parse_page_command"](event.get_message_str())
        if command is None:
            return
        direction, value = command
        current = state["page"]
        pages = self._mods["total_pages"](len(state["entries"]))
        if direction == "next":
            target = current + value
        elif direction == "prev":
            target = current - value
        else:
            target = value - 1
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
            image = await self._render_page(
                state["entries"], target, state["poster"], state["info"],
                state["total_found"], state["matched"], state["total_alive"], state["total_dead"],
            )
            if image:
                yield event.image_result(image)
                yield event.plain_result(f"第 {target + 1}/{pages} 页 · 共 {len(state['entries'])} 条")
            else:
                yield event.plain_result(self._page_fallback(
                    state["entries"], target, pages, state["total_found"], state["matched"],
                    state["total_alive"], state["total_dead"], state["unknown"], state["filtered"],
                ))
        except Exception:
            logger.exception("翻页卡片渲染失败，退回文字列表")
            yield event.plain_result(self._page_fallback(
                state["entries"], target, pages, state["total_found"], state["matched"],
                state["total_alive"], state["total_dead"], state["unknown"], state["filtered"],
            ))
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

    @staticmethod
    def _format_bytes(size: int) -> str:
        if size >= 1024 ** 3:
            return f"{size / 1024**3:.1f} GB"
        if size >= 1024 ** 2:
            return f"{size / 1024**2:.1f} MB"
        return f"{size / 1024:.1f} KB"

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

from __future__ import annotations

import sys
import importlib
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
        if (self.root / "config.json").is_file() and (self.root / "csw" / "__init__.py").is_file():
            if str(self.root) not in sys.path:
                sys.path.insert(0, str(self.root))
            qas = importlib.import_module("csw.qas")
            cloudsaver = importlib.import_module("csw.cloudsaver")
            self._mods = {
                "AppConfig": importlib.import_module("csw.config").AppConfig,
                "QasClient": qas.QasClient,
                "QasError": qas.QasError,
                "CloudSaverClient": cloudsaver.CloudSaverClient,
                "CloudSaverError": cloudsaver.CloudSaverError,
                "StateStore": importlib.import_module("csw.store").StateStore,
                "state_lock": importlib.import_module("csw.store").state_lock,
                "is_new_resource": importlib.import_module("csw.store").is_new_resource,
                "sanitize_name": importlib.import_module("csw.utils").sanitize_name,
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

    @filter.command("搜索")
    async def search(self, event: AstrMessageEvent):
        keyword = (event.message_str or "").strip()[len("/搜索"):].strip()
        if not keyword:
            yield event.plain_result("用法：/搜索 <关键词>")
            return
        try:
            config = self._config()
            watch = next((item for item in config.watch.items if item.keyword == keyword), None)
            source = watch.source if watch else "qas"
            if source == "cloudsaver":
                if not config.cloudsaver.enabled:
                    yield event.plain_result("CloudSaver 搜索源未启用，请在 config.json 中设置 cloudsaver.enabled=true。")
                    return
                client = self._mods["CloudSaverClient"](config.cloudsaver.base_url, config.cloudsaver.username, config.cloudsaver.password)
                results = client.search(keyword)
            else:
                client = self._mods["QasClient"](config.qas.base_url, config.qas.token)
                results = client.suggestions(keyword)
            results = [item for item in results if self._mods["extract_uid"](item.url).startswith("quark:")]
            if config.filter.require_title_match:
                results = [item for item in results if keyword.lower() in (item.title or "").lower()]
            if config.filter.max_age_days > 0:
                cutoff = (date.today() - timedelta(days=config.filter.max_age_days)).strftime("%Y-%m-%d")
                results = [item for item in results if not item.published or item.published[:10] >= cutoff]
            unique = {}
            for item in results:
                if item.uid and item.uid not in unique:
                    unique[item.uid] = item
            results = list(unique.values())
            results.sort(key=lambda item: item.published or "", reverse=True)
            if not results:
                yield event.plain_result(f"没有找到“{keyword}”的匹配资源。")
                return
            lines = [f"“{keyword}”找到 {len(results)} 条，显示前 8 条（来源：{source}）："]
            for index, item in enumerate(results[:8], 1):
                lines.append(f"{index}. {item.title or '未命名'}\n{item.url}")
            lines.append("复制链接后用 /保存 <分享链接> [任务名] 保存到 qas。")
            yield event.plain_result("\n".join(lines))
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
            already_exists = False
            with self._mods["state_lock"](store_path, timeout=30):
                if name in {task.get("taskname") or "" for task in qas.list_tasks()}:
                    already_exists = True
                else:
                    savepath = f"{config.watch.items[0].save_path.rstrip('/')}/{name}" if config.watch.items and config.watch.items[0].save_path else f"/{name}"
                    qas.add_task(taskname=name, shareurl=url, savepath=savepath,
                        enddate=(date.today() + timedelta(days=config.watch.task_enddate_days)).strftime("%Y-%m-%d") if config.watch.task_enddate_days > 0 else None)
            if already_exists:
                yield event.plain_result(f"qas 中已存在任务“{name}”，未重复创建。")
                return
            try:
                qas.run_now()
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

    async def terminate(self):
        return

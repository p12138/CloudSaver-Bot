#!/usr/bin/env python3
"""CloudSaver-Bot / watcher

职责只有一个：定时搜索关键词，发现「没见过的新分享链接」，就把它变成一条
quark-auto-save 追更任务，并推一条微信通知。

为什么不用 CloudSaver 的「自定义推送」：
实测它在本环境下从未触发（日志为空），而且它只会机械地为每次转存建任务，
做不到 B 形态（每集一个新链接）需要的去重与配额控制。这些逻辑放在这里更可控。

典型用法：
    python watcher.py --dry-run      # 只看会发生什么，不写任何东西
    python watcher.py                # 首次运行会自动建立基线，不建任务
    python watcher.py --force        # 跳过基线保护，立即建任务
    python watcher.py --list         # 查看快照统计
    python watcher.py --keyword 赘婿  # 只跑某一个关键词
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from csw.config import AppConfig, FilterConfig, WatchItem
from csw.follow import follow_share
from csw.models import ResourceItem
from csw.notify import AstrBotNotifier, NotifyError
from csw.runtime import build_mods
from csw.search_service import SearchError
from csw.store import StateStore, is_new_resource, state_lock
from csw.utils import sanitize_name, today_str

logger = logging.getLogger("watcher")


def _qas_classes():
    """engine=qas 时才导入，避免 quark 模式下被 qas 依赖拖住。"""
    from csw.qas import QasClient, QasError
    return QasClient, QasError


# ---------------------------------------------------------------- 日志


def setup_logging(verbose: bool) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%H:%M:%S"))
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    root.addHandler(handler)


# ---------------------------------------------------------------- 搜索


def search(watch: WatchItem, service) -> list[ResourceItem]:
    source = None if watch.source in ("", "auto") else watch.source
    return service.search(watch.keyword, source)


def dedupe(items: list[ResourceItem]) -> list[ResourceItem]:
    """同一批结果里可能有重复链接，按 uid 去重。"""
    seen: set[str] = set()
    out: list[ResourceItem] = []
    for item in items:
        if not item.uid or item.uid in seen:
            continue
        seen.add(item.uid)
        out.append(item)
    return out


def filter_relevant(
    items: list[ResourceItem], keyword: str, fcfg: FilterConfig
) -> list[ResourceItem]:
    """按标题相关性与发布时间过滤。

    聚合源是泛匹配：搜「赘婿」会带出上千条无关影视资源。只认标题里真的
    含有这个词的条目，能把结果压到十分之一以下。
    """
    keyword_lower = keyword.lower()
    cutoff = ""
    if fcfg.max_age_days > 0:
        cutoff = (date.today() - timedelta(days=fcfg.max_age_days)).strftime("%Y-%m-%d")

    out: list[ResourceItem] = []
    for item in items:
        if fcfg.require_title_match and keyword_lower not in (item.title or "").lower():
            continue
        # published 形如 2026-12-05 16:19:34；为空则不过滤，避免误杀
        if cutoff and item.published and item.published[:10] < cutoff:
            continue
        out.append(item)
    return out


def dedupe_by_title(items: list[ResourceItem]) -> list[ResourceItem]:
    """同一个标题只保留发布时间最新的一条。

    实测同一部剧会被几十个频道重复收录成上百个不同链接（pwd_id 各不相同），
    只按链接去重等于没去重，建任务时会瞬间灌满 qas。
    """
    best: dict[str, ResourceItem] = {}
    for item in items:
        key = re.sub(r"\s+", "", item.title or "") or item.uid
        current = best.get(key)
        if current is None or (item.published or "") > (current.published or ""):
            best[key] = item
    return list(best.values())


def sort_by_published(items: list[ResourceItem]) -> list[ResourceItem]:
    """按发布时间倒序。时间是 'YYYY-MM-DD HH:MM:SS' 字符串，可直接比较。"""
    return sorted(items, key=lambda it: it.published or "", reverse=True)


# ---------------------------------------------------------------- 主流程


def build_savepath(base: str, name: str) -> str:
    base = (base or "").rstrip("/")
    return f"{base}/{name}" if base else f"/{name}"


def compute_enddate(days: int) -> str | None:
    """给任务设一个到期日，避免任务无限累积。0 表示不设。"""
    if days <= 0:
        return None
    return (date.today() + timedelta(days=days)).strftime("%Y-%m-%d")


def save_one(cfg, mods, watch, item, qas=None, saver=None) -> tuple[str, str]:
    """把一条分享变成转存。返回 (status, note)，status 为 created/failed/skipped。"""
    engine = (getattr(cfg, "save", None) and cfg.save.engine) or "quark"
    taskname = sanitize_name(item.title or f"{watch.keyword}-{item.uid[-8:]}")
    if engine == "quark":
        if saver is None:
            cookie = mods["quark_cookie"](cfg, mods)
            if not cookie:
                return "failed", "没有夸克 cookie"
            saver = mods["QuarkSaver"](cookie)
        try:
            result = saver.save(
                item.url,
                watch.save_path,
                taskname,
                max_wait=cfg.save.max_wait,
                batch_size=cfg.save.batch_size,
                max_depth=cfg.save.max_depth,
            )
            if result.added or result.pending:
                return "created", result.summary()
            return "skipped", "已存在，无新增"
        except Exception as exc:
            logger.exception("夸克转存失败：%s", exc)
            return "failed", str(exc)[:200]

    if qas is None:
        QasClient, _ = _qas_classes()
        qas = QasClient(cfg.qas.base_url, cfg.qas.token)
    _, QasError = _qas_classes()
    try:
        existing = {t.get("taskname") or "" for t in qas.list_tasks()}
        if taskname in existing:
            return "skipped", "已存在同名任务"
        savepath = build_savepath(watch.save_path, taskname)
        qas.add_task(
            taskname=taskname,
            shareurl=item.url,
            savepath=savepath,
            enddate=compute_enddate(cfg.watch.task_enddate_days),
        )
        return "created", savepath
    except QasError as exc:
        logger.exception("qas 转存失败：%s", exc)
        return "failed", str(exc)[:200]


def run(args: argparse.Namespace) -> int:
    cfg = AppConfig.load(args.config)
    for key, value in cfg.masked().items():
        logger.debug("%s: %s", key, value)

    engine = (getattr(cfg, "save", None) and cfg.save.engine) or "quark"
    qas = None
    if engine == "qas":
        if not cfg.qas.base_url or not cfg.qas.token:
            logger.error("qas 未配置 base_url 或 token，无法继续")
            return 2
        QasClient, _ = _qas_classes()
        qas = QasClient(cfg.qas.base_url, cfg.qas.token)

    mods = build_mods(Path(__file__).resolve().parent)
    service = mods["SearchService"](cfg, mods)

    notifier = None
    if cfg.notify.enabled:
        try:
            notifier = AstrBotNotifier(
                cfg.notify.base_url, cfg.notify.api_key, cfg.notify.umo
            )
        except ValueError as exc:
            logger.warning("通知客户端初始化失败：%s", exc)

    state_path = Path(cfg.watch.state_file)
    if not state_path.is_absolute():
        state_path = Path(args.config).resolve().parent / state_path
    store = StateStore(state_path)

    def persist() -> None:
        """dry-run 时绝不落盘。"""
        if not args.dry_run:
            store.save()

    if args.list:
        print(f"状态文件: {cfg.watch.state_file}")
        if not store.data.get("keywords"):
            print("（还没有任何快照记录）")
        for keyword, bucket in store.data.get("keywords", {}).items():
            stat = store.stats(keyword)
            print(
                f"  {keyword}: 共 {stat['total']} 条 "
                f"(已建 {stat['created']} / 基线 {stat['baseline']} / "
                f"待建 {stat['pending']} / 失败 {stat['failed']}) "
                f"上次 {stat['last_run']}"
            )
        return 0

    targets = [
        it for it in cfg.watch.items if it.enabled and (not args.keyword or it.keyword == args.keyword)
    ]
    if not targets:
        logger.error("没有可运行的监听项（检查 config.json 的 watch.items）")
        return 2

    created: list[ResourceItem] = []
    failures = 0
    baselines = 0

    for watch in targets:
        if getattr(watch, "mode", "keyword") == "share":
            logger.info("=== 分享追更：%s ===", watch.keyword)
            status, note = follow_share(cfg, mods, watch)
            if status == "failed":
                logger.error("分享追更失败（%s）：%s", watch.keyword, note)
                failures += 1
            elif status == "created":
                logger.info("已转存：%s -> %s", watch.keyword, note)
                created.append(ResourceItem(
                    uid=f"share:{watch.keyword}",
                    url=watch.share_url,
                    title=watch.keyword,
                    source="share",
                ))
            else:
                logger.info("跳过：%s（%s）", watch.keyword, note)
            if not args.dry_run:
                store.touch(watch.keyword)
                persist()
            continue

        logger.info("=== 扫描关键词：%s (源=%s) ===", watch.keyword, watch.source)

        try:
            raw_items = search(watch, service)
        except SearchError as exc:
            logger.error("搜索失败：%s", exc)
            failures += 1
            continue

        found = filter_relevant(dedupe(raw_items), watch.keyword, cfg.filter)
        if cfg.filter.dedupe_by_title:
            found = dedupe_by_title(found)
        logger.info("搜索原始 %d 条 -> 相关且去重后 %d 条", len(raw_items), len(found))

        if args.dry_run:
            snapshot = StateStore(state_path)
        else:
            lock = state_lock(state_path)
            lock.__enter__()
            store = StateStore(state_path)
            snapshot = store
        is_first_run = snapshot.is_new_keyword(watch.keyword)
        baseline_mode = is_first_run and not args.force

        fresh = [it for it in found if is_new_resource(snapshot, watch.keyword, it.uid, it.title, it.url)]

        # 之前因配额或失败没建成的，优先补上
        for uid, entry in snapshot.pending(watch.keyword):
            if not entry.get("url"):
                continue
            fresh.append(
                ResourceItem(
                    uid=uid,
                    url=entry["url"],
                    title=entry.get("title") or "",
                    published="9999-12-31",
                )
            )

        fresh = sort_by_published(dedupe(fresh))
        logger.info(
            "搜索到 %d 条，其中新增/待补 %d 条%s",
            len(found),
            len(fresh),
            "（首次运行：本次只建基线，不建任务）" if baseline_mode else "",
        )

        if not fresh:
            if not args.dry_run:
                store.touch(watch.keyword)
                persist()
                lock.__exit__(None, None, None)
            continue

        if baseline_mode:
            for item in fresh:
                if not args.dry_run:
                    store.mark(
                    watch.keyword,
                    item.uid,
                    title=item.title,
                    url=item.url,
                    status="baseline",
                    note="首次运行基线",
                )
                baselines += 1
            if not args.dry_run:
                store.touch(watch.keyword)
                persist()
                lock.__exit__(None, None, None)
            continue

        quota = watch.max_new_per_run
        todo, rest = fresh[:quota], fresh[quota:]

        for item in todo:
            taskname = sanitize_name(item.title or f"{watch.keyword}-{item.uid[-8:]}")
            savepath = build_savepath(watch.save_path, taskname)
            if args.dry_run:
                logger.info("[dry-run] 将转存：%s | %s | %s", taskname, item.url, savepath)
                created.append(item)
                continue
            status, note = save_one(cfg, mods, watch, item, qas=qas)
            if status == "failed":
                logger.error("转存失败（%s）：%s", taskname, note)
                store.mark(watch.keyword, item.uid, title=item.title, url=item.url,
                           status="failed", note=note)
                failures += 1
                continue
            if status == "skipped":
                logger.info("跳过：%s（%s）", taskname, note)
            else:
                logger.info("已转存：%s -> %s", taskname, note)
            store.mark(watch.keyword, item.uid, title=item.title, url=item.url,
                       status="created", taskname=taskname, note=note)
            if status == "created":
                created.append(item)

        for item in rest:
            if not args.dry_run:
                store.mark(
                watch.keyword,
                item.uid,
                title=item.title,
                url=item.url,
                status="pending",
                note="超出本轮配额，下次继续",
            )

        if not args.dry_run:
            store.touch(watch.keyword)
            persist()
            lock.__exit__(None, None, None)

    persist()

    # ---------- 汇总与通知 ----------

    logger.info(
        "本轮结果：新建 %d 条转存，基线 %d 条，失败 %d 次", len(created), baselines, failures
    )

    if created and notifier and not args.dry_run:
        lines = [f"[CloudSaver-Bot] {today_str()} 追更扫描"]
        lines.append(f"新增转存 {len(created)} 条：")
        for item in created[:10]:
            lines.append(f"- {item.title or item.uid}")
            lines.append(f"  {item.url}")
        if len(created) > 10:
            lines.append(f"...另有 {len(created) - 10} 个")
        text = "\n".join(lines)
        try:
            notifier.send(text)
            logger.info("通知已推送")
        except NotifyError as exc:
            logger.error("通知推送失败：%s", exc)
            failures += 1
    elif created and args.dry_run:
        logger.info("[dry-run] 跳过通知推送")

    return 1 if failures else 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="搜索资源并为 quark-auto-save 建追更任务")
    parser.add_argument("--config", default="config.json", help="配置文件路径")
    parser.add_argument("--dry-run", action="store_true", help="只打印，不建任务、不推通知")
    parser.add_argument("--force", action="store_true", help="跳过首次运行的基线保护，直接建任务")
    parser.add_argument("--keyword", default="", help="只处理指定关键词")
    parser.add_argument("--list", action="store_true", help="查看快照统计后退出")
    parser.add_argument("--verbose", "-v", action="store_true", help="打印调试日志")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    setup_logging(args.verbose)
    try:
        return run(args)
    except KeyboardInterrupt:
        logger.warning("已中断")
        return 130
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，避免 cron 里静默失败
        logger.exception("未预期错误：%s", exc)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

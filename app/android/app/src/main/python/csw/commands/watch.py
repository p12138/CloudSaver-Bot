"""Read-only watch configuration and snapshot status commands."""

from __future__ import annotations

import logging

from csw.router import Reply, cmd

log = logging.getLogger(__name__)


def register_watch(router) -> None:
    async def follow_list(text, match, ctx, rt):
        try:
            config = rt.config_provider()
            items = config.watch.items
            if not items:
                return Reply.text("config.json 的 watch.items 中没有监听关键词。")
            lines = ["配置的监听关键词："]
            for item in items:
                state = "启用" if item.enabled else "停用"
                lines.append(f"- {item.keyword}（{state}，保存到 {item.save_path or '/'}）")
            return Reply.text("\n".join(lines))
        except Exception as exc:
            log.exception("读取追更列表失败")
            return Reply.text(f"读取追更列表失败：{exc}")

    async def follow_status(text, match, ctx, rt):
        try:
            config = rt.config_provider()
            store_path = rt.mods["store_path_provider"](config)
            try:
                with rt.mods["state_lock"](store_path, timeout=3):
                    store = rt.mods["StateStore"](store_path)
                    keywords = list(dict.fromkeys(
                        [item.keyword for item in config.watch.items]
                        + list(store.data.get("keywords", {}).keys())
                    ))
                    if not keywords:
                        return Reply.text("暂无监听关键词或快照记录。")
                    lines = ["追更快照状态："]
                    for keyword in keywords:
                        stats = store.stats(keyword)
                        lines.append(
                            f"- {keyword}：基线 {stats['baseline']}，已建 {stats['created']}，"
                            f"待建 {stats['pending']}，失败 {stats['failed']}（上次运行：{stats['last_run']}）"
                        )
                    return Reply.text("\n".join(lines))
            except TimeoutError:
                return Reply.text("快照正被占用，请稍后再试")
        except Exception as exc:
            log.exception("读取追更状态失败")
            return Reply.text(f"读取追更状态失败：{exc}")

    router.register("follow_list", cmd("追更列表"), follow_list)
    router.register("follow_status", cmd("追更状态"), follow_status)

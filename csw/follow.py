"""分享链接追更：盯住一个夸克分享，只转存里面新增的文件。

对应 qas 的 tasklist 语义，但执行完全走 csw 自己的 QuarkSaver，
不依赖任何外部服务。QuarkSaver.save 内部用 _diff 做增量，
所以同一个链接反复调用只会转存新增的那部分。
"""

from __future__ import annotations

import logging

from .utils import sanitize_name

logger = logging.getLogger(__name__)


def follow_share(cfg, mods, watch, saver=None) -> tuple[str, str]:
    """按分享链接追更一次，返回 (status, note)。

    status 取值：created（有新增并已转存）/ skipped（已是最新）/ failed。
    """
    url = str(getattr(watch, "share_url", "") or "").strip()
    if not url:
        return "failed", "分享链接为空"

    if saver is None:
        cookie = mods["quark_cookie"](cfg, mods)
        if not cookie:
            return "failed", "没有夸克 cookie"
        saver = mods["QuarkSaver"](cookie)

    taskname = sanitize_name(watch.keyword) or "未命名追更"
    try:
        result = saver.save(
            url,
            watch.save_path or "/",
            taskname,
            max_wait=cfg.save.max_wait,
            batch_size=cfg.save.batch_size,
            max_depth=cfg.save.max_depth,
        )
    except Exception as exc:  # noqa: BLE001 - 单条失败不该中断整轮
        logger.exception("分享追更失败：%s", exc)
        return "failed", str(exc)[:200]

    if result.added or result.pending:
        return "created", result.summary()
    return "skipped", "已是最新，无新增文件"

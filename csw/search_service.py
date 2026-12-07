"""Search source assembly and aggregation."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)
_NO_SOURCES = "没有可用的搜索源，请在 config.json 的 search.sources 配置 pansou 或 cloudsaver"
_VALID_SOURCES = ("pansou", "cloudsaver", "qas")


class SearchError(RuntimeError):
    pass


def build_sources(config, mods) -> dict[str, object]:
    sources: dict[str, object] = {}
    search = getattr(config, "search", None)
    if search and search.pansou_base_url:
        sources["pansou"] = mods["PanSouClient"](
            search.pansou_base_url, timeout=search.pansou_timeout
        )
    cloudsaver_config = getattr(config, "cloudsaver", None)
    if cloudsaver_config and cloudsaver_config.enabled and cloudsaver_config.base_url:
        sources["cloudsaver"] = mods["CloudSaverClient"](
            cloudsaver_config.base_url, cloudsaver_config.username,
            cloudsaver_config.password,
        )
    qas_config = getattr(config, "qas", None)
    if qas_config and qas_config.base_url and qas_config.token:
        sources["qas"] = mods["QasClient"](qas_config.base_url, qas_config.token)
    return sources


def quark_cookie(config, mods) -> str:
    search = getattr(config, "search", None)
    cookie = getattr(search, "quark_cookie", "") if search else ""
    if cookie:
        return cookie
    qas_config = getattr(config, "qas", None)
    if qas_config and qas_config.base_url and qas_config.token:
        return mods["QasClient"](qas_config.base_url, qas_config.token).quark_cookie()
    return ""


class SearchService:
    def __init__(self, config, mods) -> None:
        self.config = config
        self.mods = mods
        self.sources = build_sources(config, mods)

    def search(self, keyword: str, source: str | None = None):
        requested = getattr(getattr(self.config, "search", None), "sources", ["pansou"])
        names = list(requested or []) if source in (None, "auto") else [source]
        names = list(dict.fromkeys(name for name in names if name in _VALID_SOURCES))
        if not names:
            raise SearchError(_NO_SOURCES)

        missing = [name for name in names if name not in self.sources]
        available = [name for name in names if name in self.sources]
        errors: dict[str, str] = {name: "未配置" for name in missing}

        def run(name):
            client = self.sources[name]
            if name == "pansou":
                search_config = getattr(self.config, "search", None)
                return client.search(keyword, refresh=getattr(search_config, "pansou_refresh", False))
            if name == "qas":
                return client.suggestions(keyword)
            return client.search(keyword)

        results = []
        if len(available) == 1:
            try:
                results.extend(run(available[0]) or [])
            except Exception as exc:  # noqa: BLE001
                errors[available[0]] = str(exc)[:60]
                logger.warning("搜索源 %s 失败: %s", available[0], exc)
        elif available:
            with ThreadPoolExecutor(max_workers=min(4, len(available))) as pool:
                futures = {pool.submit(run, name): name for name in available}
                for future, name in ((future, futures[future]) for future in futures):
                    try:
                        results.extend(future.result() or [])
                    except Exception as exc:  # noqa: BLE001
                        errors[name] = str(exc)[:60]
                        logger.warning("搜索源 %s 失败: %s", name, exc)
        if not available:
            raise SearchError(_NO_SOURCES)
        if len(errors) == len(names):
            raise SearchError("搜索服务不可用：" + "、".join(f"{n}({errors[n]})" for n in names))

        results.sort(key=lambda item: (bool(item.published), item.published or ""), reverse=True)
        seen: set[str] = set()
        merged = []
        for item in results:
            if item.uid in seen:
                continue
            seen.add(item.uid)
            merged.append(item)
        return merged

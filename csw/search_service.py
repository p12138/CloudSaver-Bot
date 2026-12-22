"""Search source assembly and aggregation."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)
_NO_SOURCES = "没有可用的搜索源：内置搜索可能被关闭，或 config.json 的 search.sources 未配置 pansou / external:*"
_VALID_SOURCES = ("pansou", "cloudsaver", "builtin")


class SearchError(RuntimeError):
    pass


def build_sources(config, mods) -> dict[str, object]:
    sources: dict[str, object] = {}
    search = getattr(config, "search", None)
    # 内置搜索免配置、默认开；PanSou 等外部源挂掉后由它兜底
    if not search or getattr(search, "builtin_enabled", True):
        try:
            sources["builtin"] = mods["BuiltinSearchClient"](
                timeout=getattr(search, "pansou_timeout", 20)
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("内置搜索源注册失败：%s", exc)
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
    # 自定义资源站：注册为 ext:<name>，参与统一搜索/排序/探测
    for idx, src in enumerate(getattr(search, "external_sources", []) or []):
        if not isinstance(src, dict) or not src.get("enabled", True):
            continue
        name = str(src.get("name") or f"站点{idx + 1}").strip()
        tpl = str(src.get("url_template") or "").strip()
        if not tpl or "{keyword}" not in tpl:
            continue
        try:
            sources[f"ext:{name}"] = mods["GenericSourceClient"](
                name, tpl, timeout=getattr(search, "pansou_timeout", 15)
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("资源站 %s 注册失败：%s", name, exc)
    return sources


def quark_cookie(config, mods) -> str:
    search = getattr(config, "search", None)
    cookie = getattr(search, "quark_cookie", "") if search else ""
    return cookie or ""


class SearchService:
    def __init__(self, config, mods) -> None:
        self.config = config
        self.mods = mods
        self.sources = build_sources(config, mods)

    def search(self, keyword: str, source: str | None = None):
        search_cfg = getattr(self.config, "search", None)
        requested = getattr(search_cfg, "sources", ["pansou"])
        names = list(requested or []) if source in (None, "auto") else [source]
        # 内置搜索默认兜底：仅在 sources 未显式指定具体来源时参与。
        # 显式配置 sources=["pansou"] 代表用户只要该来源，避免混入未请求的搜索结果。
        if (source in (None, "auto") and not requested and "builtin" in self.sources
                and getattr(search_cfg, "builtin_enabled", True)
                and "builtin" not in names):
            names.append("builtin")
        # PanSou 兜底：地址已配置且源已注册，但老配置 sources 只写了 builtin 时自动补上，
        # 避免"注册了却不参与搜索"（朋友手机场景）。显式指定 source 时不干预。
        if (source in (None, "auto") and "pansou" in self.sources
                and "pansou" not in names):
            names.append("pansou")
        # 并入已启用的自定义资源站
        names += [n for n in self.sources if n.startswith("ext:")]
        names = list(dict.fromkeys(
            name for name in names
            if name in _VALID_SOURCES or name.startswith("ext:")
        ))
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
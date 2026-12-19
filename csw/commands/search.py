"""Read-only search commands and their complete result rendering pipeline."""

from __future__ import annotations

import asyncio
import logging
import re
import time

from csw.router import Part, Reply, cmd, regex

log = logging.getLogger(__name__)
_NATURAL = r"^(?:我想看|我要看|想看|找一下|帮我找|搜一下|有没有)\s*(.{1,40})$"


def reply_style(config) -> str:
    """text：文字列表 + 海报图；card：一图流卡片墙。配置缺失时按 text。"""
    search = getattr(config, "search", None)
    style = getattr(search, "reply_style", "text") or "text"
    return style if style in ("text", "card") else "text"


def _match_value(text: str, command: str) -> str:
    value = text.strip()
    if value.startswith("/"):
        value = value[1:]
    if value.startswith(command):
        return value[len(command):].strip()
    return ""


def register_search(router) -> None:
    async def natural(text, match, ctx, rt):
        keyword = re.sub(r"(?:的资源|电视剧|电影|的剧|的|吧|呢|啊)+$", "", match.group(1)).strip()
        if not keyword:
            return Reply.text("想看什么？直接说片名就行，比如「我想看流浪地球」")
        try:
            return await _do_search(rt, keyword, ctx)
        except Exception as exc:
            log.exception("自然语言搜索失败")
            return Reply.text(f"搜索失败：{exc}")

    async def search_command(text, match, ctx, rt):
        keyword = _match_value(text, "搜索")
        if not keyword:
            return Reply.text("用法：/搜索 <关键词>")
        try:
            return await _do_search(rt, keyword, ctx)
        except Exception as exc:
            log.exception("搜索指令发生异常")
            return Reply.text(f"搜索失败：{exc}")

    router.register("natural_search", regex(_NATURAL), natural)
    router.register("search", cmd("搜索"), search_command)


async def search_items(mods, config, keyword: str) -> dict:
    """Shared search pipeline: movie metadata plus ranked, probed share results."""
    douban = mods["DoubanClient"]()
    dlist = await asyncio.to_thread(douban.search, keyword, limit=3)
    exact = [item for item in dlist if item.get("title") == keyword]
    main_movie = (exact or dlist or [None])[0]
    detail = (
        await asyncio.to_thread(douban.detail, main_movie["id"])
        if main_movie and main_movie.get("id")
        else None
    )
    service = mods["SearchService"](config, mods)
    results = await asyncio.to_thread(service.search, keyword)
    results = [item for item in results if mods["extract_uid"](item.url).startswith("quark:")]
    if config.filter.require_title_match:
        results = [item for item in results if keyword.lower() in (item.title or "").lower()]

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
    ranked = mods["rank_items"](results, cores, year, limit=60)
    if not ranked:
        return {
            "keyword": keyword, "movie": None, "poster_url": "", "info": f"「{keyword}」搜索结果",
            "results": [], "total_found": total_found, "total_alive": 0, "total_dead": 0,
            "unknown": 0, "matched": 0, "filtered": total_found,
        }

    score_title = mods["score_title"]
    best_score = score_title(ranked[0].title or "", cores, year) or 0
    same_tier = [item for item in ranked if (score_title(item.title or "", cores, year) or 0) >= best_score - 70][:60]
    pairs = await _probe_shares(mods, config, same_tier)
    pairs = mods["merge_pairs"](pairs)
    alive = [pair for pair in pairs if pair[1].alive is not False]
    total_alive = sum(pair[1].alive is True for pair in pairs)
    total_dead = sum(pair[1].alive is False for pair in pairs)
    unknown = len(pairs) - total_alive - total_dead
    matched = len(pairs)
    filtered = total_found - matched
    chosen = alive or pairs
    results_out = []
    for idx, (item, info) in enumerate(chosen, 1):
        clean = mods["display_title"](item.title or "")
        results_out.append({
            "index": idx,
            "source": item.source or "",
            "title": mods["short_title"](clean) or "未命名资源",
            "url": item.url,
            "tags": mods["resolve_tags"](clean, info.hint_text(), info.size, info.files),
            "size": mods["format_size"](info.size) or "未知",
            "meta": mods["card_meta"](info.size, mods["episode_count"](clean), info.files),
            "note": mods["card_note"](info.size, mods["episode_count"](clean), info.files, item.published or ""),
            "dead": info.alive is False,
        })

    movie = detail or main_movie or {}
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

    return {
        "keyword": keyword,
        "movie": {
            "title": movie.get("title") or keyword,
            "year": movie.get("year") or "",
            "rate": movie.get("rate") or "",
            "types": movie.get("types") or [],
            "img": movie.get("img") or "",
        },
        "poster_url": (detail or {}).get("img") or (main_movie or {}).get("img") or "",
        "info": info,
        "results": results_out,
        "total_found": total_found,
        "total_alive": total_alive,
        "total_dead": total_dead,
        "unknown": unknown,
        "matched": matched,
        "filtered": filtered,
    }


async def _do_search(rt, keyword: str, ctx) -> Reply:
    mods = rt.mods
    config = rt.config_provider()
    data = await search_items(mods, config, keyword)
    entries = [{
        "title": item["title"], "url": item["url"], "tags": item["tags"],
        "size": item["size"], "meta": item["meta"], "note": item["note"], "dead": item["dead"],
    } for item in data["results"]]
    total_found = data["total_found"]
    total_alive = data["total_alive"]
    total_dead = data["total_dead"]
    unknown = data["unknown"]
    matched = data["matched"]
    filtered = data["filtered"]
    info = data["info"]
    if not entries:
        return Reply.text(f"没有找到「{keyword}」的可转存资源，换个片名或稍后再试。")

    poster = None
    if data["poster_url"]:
        poster = await asyncio.to_thread(mods["DoubanClient"]().download_poster, data["poster_url"])
        if not poster:
            log.warning("海报下载失败，本次仅发送文字列表：%s", data["poster_url"])
    pages = mods["total_pages"](len(entries))
    rt.state(ctx)["pending"] = {
        "keyword": keyword, "poster": poster, "info": info, "entries": entries, "page": 0,
        "total_found": total_found, "total_alive": total_alive, "total_dead": total_dead,
        "unknown": unknown, "matched": matched, "filtered": filtered,
        "probed": data["matched"], "created": time.time(),
    }
    text = _page_fallback(mods, entries, 0, pages, total_found, matched,
                          total_alive, total_dead, unknown, filtered)
    if reply_style(config) == "card":
        try:
            grid = await _render_page(mods, entries, 0, poster, info, total_found, matched, total_alive, total_dead)
        except Exception:
            log.exception("海报墙渲染失败，退回文字列表")
            grid = None
        if grid:
            first_line = _stats_line(0, pages, total_found, matched, total_alive, total_dead, unknown, filtered)
            turn_page = '，回"下一页"翻页' if pages > 1 else ""
            return Reply([Part("image", grid), Part("text", first_line + f'\n回复序号保存{turn_page}，/取消 退出。')])
    return _poster_reply(poster, text)


def _poster_reply(poster, text: str) -> Reply:
    """文字列表为主，海报单独作为一张图发在前面。"""
    if poster:
        return Reply([Part("image", poster), Part("text", text)])
    return Reply.text(text)


async def _probe_shares(mods, config, items):
    """并发探测夸克分享的真实体积；失败时返回「未知」而不是中断整次搜索。"""
    if not items:
        return []
    try:
        cookie = await asyncio.to_thread(mods["quark_cookie"], config, mods)
        probe = mods["QuarkShareProbe"](cookie, timeout=5)
        infos = await asyncio.to_thread(probe.probe_many, [item.url for item in items], workers=14)
    except Exception:
        log.exception("探测夸克分享体积失败，本次仅按标题展示")
        infos = [mods["ShareInfo"]() for _ in items]
    return list(zip(items, infos))


def _cards_for_page(mods, entries, page: int):
    return [mods["Card"](index=index, title=entry["title"], tags=entry["tags"], size=entry["size"],
                         meta=entry["meta"], note=entry["note"], dead=entry["dead"])
            for index, entry in enumerate(mods["page_entries"](entries, page), 1)]


async def _render_page(mods, entries, page: int, poster, header: str, total_found: int,
                       matched: int, total_alive: int, total_dead: int):
    cards = _cards_for_page(mods, entries, page)
    pages = mods["total_pages"](len(entries))
    subheader = f"第 {page + 1}/{pages} 页" if pages > 1 else ""
    stats_note = f"共 {total_found} · 匹配 {matched} · 有效 {total_alive} · 失效 {total_dead}"
    note = stats_note + "\n" + mods["note_for"](page + 1, pages)
    return await asyncio.to_thread(mods["render_sheet"], cards, poster, header, subheader, note)


def _stats_line(page: int, pages: int, total_found: int, matched: int,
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


def _page_fallback(mods, entries, page: int, pages: int, total_found: int, matched: int,
                   total_alive: int, total_dead: int, unknown: int, filtered: int) -> str:
    current = mods["page_entries"](entries, page)
    lines = [_stats_line(page, pages, total_found, matched, total_alive, total_dead, unknown, filtered)]
    for index, entry in enumerate(current, 1):
        lines.append(f"{index}. {entry['title']}  |  {'/'.join(entry['tags'])}  |  {entry['meta']}")
    hint = ""
    if pages > 1:
        hint = '，回"上一页"翻页' if page + 1 >= pages else '，回"下一页"翻页'
    lines.append(f"回复序号保存{hint}，/取消 退出。")
    return "\n".join(lines)

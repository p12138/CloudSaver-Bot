"""搜片候选列表的分页文案与切片规则。"""

import re

PAGE_SIZE = 6
DIR_PAGE_SIZE = 30


def total_pages(count: int) -> int:
    return max(1, (max(0, count) + PAGE_SIZE - 1) // PAGE_SIZE)


def page_entries(entries, page: int) -> list:
    """按 0-based 页码切片，越界时返回空列表。"""
    if page < 0:
        return []
    start = page * PAGE_SIZE
    return list(entries[start:start + PAGE_SIZE])


def parse_page_command(text: str) -> tuple[str, int] | None:
    value = (text or "").strip()
    if value in {"下一页", "下页", "翻页", "继续"}:
        return "next", 1
    if value in {"上一页", "上页"}:
        return "prev", 1
    match = re.fullmatch(r"第\s*(\d{1,2})\s*页", value)
    if match:
        return "abs", int(match.group(1))
    return None


def page_hint(page: int, pages: int) -> str:
    if pages == 1:
        return ""
    if page == 1:
        return f'第 {page}/{pages} 页 · 回"下一页"翻页'
    if page == pages:
        return f'第 {page}/{pages} 页 · 回"上一页"往前翻'
    return f'第 {page}/{pages} 页 · 回"上一页"或"下一页"'


def note_for(page: int, pages: int) -> str:
    hint = page_hint(page, pages)
    return "回复序号保存" + (f"\n{hint}" if hint else "")


def directory_total_pages(count: int) -> int:
    """Return the number of 30-item directory pages (at least one)."""
    return max(1, (max(0, count) + DIR_PAGE_SIZE - 1) // DIR_PAGE_SIZE)


def directory_page_entries(entries, page: int) -> list:
    """Slice directory entries by zero-based page."""
    if page < 0:
        return []
    start = page * DIR_PAGE_SIZE
    return list(entries[start:start + DIR_PAGE_SIZE])

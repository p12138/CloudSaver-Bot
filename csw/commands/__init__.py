"""Command handlers shared by the AstrBot and IM adapters."""

from csw.router import regex
from .search import register_search
from .netdisk import register_cancel, register_netdisk
from .watch import register_watch


def install_readonly(router) -> None:
    # Registration order is intentional: number, paging, natural language, prefixes.
    async def numeric_passthrough(text, match, ctx, rt):
        # P2a keeps the existing numeric save handler in main.py (P2b migrates it).
        return None

    router.register("number", regex(r"^\s*(\d{1,2})\s*$"), numeric_passthrough)
    register_netdisk(router, register_paging_only=True)
    register_search(router)
    register_netdisk(router, register_commands_only=True)
    register_watch(router)
    register_cancel(router)

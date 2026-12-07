"""Command handlers shared by the AstrBot and IM adapters."""

from csw.router import regex
from .search import register_search
from .netdisk import register_cancel, register_netdisk
from .watch import register_watch
from .write import register_write


def install_readonly(router) -> None:
    # Registration order is intentional: number, paging, natural language, prefixes.
    async def numeric_passthrough(text, match, ctx, rt):
        # Preserve passthrough behavior when callers install read-only commands alone.
        return None

    router.register("number", regex(r"^\s*(\d{1,2})\s*$"), numeric_passthrough)
    register_netdisk(router, register_paging_only=True)
    register_search(router)
    register_netdisk(router, register_commands_only=True)
    register_watch(router)
    register_cancel(router)


def install_all(router) -> None:
    install_readonly(router)
    from .cleanup import register_cleanup
    register_cleanup(router)
    register_write(router)
    from .driveflow import register_driveflow
    register_driveflow(router)
    from .cleanflow import register_cleanflow
    register_cleanflow(router)

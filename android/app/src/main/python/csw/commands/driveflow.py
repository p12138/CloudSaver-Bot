"""Shared handlers for netdisk write operations."""

from csw.driveflow import DriveFlow
from csw.router import cmd


def register_driveflow(router):
    if getattr(router, "drive_flow", None) is None:
        DriveFlow(router)

    async def move(text, match, ctx, rt):
        return await rt.drive_flow.prepare(ctx, "move", text)

    async def copy(text, match, ctx, rt):
        return await rt.drive_flow.prepare(ctx, "copy", text)

    async def rename(text, match, ctx, rt):
        return await rt.drive_flow.rename(ctx, text)

    async def op_confirm(text, match, ctx, rt):
        return await rt.drive_flow.confirm(ctx)

    async def op_cancel(text, match, ctx, rt):
        return await rt.drive_flow.cancel(ctx)

    async def organize(text, match, ctx, rt):
        return await rt.drive_flow.organize_preview(ctx)

    async def organize_confirm(text, match, ctx, rt):
        return await rt.drive_flow.organize_confirm(ctx)

    async def organize_cancel(text, match, ctx, rt):
        return await rt.drive_flow.organize_cancel(ctx)

    async def mkdir(text, match, ctx, rt):
        return await rt.drive_flow.mkdir(ctx, text)

    router.register("move", cmd("移动"), move)
    router.register("copy", cmd("复制"), copy)
    router.register("rename", cmd("重命名"), rename)
    router.register("op_confirm", cmd("确认操作"), op_confirm)
    router.register("op_cancel", cmd("取消操作"), op_cancel)
    router.register("organize", cmd("归位"), organize)
    router.register("organize_confirm", cmd("确认归位"), organize_confirm)
    router.register("organize_cancel", cmd("取消归位"), organize_cancel)
    router.register("mkdir", cmd("新建"), mkdir)

import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from csw.commands import install_all
from csw.clean import is_within, norm_path
from csw.driveflow import DriveFlow
from csw.ops import fmt_size, group_files, is_index, match_root, parse_move, parse_rename, pick_indices
from csw.router import Context, Router


class FakeDrive:
    def __init__(self):
        self.dirs = {"root": [], "dst": [], "sub": []}
        self.paths = {"/root": "root", "/root/dst": "dst", "/root/sub": "sub"}
        self.fail_move = False

    def resolve_path(self, path):
        return self.paths[path]

    def list_dir(self, fid):
        return list(self.dirs[fid])

    def stat(self, path):
        return next(item for items in self.dirs.values() for item in items if item.path == path)

    def move(self, fids, target):
        if self.fail_move:
            raise RuntimeError("fake drive failure")
        return "task"

    copy = move

    def rename(self, fid, name):
        return None

    def mkdir(self, parent, name):
        fid = name.lower()
        self.dirs.setdefault(fid, [])
        parent_path = next((path for path, value in self.paths.items() if value == parent), "/root")
        path = norm_path(parent_path + "/" + name)
        self.paths[path] = fid
        self.dirs[parent].append(self.item(fid, name, True, 0, path))
        return fid

    def wait_task(self, task_id, *args):
        return True

    @staticmethod
    def item(fid, name, is_dir, size, path):
        return SimpleNamespace(fid=fid, name=name, is_dir=is_dir, size=size, path=path)


class DriveFlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = "/root"
        self.drive = FakeDrive()
        self.drive.dirs["root"] = [
            self.drive.item("a", "A.mp4", False, 1000, "/root/A.mp4"),
            self.drive.item("b", "B.mp4", False, 2000, "/root/B.mp4"),
            self.drive.item("sub", "dst", True, 0, "/root/dst"),
            self.drive.item("sub", "sub", True, 0, "/root/sub"),
        ]
        self.cfg = SimpleNamespace(manage=SimpleNamespace(roots=[self.root], max_ops_per_run=2, ops_preview_ttl=300))
        self.pushes, self.logs = [], []

        async def drive_client(_cfg):
            return self.drive

        async def push(_ctx, text):
            self.pushes.append(text)

        self.mods = {
            "drive_client": drive_client, "push_text": push,
            "drive_error_text": str,
            "allowed_drive_path": lambda path, roots: any(is_within(root, norm_path(path)) for root in roots),
            "list_drive_dir": self.list_dir,
            "manage_log": lambda **row: self.logs.append(row),
            "DriveItem": lambda fid, name, is_dir, size, path: SimpleNamespace(
                fid=fid, name=name, is_dir=is_dir, size=size, path=path),
            "norm_path": norm_path, "is_within": is_within, "is_index": is_index,
            "pick_indices": pick_indices, "parse_move": parse_move, "parse_rename": parse_rename,
            "match_root": match_root, "fmt_size": fmt_size, "group_files": group_files,
        }
        self.router = Router(self.mods, lambda: self.cfg)
        self.flow = DriveFlow(self.router)
        self.ctx = Context("u", "test", origin="u")
        self.router.state(self.ctx)["dirs"] = {"path": self.root, "fid": "root", "items": self.drive.dirs["root"]}

    def tearDown(self):
        self.flow.terminate()
        self.temp.cleanup()

    def list_dir(self, drive, path):
        fid = drive.resolve_path(path)
        return fid, [self.mods["DriveItem"](i.fid, i.name, i.is_dir, i.size, i.path) for i in drive.list_dir(fid)]

    async def test_move_preview_from_indices(self):
        reply = await self.flow.prepare(self.ctx, "move", "移动 1,2 到 dst")
        self.assertIn("将移动 2 项", reply.texts()[0])
        self.assertIn("回「确认操作」执行", reply.texts()[0])

    async def test_copy_preview_shows_space(self):
        reply = await self.flow.prepare(self.ctx, "copy", "复制 1 到 dst")
        self.assertIn("复制会额外占用", reply.texts()[0])

    async def test_move_usage_without_arguments(self):
        self.assertEqual((await self.flow.prepare(self.ctx, "move", "移动")).texts(), ["用法：移动 1,3 到 目标目录"])

    async def test_extension_wildcard_filters_video_files(self):
        reply = await self.flow.prepare(self.ctx, "move", "移动 *.mp4 到 dst")
        self.assertIn("将移动 2 项", reply.texts()[0])
        self.assertEqual(self.router.state(self.ctx)["ops"]["fids"], ["a", "b"])

    async def test_multiple_name_matches_are_reported(self):
        self.router.state(self.ctx).pop("dirs")
        reply = await self.flow.prepare(self.ctx, "move", "移动 mp4 到 dst")
        self.assertIn("找到多个匹配项", reply.texts()[0])

    async def test_move_into_self_or_child_is_rejected(self):
        reply = await self.flow.prepare(self.ctx, "move", "移动 4 到 /root/sub")
        self.assertIn("不能把项目移动或复制到自身或其子目录。", reply.texts()[0])

    async def test_preview_clips_at_configured_limit(self):
        self.cfg.manage.max_ops_per_run = 1
        reply = await self.flow.prepare(self.ctx, "move", "移动 1,2 到 dst")
        self.assertIn("已截断", reply.texts()[0])
        self.assertEqual(len(self.router.state(self.ctx)["ops"]["fids"]), 1)

    async def test_rename_preview_and_existing_name_conflict(self):
        reply = await self.flow.rename(self.ctx, "重命名 1 New.mp4")
        self.assertIn("将把 /root/A.mp4 重命名为 New.mp4", reply.texts()[0])
        self.drive.dirs["root"].append(self.drive.item("c", "Taken.mp4", False, 0, "/root/Taken.mp4"))
        self.assertEqual((await self.flow.rename(self.ctx, "重命名 1 Taken.mp4")).texts(), ["同目录已存在这个名字。"])

    async def test_confirm_without_preview(self):
        self.assertEqual((await self.flow.confirm(self.ctx)).texts(), ["没有待确认的操作。"])

    async def test_confirm_expired_preview_clears_it(self):
        self.router.state(self.ctx)["ops"] = {"at": time.time() - 301, "fids": ["a"]}
        self.assertEqual((await self.flow.confirm(self.ctx)).texts(), ["没有待确认的操作。"])
        self.assertNotIn("ops", self.router.state(self.ctx))

    async def test_confirm_while_task_running(self):
        self.flow.tasks["u"] = asyncio.create_task(asyncio.Event().wait())
        self.assertEqual((await self.flow.confirm(self.ctx)).texts(), ["上一个操作还在跑。"])

    async def test_run_op_moves_and_logs_each_path(self):
        self.router.state(self.ctx)["ops"] = {"kind": "move", "fids": ["a", "b"], "names": ["/root/A.mp4", "/root/B.mp4"], "target_fid": "dst", "target_path": "/root/dst"}
        await self.flow._run_op(self.ctx, "u")
        self.assertIn("移动完成：2 项已移到 /root/dst。", self.pushes)
        self.assertEqual(len(self.logs), 2)

    async def test_run_op_reports_drive_exception(self):
        self.drive.fail_move = True
        self.router.state(self.ctx)["ops"] = {"kind": "move", "fids": ["a"], "names": ["/root/A.mp4"], "target_fid": "dst", "target_path": "/root/dst"}
        await self.flow._run_op(self.ctx, "u")
        self.assertIn("fake drive failure", self.pushes)

    async def test_organize_preview_and_conflicting_directory(self):
        self.drive.dirs["root"] = [self.drive.item("v", "Show.mkv", False, 40, "/root/Show.mkv"),
                                    self.drive.item("x", "Show", True, 0, "/root/Show")]
        self.router.state(self.ctx)["dirs"]["items"] = self.drive.dirs["root"]
        reply = await self.flow.organize_preview(self.ctx)
        self.assertIn("没有可归位的文件。跳过：", reply.texts()[0])

    async def test_organize_runs_and_preserves_truncation_notice(self):
        file = self.drive.item("v", "Show.mkv", False, 40, "/root/Show.mkv")
        self.router.state(self.ctx)["organize"] = {"groups": [{"dir_name": "Show", "files": [file], "bytes": 40}],
            "parent_fid": "root", "parent_path": "/root", "at": time.time(), "truncated": True}
        await self.flow.organize_confirm(self.ctx)
        await self.flow.organize_tasks["u"]
        self.assertTrue(any(text.startswith("归位完成：") and "再发「归位」可继续" in text for text in self.pushes))

    async def test_cancel_and_mkdir_paths(self):
        self.router.state(self.ctx)["ops"] = {"kind": "move"}
        self.assertEqual((await self.flow.cancel(self.ctx)).texts(), ["已取消。"])
        self.router.state(self.ctx)["dirs"] = {"path": "/root", "fid": "root", "items": self.drive.dirs["root"]}
        self.assertIn("已新建 /root/NewDir", (await self.flow.mkdir(self.ctx, "新建 NewDir")).texts()[0])
        self.router.state(self.ctx)["dirs"] = {"path": "/root", "fid": "root", "items": self.drive.dirs["root"]}
        self.assertIn("已经有 NewDir", (await self.flow.mkdir(self.ctx, "新建 NewDir")).texts()[0])
        self.assertIn("目录名必须", (await self.flow.mkdir(self.ctx, "新建 a/b")).texts()[0])
        self.router.state(self.ctx).pop("dirs")
        self.assertEqual((await self.flow.mkdir(self.ctx, "新建 NewDir")).texts(), ["先发「目录」选择要新建目录的父目录。"])

    async def test_install_order_and_source_encoding(self):
        router = Router(self.mods, lambda: self.cfg)
        install_all(router)
        names = [name for name, _matcher, _handler in router._handlers]
        self.assertLess(names.index("move"), names.index("clean_busy_fallback"))
        self.assertEqual(names[-1], "clean_busy_fallback")
        for path, token in (("csw/driveflow.py", "回「确认操作」执行"),
                            ("csw/commands/driveflow.py", "router.register(\"move\"")):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn(token, source)
            self.assertNotIn("?", source)


if __name__ == "__main__":
    unittest.main()

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from csw.clean import (
    estimate_delete_seconds, eta_text, filter_by_depth, filter_junk, is_within,
    norm_path, parse_clean_depth, parse_clean_ext, summarize, top_dirs,
)
from csw.cleanflow import CleanFlow
from csw.commands.cleanflow import register_cleanflow
from csw.router import Context, Router


class FakeNetdiskError(Exception):
    def __init__(self, message="error", not_found=False):
        super().__init__(message)
        self.not_found = not_found


class FakeClient:
    def __init__(self, files=(), deleted=None):
        self.files = list(files)
        self.deleted = deleted if deleted is not None else []

    def walk(self, root, workers=1):
        return self.files, []

    def delete(self, path):
        self.deleted.append(path)


class CleanFlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "root"
        self.root.mkdir()
        self.pushes = []
        self.files = []
        self.deleted = []
        self.cfg = SimpleNamespace(
            manage=SimpleNamespace(
                roots=[str(self.root)], enabled=True, scan_workers=2,
                max_files_per_run=100, state_ttl_seconds=600, delete_workers=4,
            ),
            qas=SimpleNamespace(base_url="", token=""),
        )

        async def push(ctx, text):
            self.pushes.append((ctx, text))

        self.mods = {
            "push_text": push,
            "repo_root": self.temp.name,
            "NetdiskClient": lambda *_: FakeClient(self.files, self.deleted),
            "NetdiskError": FakeNetdiskError,
            "norm_path": norm_path,
            "is_within": is_within,
            "filter_junk": filter_junk,
            "filter_by_depth": filter_by_depth,
            "summarize": summarize,
            "top_dirs": top_dirs,
            "fmt_size": lambda size: f"{size} B",
            "estimate_delete_seconds": estimate_delete_seconds,
            "eta_text": eta_text,
            "parse_clean_ext": parse_clean_ext,
            "parse_clean_depth": parse_clean_depth,
        }
        self.router = Router(self.mods, lambda: self.cfg)
        register_cleanflow(self.router)
        self.flow = self.router.clean_flow
        self.ctx = Context("u", "test", origin="u")

    def tearDown(self):
        self.flow.terminate()
        self.temp.cleanup()

    async def _wait_task(self):
        task = self.flow.tasks.get("u")
        if task:
            await task

    def _entry(self, index, ext=".nfo"):
        return SimpleNamespace(
            path=f"{self.root}/{index}{ext}", name=f"{index}{ext}",
            size=10, is_dir=False,
        )

    async def test_start_returns_scan_reply_and_sets_scanning_state(self):
        gate = asyncio.Event()
        async def wait_scan(*_args):
            await gate.wait()
        self.flow._scan = wait_scan
        reply = await self.flow.start(self.ctx, "")
        self.assertEqual(reply.texts(), [f"开始扫描 {self.root}，大目录要 1-3 分钟。扫完我直接推给你，回「取消清理」可中止。"])
        self.assertEqual(self.flow.states["u"]["status"], "scanning")

    async def test_rejects_root_outside_allowed_paths(self):
        reply = await self.flow.start(self.ctx, "/outside")
        self.assertEqual(reply.texts(), [f"只能操作这些目录：{self.root}"])
        self.assertNotIn("u", self.flow.states)

    async def test_rejects_start_while_previous_task_runs(self):
        task = asyncio.create_task(asyncio.Event().wait())
        self.flow.tasks["u"] = task
        reply = await self.flow.start(self.ctx, "")
        self.assertEqual(reply.texts(), ["上一个清理任务还在跑，等它结束再发起。"])
        task.cancel()

    async def test_scan_without_junk_pushes_no_files_message(self):
        self.files = [self._entry(1, ".mp4")]
        await self.flow.start(self.ctx, "")
        await self._wait_task()
        self.assertIn("扫描完成：没发现垃圾文件。", [text for _, text in self.pushes])

    async def test_scan_with_junk_sets_ready_and_pushes_preview_count(self):
        self.files = [self._entry(1), self._entry(2)]
        await self.flow.start(self.ctx, "")
        await self._wait_task()
        self.assertEqual(self.flow.states["u"]["status"], "ready")
        self.assertIn("扫描完成：2 个 垃圾文件，共 20 B", self.pushes[-1][1])

    async def test_confirm_returns_eta_and_sets_deleting(self):
        gate = asyncio.Event()
        async def hold_delete(*_args):
            await gate.wait()
        self.flow._delete = hold_delete
        self.flow.states["u"] = {"status": "ready", "root": str(self.root),
                                  "files": [self._entry(1)], "scanned_at": asyncio.get_running_loop().time()}
        import time
        self.flow.states["u"]["scanned_at"] = time.time()
        reply = await self.flow.confirm(self.ctx)
        eta = eta_text(estimate_delete_seconds(1))
        self.assertEqual(reply.texts(), [f"开始删除 1 个文件，{eta}，删完推给你。中途发「清理进度」可查看。"])
        self.assertEqual(self.flow.states["u"]["status"], "deleting")
        self.flow.tasks["u"].cancel()

    async def test_progress_messages_for_all_states(self):
        cases = (
            ({}, "当前没有清理任务。"),
            ({"status": "scanning", "root": str(self.root)},
             f"还在扫描 {self.root}，大目录要一会儿，扫完我直接推给你。"),
            ({"status": "ready", "stat": {"count": 3}},
             "扫描结果还等你确认：3 个文件，回「确认清理」执行（10 分钟内有效）。"),
        )
        for state, expected in cases:
            self.flow.states.pop("u", None)
            if state:
                self.flow.states["u"] = state
            self.assertEqual((await self.flow.progress(self.ctx)).texts(), [expected])
        self.flow.states["u"] = {"status": "deleting", "progress": {
            "done": 3, "total": 9, "fail": 1, "started_at": 100.0,
        }}
        with mock.patch("csw.cleanflow.time.time", return_value=220.0):
            result = await self.flow.progress(self.ctx)
        self.assertEqual(result.texts(), ["已删 3/9（失败 1），已跑 2 分钟，还要 约 60 秒。"])

    async def test_cancel_cancels_task_and_clears_state(self):
        async def never():
            await asyncio.Event().wait()
        task = asyncio.create_task(never())
        self.flow.tasks["u"] = task
        self.flow.states["u"] = {"status": "scanning"}
        reply = await self.flow.cancel(self.ctx)
        self.assertEqual(reply.texts(), ["已取消清理任务。"])
        self.assertNotIn("u", self.flow.states)
        await asyncio.sleep(0)
        self.assertTrue(task.cancelled())

    async def test_busy_only_matches_active_state_and_ignores_slash(self):
        self.flow.states["u"] = {"status": "scanning"}
        self.assertEqual((await self.flow.busy(self.ctx, "随便说")).texts(),
                         ["清理任务还在跑（扫描中），跑完我推给你，别急。"])
        self.assertIsNone(await self.flow.busy(self.ctx, "/ping"))
        self.flow.states["u"] = {"status": "ready"}
        self.assertIsNone(await self.flow.busy(self.ctx, "随便说"))

    async def test_delete_45_files_batches_logs_and_pushes_25_percent_milestones(self):
        self.files = [self._entry(i) for i in range(45)]
        self.flow.states["u"] = {
            "status": "deleting", "root": str(self.root), "files": self.files,
            "progress": {"done": 0, "total": 45, "ok": 0, "fail": 0,
                         "started_at": 1.0, "last_push": 10**20, "last_milestone": 0},
        }
        await self.flow._delete(self.ctx, "u")
        self.assertEqual(len(self.deleted), 45)
        log_lines = (Path(self.temp.name) / "data" / "manage_log.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(log_lines), 45)
        progress_messages = [text for _, text in self.pushes if text.startswith("已删 ")]
        self.assertEqual(len(progress_messages), 3)
        self.assertEqual([text.split("/")[0].split()[-1] for text in progress_messages], ["12", "23", "34"])
        self.assertTrue(self.pushes[-1][1].startswith("清理完成：成功 45 个，失败 0 个"))

    async def test_rejected_extension_reply_and_dangerous_reply(self):
        rejected = await self.router.handle("清理 mp4", self.ctx)
        self.assertEqual(rejected.texts(), ["暂不支持批量删除 .mp4 文件（只支持 nfo/url/htm/html/db/log/txt 这类附属文件）。"])
        dangerous = await self.router.handle("删除整个网盘文件", self.ctx)
        self.assertEqual(dangerous.texts(), ["只能删 .nfo/.txt/.url/.htm/Thumbs.db 这类垃圾文件，不提供整目录删除。"])

    async def test_busy_fallback_is_registered_last_and_handles_active_text(self):
        self.assertEqual(
            [name for name, _matcher, _handler in self.router._handlers],
            ["clean_start", "clean_confirm", "clean_cancel", "clean_dangerous",
             "clean_progress", "clean_start_nl", "clean_help", "clean_busy_fallback"],
        )
        self.flow.states["u"] = {"status": "scanning", "root": str(self.root)}
        reply = await self.router.handle("别的消息", self.ctx)
        self.assertEqual(reply.texts(), ["清理任务还在跑（扫描中），跑完我推给你，别急。"])


if __name__ == "__main__":
    unittest.main()

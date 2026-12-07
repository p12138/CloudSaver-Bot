import asyncio
import concurrent.futures
import importlib.util
import re
import sys
import types
import time
import unittest
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest import mock

from csw.clean import (
    CLEAN_PROGRESS_PATTERN,
    estimate_delete_seconds,
    eta_text,
)


def _load_plugin_class():
    """Load the plugin with small AstrBot stubs for an isolated deletion test."""
    names = (
        "astrbot", "astrbot.api", "astrbot.api.event", "astrbot.api.star",
        "astrbot.core", "astrbot.core.message", "astrbot.core.message.components",
    )
    old = {name: sys.modules.get(name) for name in names}
    modules = {name: types.ModuleType(name) for name in names}
    modules["astrbot.api"].AstrBotConfig = dict
    modules["astrbot.api"].logger = SimpleNamespace(exception=lambda *a, **k: None)

    class Filter:
        @staticmethod
        def command(*args, **kwargs):
            return lambda fn: fn

        @staticmethod
        def regex(*args, **kwargs):
            return lambda fn: fn

    modules["astrbot.api.event"].AstrMessageEvent = object
    modules["astrbot.api.event"].filter = Filter
    modules["astrbot.api.star"].Context = object
    modules["astrbot.api.star"].Star = type("Star", (), {})
    modules["astrbot.api.star"].register = lambda *a, **k: lambda cls: cls
    modules["astrbot.core.message.components"].Image = type("Image", (), {})
    modules["astrbot.core.message.components"].Plain = type("Plain", (), {})
    sys.modules.update(modules)
    try:
        path = Path(__file__).resolve().parents[1] / "astrbot-plugin" / "main.py"
        spec = importlib.util.spec_from_file_location("_clean_eta_plugin_test", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.CloudSaverWatchPlugin
    finally:
        for name in names:
            if old[name] is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old[name]


class DeleteEtaTests(unittest.TestCase):
    def test_estimates_and_eta_boundaries(self):
        for count, expected in ((0, 60), (1, 60), (60, 60), (90, 60), (91, 61), (789, 526)):
            with self.subTest(count=count):
                self.assertEqual(estimate_delete_seconds(count), expected)
        for seconds, expected in (
            (0, "约 1 分钟"), (-1, "约 1 分钟"), (1, "约 1 秒"),
            (60, "约 60 秒"), (90, "约 90 秒"), (91, "约 2 分钟"),
            (789, "约 14 分钟"),
        ):
            with self.subTest(seconds=seconds):
                self.assertEqual(eta_text(seconds), expected)

    def test_progress_query_pattern(self):
        pattern = re.compile(CLEAN_PROGRESS_PATTERN)
        positives = (
            "还没删除完成吗", "还没删完么", "还没删完吗", "清理进度", "删除到哪了",
            "还差多少", "还要多久", "多久好", "删除完成了吗", "删完了吗",
            "删除完了吗", "删除好了吗", "清理完了吗", "清理完了没",
        )
        negatives = ("删除任务", "清理网盘垃圾", "我想看赘婿", "还没删除吗", "完了吗")
        for text in positives:
            with self.subTest(text=text):
                self.assertIsNotNone(pattern.fullmatch(text))
        for text in negatives:
            with self.subTest(text=text):
                self.assertIsNone(pattern.fullmatch(text))

    def test_progress_handler_reports_delete_status(self):
        plugin_cls = _load_plugin_class()
        plugin = plugin_cls.__new__(plugin_cls)
        plugin._clean = {"u": {"status": "deleting", "progress": {
            "done": 12, "total": 45, "fail": 1, "started_at": 100.0,
        }}}
        plugin._mods = {"estimate_delete_seconds": estimate_delete_seconds, "eta_text": eta_text}

        class Event:
            unified_msg_origin = "u"
            stopped = False

            def stop_event(self):
                self.stopped = True

            def plain_result(self, text):
                return text

        event = Event()
        async def collect():
            return [result async for result in plugin.clean_progress(event)]

        with mock.patch("time.time", return_value=220.0):
            replies = asyncio.run(collect())
        self.assertTrue(event.stopped)
        self.assertEqual(replies, ["已删 12/45（失败 1），已跑 2 分钟，还要 约 60 秒。"])

    def test_clean_handlers_stop_event_and_prevent_busy_fallback_duplicate(self):
        plugin_cls = _load_plugin_class()
        cfg = SimpleNamespace(manage=SimpleNamespace(state_ttl_seconds=600))

        class Event:
            def __init__(self, text):
                self.unified_msg_origin = "u"
                self.message_str = text
                self.stopped = False

            def get_message_str(self):
                return self.message_str

            def stop_event(self):
                self.stopped = True

            def plain_result(self, text):
                return text

        async def stub_start_clean(self, event, *args, **kwargs):
            yield event.plain_result("清理入口回复")

        class FakeTask:
            def cancel(self):
                pass

        cases = (
            ("clean_start", "清理", {"status": "scanning", "root": "/root"}),
            ("clean_confirm", "确认清理", {"status": "ready", "root": "/root",
                "files": [SimpleNamespace(path="/root/a.nfo", size=1)], "scanned_at": time.time(),
                "stat": {"count": 1}}),
            ("clean_cancel", "取消清理", {"status": "deleting", "root": "/root"}),
            ("clean_dangerous", "删除整个网盘文件", {"status": "scanning", "root": "/root"}),
        )
        for handler_name, text, state in cases:
            with self.subTest(handler=handler_name):
                plugin = plugin_cls.__new__(plugin_cls)
                plugin._clean = {"u": state}
                plugin._clean_tasks = {"u": FakeTask()} if handler_name == "clean_cancel" else {}
                plugin._mods = {
                    "parse_clean_depth": lambda text: None,
                    "parse_clean_ext": lambda text: (None, False),
                    "estimate_delete_seconds": estimate_delete_seconds,
                    "eta_text": eta_text,
                }
                plugin._config = lambda: cfg
                plugin._start_clean = MethodType(stub_start_clean, plugin)
                event = Event(text)

                def create_task(coro):
                    coro.close()
                    return FakeTask()

                async def dispatch():
                    replies = []
                    async for reply in getattr(plugin, handler_name)(event):
                        replies.append(reply)
                    if not event.stopped:
                        async for reply in plugin.clean_busy_fallback(event):
                            replies.append(reply)
                    return replies

                with mock.patch("asyncio.create_task", side_effect=create_task):
                    replies = asyncio.run(dispatch())
                self.assertTrue(event.stopped)
                self.assertEqual(len(replies), 1)

    def test_delete_runs_in_batches_and_logs_each_result(self):
        plugin_cls = _load_plugin_class()
        plugin = plugin_cls.__new__(plugin_cls)
        files = [SimpleNamespace(path=f"/root/{i}.nfo", size=10, is_dir=False) for i in range(45)]
        state = {"status": "deleting", "root": "/root", "files": files,
                 "progress": {"done": 0, "total": 45, "ok": 0, "fail": 0,
                              "started_at": 1.0, "last_push": 1e20, "last_milestone": 0}}
        plugin._clean = {"u": state}
        plugin._clean_tasks = {"u": None}
        deleted_paths = []
        client = SimpleNamespace(delete=lambda path: deleted_paths.append(path))

        class FakeNetdiskError(Exception):
            not_found = False

        plugin._mods = {
            "NetdiskClient": lambda *args: client,
            "NetdiskError": FakeNetdiskError,
            "is_within": lambda root, path: True,
            "estimate_delete_seconds": estimate_delete_seconds,
            "eta_text": eta_text,
        }
        cfg = SimpleNamespace(qas=SimpleNamespace(base_url="", token=""),
                              manage=SimpleNamespace(delete_workers=4))
        plugin._config = lambda: cfg
        logs, messages = [], []
        plugin._manage_log = MethodType(lambda self, **kw: logs.append(kw), plugin)
        plugin._format_bytes = MethodType(lambda self, size: f"{size} B", plugin)

        async def send_clean(self, umo, message):
            messages.append(message)

        plugin._send_clean = MethodType(send_clean, plugin)
        batch_count = []
        real_executor = concurrent.futures.ThreadPoolExecutor

        class CountingExecutor(real_executor):
            def __init__(self, *args, **kwargs):
                if kwargs.get("max_workers") == 4:
                    batch_count.append(1)
                super().__init__(*args, **kwargs)

        with mock.patch("concurrent.futures.ThreadPoolExecutor", CountingExecutor):
            asyncio.run(plugin._clean_delete("u"))

        self.assertEqual(len(batch_count), 2)
        self.assertEqual(len(logs), 45)
        self.assertEqual((state["progress"]["done"], state["progress"]["ok"],
                          state["progress"]["fail"]), (45, 45, 0))
        progress_messages = [message for message in messages if message.startswith("已删 ")]
        self.assertEqual(len(progress_messages), 3)
        self.assertEqual(progress_messages[-1], "已删 34/45（失败 0），约 60 秒")
        self.assertEqual(len(deleted_paths), 45)
        self.assertNotIn("u", plugin._clean)
        self.assertTrue(messages[-1].startswith("清理完成：成功 45 个，失败 0 个"))


if __name__ == "__main__":
    unittest.main()

"""LLM client, tool loop, session memory, and IM trigger-boundary tests."""

import asyncio
import json
import logging
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import serve
from csw.config import AppConfig, WatchItem
from csw.llm import ChatSessionStore, LLMClient, LLMError, ToolResponse, create_llm_client
_create_llm_client = create_llm_client


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def json(self):
        return self.payload


class FakeHttpxClient:
    responses = []
    calls = []

    def __init__(self, *args, **kwargs):
        self.closed = False

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def close(self):
        self.closed = True


class FakeHttpx:
    Client = FakeHttpxClient


class LLMConfigTest(unittest.TestCase):
    def test_llm_config_defaults_and_v1_normalization(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text(json.dumps({"llm": {
                "enabled": True,
                "base_url": "https://api.example.test",
                "api_key": "placeholder",
                "model": "test-model",
            }}), encoding="utf-8")
            cfg = AppConfig.load(path)
            self.assertTrue(cfg.llm.enabled)
            self.assertEqual(cfg.llm.base_url, "https://api.example.test/v1")
            self.assertEqual(cfg.llm.max_tool_rounds, 4)
            self.assertNotIn("placeholder", str(cfg.masked()).replace("test-model", ""))

    def test_create_client_requires_all_fields(self):
        cfg = SimpleNamespace(llm=SimpleNamespace(
            enabled=True, base_url="https://api.example.test/v1", api_key="", model="m", max_tool_rounds=4,
        ))
        self.assertIsNone(create_llm_client(cfg))
        cfg.llm.api_key = "placeholder"
        self.assertIsNotNone(create_llm_client(cfg))


class LLMClientTest(unittest.TestCase):
    def setUp(self):
        FakeHttpxClient.responses = []
        FakeHttpxClient.calls = []
        self.config = SimpleNamespace(llm=SimpleNamespace(
            enabled=True, base_url="https://api.example.test", api_key="placeholder",
            model="test-model", max_tool_rounds=4,
        ))

    @patch("csw.llm.httpx", FakeHttpx)
    def test_tool_loop_executes_and_returns_second_text(self):
        FakeHttpxClient.responses = [
            FakeResponse({"choices": [{"message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "call-1", "function": {
                    "name": "lookup", "arguments": json.dumps({"value": "x"}),
                }}],
            }, "finish_reason": "tool_calls"}]}),
            FakeResponse({"choices": [{"message": {
                "role": "assistant", "content": "found x",
            }, "finish_reason": "stop"}]}),
        ]
        client = LLMClient(self.config)
        client.register_tool("lookup", "lookup", {"type": "object", "properties": {"value": {"type": "string"}}},
                             lambda value: f"value={value}")
        self.assertEqual(client.reply("find x", "ilink:u1"), "found x")
        self.assertEqual(FakeHttpxClient.calls[0][0], "https://api.example.test/v1/chat/completions")
        self.assertEqual(FakeHttpxClient.calls[0][1]["headers"]["Authorization"], "Bearer placeholder")
        tool_messages = [message for message in FakeHttpxClient.calls[1][1]["json"]["messages"]
                         if message["role"] == "tool"]
        self.assertEqual(tool_messages[0]["content"], "value=x")

    @patch("csw.llm.httpx", FakeHttpx)
    def test_async_tool_handler_is_awaited(self):
        """serve.py 注册的工具都是 async：必须真正执行，不能把 coroutine 当字符串返回。"""
        executed = []

        async def async_lookup(value):
            executed.append(value)
            return f"async value={value}"

        FakeHttpxClient.responses = [
            FakeResponse({"choices": [{"message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "call-1", "function": {
                    "name": "lookup", "arguments": json.dumps({"value": "x"}),
                }}],
            }, "finish_reason": "tool_calls"}]}),
            FakeResponse({"choices": [{"message": {
                "role": "assistant", "content": "done",
            }, "finish_reason": "stop"}]}),
        ]
        client = LLMClient(self.config)
        client.register_tool("lookup", "lookup", {"type": "object", "properties": {"value": {"type": "string"}}},
                             async_lookup)
        self.assertEqual(client.reply("find x", "ilink:u1"), "done")
        self.assertEqual(executed, ["x"])
        tool_messages = [message for message in FakeHttpxClient.calls[1][1]["json"]["messages"]
                         if message["role"] == "tool"]
        self.assertEqual(tool_messages[0]["content"], "async value=x")

    @patch("csw.llm.httpx", FakeHttpx)
    def test_max_tool_rounds_exhausted_returns_text_without_raise(self):
        FakeHttpxClient.responses = [
            FakeResponse({"choices": [{"message": {
                "role": "assistant", "content": "working",
                "tool_calls": [{"id": f"call-{index}", "function": {"name": "noop", "arguments": "{}"}}],
            }}]})
            for index in range(3)
        ]
        self.config.llm.max_tool_rounds = 3
        client = LLMClient(self.config)
        client.register_tool("noop", "noop", {"type": "object", "properties": {}}, lambda: "ok")
        self.assertEqual(client.reply("continue", "ilink:u2"), "working")
        self.assertEqual(len(FakeHttpxClient.calls), 3)

    @patch("csw.llm.httpx", FakeHttpx)
    def test_http_error_becomes_llm_error(self):
        FakeHttpxClient.responses = [FakeResponse({"error": "bad key"}, status_code=401)]
        client = LLMClient(self.config)
        with self.assertRaises(LLMError):
            client.reply("hi")


class ChatSessionStoreTest(unittest.TestCase):
    def test_history_origin_isolation_ttl_and_limit(self):
        store = ChatSessionStore(ttl=600, history_turns=10)
        store.record("ilink:a", [{"role": "user", "content": "first"}], now=1000)
        store.record("ilink:b", [{"role": "user", "content": "other"}], now=1000)
        self.assertEqual(len(store.history("ilink:a", now=1001)), 1)
        self.assertEqual(store.history("ilink:a", now=1001)[0]["content"], "first")
        self.assertEqual(store.history("ilink:b", now=1001)[0]["content"], "other")
        store.record("ilink:a", [{"role": "user", "content": "second"}], now=1002)
        self.assertEqual(len(store.history("ilink:a", now=1003)), 2)
        self.assertEqual(len(store.history("ilink:a", now=2000)), 0)

    def test_history_keeps_recent_ten_turns(self):
        store = ChatSessionStore()
        for index in range(14):
            store.record("ilink:a", [{"role": "user", "content": f"m{index}"}], now=1000 + index)
        history = store.history("ilink:a", now=1100)
        self.assertEqual(len(history), 10)
        self.assertEqual(history[0]["content"], "m4")


class FakeRouter:
    def __init__(self, reply=None, config_provider=None):
        self.reply = reply
        self.config_provider = config_provider or (lambda: _base_config())
        self.calls = []

    async def handle(self, text, ctx):
        self.calls.append(text)
        return self.reply


class FakeService:
    def __init__(self, _store=None, callback=None, **_kwargs):
        self.callback = callback
        self.result = None

    async def run(self, _stop, only_bots=None):
        account = SimpleNamespace(user_id="user", bot_id="bot", note="note")
        inbound = SimpleNamespace(user_id="user", text="你好", context_token="ctx")
        self.result = await self.callback(account, inbound)


def _base_config():
    return SimpleNamespace(
        source_path="config.json",
        watch=SimpleNamespace(state_file="data/state.json", items=[]),
        manage=SimpleNamespace(roots=[], enabled=True, max_ops_per_run=10),
        save=SimpleNamespace(engine="quark", max_wait=10, batch_size=1, max_depth=1),
        im=SimpleNamespace(allow_from=["user"], base_url="https://example.test"),
        llm=SimpleNamespace(enabled=False, base_url="", api_key="", model="", max_tool_rounds=4),
        filter=SimpleNamespace(require_title_match=True),
        qas=SimpleNamespace(base_url="", token=""),
    )


def _run_service_with(fake_router, llm_client, mods, config=None):
    config = config or _base_config()
    captured = {}

    class LocalService(FakeService):
        def __init__(self, store, callback, **kwargs):
            super().__init__(store, callback, **kwargs)
            captured["instance"] = self

    with patch.object(serve, "build_mods", return_value=mods), \
         patch.object(serve, "Router", return_value=fake_router), \
         patch.object(serve, "install_all"), \
         patch.object(serve, "create_llm_client", return_value=llm_client), \
         patch.object(serve, "ImService", LocalService):
        asyncio.run(serve._run_service(config, object(), []))
    return captured["instance"]


class ImLlmBoundaryTest(unittest.TestCase):
    def test_router_hit_skips_llm(self):
        reply = SimpleNamespace(parts=[SimpleNamespace(kind="text", payload="matched")])
        router = FakeRouter(reply)
        with patch("csw.llm.LLMClient.reply") as llm_reply:
            service = _run_service_with(router, SimpleNamespace(reply=llm_reply), {})
        self.assertEqual(service.result, ["matched"])
        llm_reply.assert_not_called()

    def test_unconfigured_llm_falls_back(self):
        router = FakeRouter(None)
        with patch("csw.llm.LLMClient.reply") as llm_reply:
            service = _run_service_with(router, None, {})
        self.assertEqual(service.result, ["收到：你好"])
        llm_reply.assert_not_called()

    def test_configured_llm_replies_instead_of_default(self):
        router = FakeRouter(None)
        client = SimpleNamespace(reply=lambda _text, _origin: "大模型回答", tools={}, sessions=None)
        service = _run_service_with(router, client, {})
        self.assertEqual(service.result, ["大模型回答"])

    def test_llm_exception_falls_back_without_traceback(self):
        router = FakeRouter(None)
        client = SimpleNamespace(reply=lambda *_args: (_ for _ in ()).throw(RuntimeError("boom")))
        with patch("csw.im.service.logger", "warning") if False else patch("csw.llm.logger.warning") as warning:
            service = _run_service_with(router, client, {})
        self.assertEqual(service.result, ["收到：你好"])


class DeleteConfirmationTest(unittest.TestCase):
    def _drive(self, events):
        return SimpleNamespace(
            stat=lambda path: SimpleNamespace(fid="f1", name="movie.mkv", is_dir=False, size=1, path=path),
            delete_sync=lambda fids: events.append(("delete_sync", fids)),
            delete=lambda fids: events.append(("delete", fids)),
        )

    def _mods(self, drive):
        return {
            "norm_path": lambda value: value or "/",
            "allowed_drive_path": lambda path, roots: any(path == root or path.startswith(root.rstrip("/") + "/") for root in roots),
            "fmt_size": lambda size: str(size),
            "sanitize_name": lambda name: name,
            "SearchService": object,
            "extract_uid": lambda url: "quark:x",
            "display_title": lambda title: title,
            "quark_cookie": lambda cfg, m: "",
            "QuarkSaver": object,
            "ManifestStore": lambda root: SimpleNamespace(save=lambda *args: None),
            "manifest_root": "data/manifests",
            "list_drive_dir": lambda d, path: ("root", []),
            "drive_client": lambda cfg: drive,
        }

    def _start_service(self, mods, config, service_cls, create_client):
        with patch.object(serve, "build_mods", return_value=mods), \
             patch.object(serve, "Router", return_value=FakeRouter(None, lambda: config)), \
             patch.object(serve, "install_all"), \
             patch.object(serve, "ImService", service_cls), \
             patch.object(serve, "create_llm_client", create_client):
            asyncio.run(serve._run_service(config, object(), []))

    def test_tool_schemas_match_handler_signatures(self):
        """每个工具的 schema 参数必须都能被它的 handler 接受（真机踩过 keyword/index 误传）。"""
        captured = {}

        class LocalService:
            def __init__(self, _store, callback, **_kwargs):
                pass

            async def run(self, _stop, only_bots=None):
                return None

        config = _base_config()
        config.llm.enabled = True
        config.llm.base_url = "https://api.example.test/v1"
        config.llm.api_key = "k"
        config.llm.model = "m"
        config.manage.roots = ["/allowed"]
        captured["config"] = config

        def create_client(cfg):
            client = _create_llm_client(cfg)
            captured["client"] = client
            return client

        self._start_service(self._mods(self._drive([])), config, LocalService, create_client)
        self.assertIn("/allowed", captured["client"].system_prompt)
        tools = captured["client"].tools
        expected = {
            "search_resource": {"keyword"},
            "save_resource": {"keyword", "index"},
            "list_drive": {"path"},
            "request_delete": {"path"},
            "share_file": {"path"},
            "list_watch": set(),
            "add_watch": {"keyword", "save_path"},
            "remove_watch": {"keyword"},
            "run_follow": {"keyword"},
            "move_file": {"path", "target"},
            "copy_file": {"path", "target"},
            "rename_file": {"path", "new_name"},
            "scan_junk": {"path"},
        }
        self.assertEqual(set(tools), set(expected))
        self.assertEqual(len(tools), 13)
        for name, params in expected.items():
            self.assertEqual(set(tools[name].parameters.get("properties") or {}), params,
                             f"{name} 的 schema 参数必须精确匹配")
            self.assertIn(name, captured["client"].system_prompt)

    def test_request_delete_stores_pending_and_never_deletes_directly(self):
        events = []
        drive = self._drive(events)
        config = _base_config()
        config.manage.roots = ["/allowed"]
        config.llm.enabled = True
        config.llm.base_url = "https://api.example.test/v1"
        config.llm.api_key = "k"
        config.llm.model = "m"
        captured = {}

        class LocalService:
            instances = []

            def __init__(self, _store, callback, **_kwargs):
                captured["callback"] = callback
                LocalService.instances.append(self)

            async def run(self, _stop, only_bots=None):
                return None

        created = {}
        def create_client(cfg):
            client = _create_llm_client(cfg)
            client.reply = lambda _text, _origin: "handled"
            created["client"] = client
            return client
        self._start_service(self._mods(drive), config, LocalService, create_client)
        client = created["client"]
        client.reply = lambda *_args: "handled"
        result = asyncio.run(client.tools["request_delete"].handler(
            path="/allowed/movie.mkv", origin="ilink:user",
        ))
        self.assertIsInstance(result, ToolResponse)
        self.assertIn("确认删除", result.content)
        self.assertEqual(events, [])

        callback = captured["callback"]
        reply_function = lambda _text, _origin: "handled"
        account = SimpleNamespace(user_id="user", bot_id="bot", note="note")
        delete_reply = asyncio.run(callback(account, SimpleNamespace(user_id="user", text="确认删除", context_token="ctx")))
        self.assertEqual(events, [("delete_sync", ["f1"])])
        self.assertTrue(any("已删除" in line for line in delete_reply))
        cancel_reply = asyncio.run(callback(account, SimpleNamespace(user_id="user", text="取消删除", context_token="ctx")))
        self.assertTrue(any("没有待确认" in line for line in cancel_reply))
        self.assertEqual(events, [("delete_sync", ["f1"])])

    def test_cancel_clears_pending_without_delete(self):
        events = []
        drive = self._drive(events)
        config = _base_config()
        config.manage.roots = ["/allowed"]
        config.llm.enabled = True
        config.llm.base_url = "https://api.example.test/v1"
        config.llm.api_key = "k"
        config.llm.model = "m"
        captured = {}

        class LocalService:
            def __init__(self, _store, callback, **_kwargs):
                captured["callback"] = callback

            async def run(self, _stop, only_bots=None):
                return None

        created = {}
        def create_client(cfg):
            client = _create_llm_client(cfg)
            client.reply = lambda _text, _origin: "handled"
            created["client"] = client
            return client
        self._start_service(self._mods(drive), config, LocalService, create_client)
        client = created["client"]
        client.reply = lambda *_args: "handled"
        asyncio.run(client.tools["request_delete"].handler(path="/allowed/movie.mkv", origin="ilink:user"))
        self.assertEqual(events, [])

        account = SimpleNamespace(user_id="user", bot_id="bot", note="note")
        reply_function = lambda _text, _origin: "handled"
        cancel_reply = asyncio.run(captured["callback"](
            account, SimpleNamespace(user_id="user", text="取消删除", context_token="ctx"),
        ))
        self.assertTrue(any("已取消删除" in line for line in cancel_reply))
        self.assertEqual(events, [])
        after = asyncio.run(captured["callback"](
            account, SimpleNamespace(user_id="user", text="确认删除", context_token="ctx"),
        ))
        self.assertTrue(any("没有待确认" in line for line in after))
        self.assertEqual(events, [])



class LLMToolsTest(unittest.TestCase):
    class FakeDrive:
        def __init__(self, items):
            self.items = dict(items or {})
            self.calls = []

        def stat(self, path):
            self.calls.append(("stat", path))
            if path not in self.items:
                raise RuntimeError("missing " + path)
            return self.items[path]

        def resolve_path(self, path):
            self.calls.append(("resolve_path", path))
            return "fid:" + path

        def move(self, fids, target):
            self.calls.append(("move", list(fids), target))
            return "task-move"

        def copy(self, fids, target):
            self.calls.append(("copy", list(fids), target))
            return "task-copy"

        def rename(self, fid, name):
            self.calls.append(("rename", fid, name))

        def delete(self, fids):
            self.calls.append(("delete", list(fids)))

        def delete_sync(self, fids):
            self.calls.append(("delete_sync", list(fids)))

    @staticmethod
    def _item(path, fid, is_dir=False, size=0):
        return SimpleNamespace(fid=fid, name=path.rsplit("/", 1)[-1], is_dir=is_dir, size=size, path=path)

    def _config(self, items=None, roots=None):
        config = _base_config()
        config.llm.enabled = True
        config.llm.base_url = "https://api.example.test/v1"
        config.llm.api_key = "k"
        config.llm.model = "m"
        config.manage.roots = list(roots or ["/allowed"])
        config.watch.items = list(items or [])
        config.saves = []
        config.atomic_save = lambda: config.saves.append(True)
        return config

    def _build(self, config, drive=None, list_drive_dir=None, stats=None):
        stats = stats or {}

        class RouterStub:
            def config_provider(self):
                return config

        class StoreStub:
            def __init__(self, _path):
                pass

            def stats(self, keyword):
                return dict(stats.get(keyword, {}))

        mods = {
            "norm_path": lambda value: value or "/",
            "allowed_drive_path": lambda path, roots: any(
                path == root or path.startswith(root.rstrip("/") + "/") for root in roots
            ),
            "fmt_size": lambda size: f"{int(size)} B",
            "sanitize_name": lambda name: name,
            "SearchService": object,
            "extract_uid": lambda url: "quark:x",
            "display_title": lambda title: title,
            "quark_cookie": lambda cfg, m: "",
            "QuarkSaver": object,
            "ManifestStore": lambda root: SimpleNamespace(save=lambda *args: None),
            "manifest_root": "data/manifests",
            "list_drive_dir": list_drive_dir or (lambda drive, path: ("root", [])),
            "drive_client": lambda cfg: drive,
            "store_path_provider": lambda cfg: "data/state.json",
            "state_lock": lambda *args, **kwargs: nullcontext(),
            "StateStore": StoreStub,
        }
        return serve._build_llm_client(
            config, mods, config, RouterStub(),
            {"search_cache": {}, "pending_deletes": {}},
        )

    def test_add_watch_deduplicates_and_saves(self):
        config = self._config()
        client = self._build(config)
        first = asyncio.run(client.tools["add_watch"].handler(keyword="庆余年", origin="ilink:u"))
        self.assertIn("已添加追更", first.content)
        self.assertEqual(len(config.watch.items), 1)
        self.assertEqual(config.watch.items[0].keyword, "庆余年")
        self.assertEqual(config.watch.items[0].save_path, "/allowed")
        self.assertTrue(config.watch.items[0].enabled)
        self.assertEqual(len(config.saves), 1)

        second = asyncio.run(client.tools["add_watch"].handler(keyword="庆余年", origin="ilink:u"))
        self.assertIn("已在追更列表", second.content)
        self.assertEqual(len(config.watch.items), 1)
        self.assertEqual(len(config.saves), 1)

    def test_remove_watch_reports_missing_and_saves_existing(self):
        config = self._config([WatchItem(keyword="庆余年", save_path="/allowed")])
        client = self._build(config)
        missing = asyncio.run(client.tools["remove_watch"].handler(keyword="不存在", origin="ilink:u"))
        self.assertIn("没有关键词", missing.content)
        self.assertEqual(config.saves, [])
        removed = asyncio.run(client.tools["remove_watch"].handler(keyword="庆余年", origin="ilink:u"))
        self.assertIn("已移除追更", removed.content)
        self.assertEqual(config.watch.items, [])
        self.assertEqual(len(config.saves), 1)

    def test_list_watch_reports_config_and_snapshot_stats(self):
        config = self._config([
            WatchItem(keyword="庆余年", save_path="/allowed", source="auto", enabled=True),
            WatchItem(keyword="赘婿", save_path="/allowed", source="pansou", enabled=False),
        ])
        stats = {
            "庆余年": {"baseline": 2, "created": 3, "pending": 1, "failed": 0},
            "赘婿": {"baseline": 1, "created": 0, "pending": 0, "failed": 2},
        }
        client = self._build(config, stats=stats)
        content = asyncio.run(client.tools["list_watch"].handler(origin="ilink:u")).content
        self.assertIn("已配置的追更项", content)
        self.assertIn("庆余年 | 启用 | 保存到 /allowed | 来源 auto | 基线 2 已建 3 待转存 1 失败 0", content)
        self.assertIn("赘婿 | 停用 | 保存到 /allowed | 来源 pansou | 基线 1 已建 0 待转存 0 失败 2", content)

    def test_move_file_rejects_outside_whitelist_without_drive_call(self):
        drive = self.FakeDrive({})
        client = self._build(self._config(), drive=drive)
        result = asyncio.run(client.tools["move_file"].handler(
            path="/other/a.mkv", target="/allowed", origin="ilink:u",
        ))
        self.assertIn("允许根目录", result.content)
        self.assertEqual(drive.calls, [])

    def test_move_file_moves_inside_whitelist(self):
        source = self._item("/allowed/a.mkv", "f1")
        target = self._item("/allowed/dest", "d1", is_dir=True)
        drive = self.FakeDrive({source.path: source, target.path: target})
        client = self._build(self._config(), drive=drive)
        result = asyncio.run(client.tools["move_file"].handler(
            path=source.path, target=target.path, origin="ilink:u",
        ))
        self.assertIn("已将文件", result.content)
        self.assertIn("移动到 /allowed/dest", result.content)
        self.assertIn(("move", ["f1"], "fid:/allowed/dest"), drive.calls)

    def test_rename_file_rejects_outside_whitelist_without_drive_call(self):
        drive = self.FakeDrive({})
        client = self._build(self._config(), drive=drive)
        result = asyncio.run(client.tools["rename_file"].handler(
            path="/other/a.mkv", new_name="b.mkv", origin="ilink:u",
        ))
        self.assertIn("允许根目录", result.content)
        self.assertEqual(drive.calls, [])

    def test_rename_file_renames_inside_whitelist(self):
        source = self._item("/allowed/a.mkv", "f1")
        drive = self.FakeDrive({source.path: source})
        client = self._build(self._config(), drive=drive)
        result = asyncio.run(client.tools["rename_file"].handler(
            path=source.path, new_name="b.mkv", origin="ilink:u",
        ))
        self.assertIn("重命名为 b.mkv", result.content)
        self.assertIn(("rename", "f1", "b.mkv"), drive.calls)

    def test_scan_junk_is_read_only(self):
        items = [
            self._item("/allowed/a.nfo", "j1", size=10),
            self._item("/allowed/b.mp4", "j2", size=20),
        ]
        root = self._item("/allowed", "root", is_dir=True)
        drive = self.FakeDrive({root.path: root})
        client = self._build(
            self._config(), drive=drive,
            list_drive_dir=lambda _drive, _path: ("root", items),
        )
        result = asyncio.run(client.tools["scan_junk"].handler(path="/allowed", origin="ilink:u"))
        self.assertIn("1 个垃圾文件", result.content)
        self.assertIn("10 B", result.content)
        self.assertIn("只读扫描", result.content)
        self.assertFalse(any(call[0] in ("delete", "delete_sync") for call in drive.calls))

    def test_system_prompt_documents_all_tools_and_safety_rules(self):
        client = self._build(self._config())
        for name in (
            "search_resource", "save_resource", "list_drive", "request_delete", "share_file",
            "list_watch", "add_watch", "remove_watch", "run_follow", "move_file", "copy_file",
            "rename_file", "scan_junk",
        ):
            self.assertIn(name, client.system_prompt)
        self.assertIn("13 个工具", client.system_prompt)
        self.assertIn("二次确认", client.system_prompt)
        self.assertIn("scan_junk 只读", client.system_prompt)
        self.assertIn("origin", client.system_prompt)


if __name__ == "__main__":
    unittest.main()
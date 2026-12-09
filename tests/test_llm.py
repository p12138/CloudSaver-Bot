"""LLM client, tool loop, session memory, and IM trigger-boundary tests."""

import asyncio
import json
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import serve
from csw.config import AppConfig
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
        }
        self.assertEqual(set(tools), set(expected))
        for name, params in expected.items():
            self.assertEqual(set(tools[name].parameters.get("properties") or {}), params,
                             f"{name} 的 schema 参数必须精确匹配")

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


if __name__ == "__main__":
    unittest.main()
import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from csw.im.accounts import AccountStore
from csw.im.ilink import Account, ILinkClient, ILinkError, StaleTokenError
from csw.im.service import ImService, split_text


class FakeTimeout(Exception):
    pass


class FakeHttpError(Exception):
    pass


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise FakeHttpError(f"HTTP {self.status_code}")


class FakeAsyncClient:
    calls = []
    next_response = FakeResponse({"ret": 0, "errcode": 0})
    next_exception = None

    def __init__(self, *args, **kwargs):
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def aclose(self):
        self.closed = True

    async def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if self.next_exception:
            exc, self.next_exception = self.next_exception, None
            raise exc
        return self.next_response

    async def post(self, url, **kwargs):
        return await self.request("POST", url, **kwargs)

    async def get(self, url, **kwargs):
        return await self.request("GET", url, **kwargs)


class FakeHttpx:
    AsyncClient = FakeAsyncClient
    TimeoutException = FakeTimeout
    HTTPError = FakeHttpError


class ILinkClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        FakeAsyncClient.calls = []
        FakeAsyncClient.next_response = FakeResponse({"ret": 0, "errcode": 0})
        FakeAsyncClient.next_exception = None
        self.httpx_patch = patch("csw.im.ilink.httpx", FakeHttpx)
        self.httpx_patch.start()
        self.addCleanup(self.httpx_patch.stop)

    async def test_headers_auth_and_fresh_uin(self):
        client = ILinkClient("https://example", "secret")
        with patch("csw.im.ilink.secrets.randbits", side_effect=[1, 2]):
            await client.send_text("user", "a")
            await client.send_text("user", "b")
        h1 = FakeAsyncClient.calls[0][2]["headers"]
        h2 = FakeAsyncClient.calls[1][2]["headers"]
        self.assertEqual(h1["AuthorizationType"], "ilink_bot_token")
        self.assertEqual(h1["Authorization"], "Bearer secret")
        self.assertIn("X-WECHAT-UIN", h1)
        self.assertNotEqual(h1["X-WECHAT-UIN"], h2["X-WECHAT-UIN"])
        self.assertEqual(FakeAsyncClient.calls[0][2]["json"]["base_info"]["channel_version"], "0.1.0")
        await client.aclose()

    async def test_fetch_qrcode_truncates_tokens_to_ten(self):
        FakeAsyncClient.next_response = FakeResponse({"qrcode": "q", "qrcode_img_content": "url"})
        result = await ILinkClient.fetch_qrcode([f"t{i}" for i in range(12)])
        body = FakeAsyncClient.calls[-1][2]["json"]
        self.assertEqual(result["qrcode"], "q")
        self.assertEqual(len(body["local_token_list"]), 10)

    async def test_qr_poll_returns_status_and_network_error_as_wait(self):
        FakeAsyncClient.next_response = FakeResponse({"status": "scaned"})
        self.assertEqual(await ILinkClient.poll_qr_status("q"), {"status": "scaned"})
        FakeAsyncClient.next_exception = FakeHttpError("offline")
        self.assertEqual(await ILinkClient.poll_qr_status("q"), {"status": "wait"})

    async def test_updates_timeout_returns_empty(self):
        FakeAsyncClient.next_exception = FakeTimeout("timeout")
        client = ILinkClient("https://example", "secret")
        self.assertEqual(await client.get_updates("cursor"), {"ret": 0, "msgs": [], "get_updates_buf": ""})
        await client.aclose()

    async def test_send_text_success_and_stale_token(self):
        client = ILinkClient("https://example", "secret")
        await client.send_text("user", "ok", "ctx")
        msg = FakeAsyncClient.calls[-1][2]["json"]["msg"]
        self.assertEqual(msg["context_token"], "ctx")
        FakeAsyncClient.next_response = FakeResponse({"ret": 0, "errcode": -14})
        with self.assertRaises(StaleTokenError):
            await client.send_text("user", "stale")
        await client.aclose()


class AccountStoreTests(unittest.TestCase):
    def test_roundtrip_atomic_and_token_redacted_from_repr(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "nested" / "accounts.json"
            store = AccountStore(path)
            account = Account("bot", "SECRET_TOKEN", user_id="user", context_token="SECRET_CONTEXT")
            with patch("csw.im.accounts.os.replace", wraps=__import__("os").replace) as replace:
                store.save([account])
                replace.assert_called_once()
            loaded = store.load()[0]
            self.assertEqual(loaded.token, "SECRET_TOKEN")
            self.assertNotIn("SECRET_TOKEN", repr(loaded))
            self.assertNotIn("SECRET_CONTEXT", repr(loaded))
            self.assertEqual(store.tokens(), ["SECRET_TOKEN"])
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["version"], 1)


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_duplicate_message_is_delivered_once_and_large_text_splits(self):
        with tempfile.TemporaryDirectory() as temp:
            store = AccountStore(Path(temp) / "accounts.json")
            account = Account("bot", "token", user_id="user")
            store.upsert(account)
            calls = []
            stop = asyncio.Event()

            class FakeClient:
                def __init__(self, *_args, **_kwargs):
                    self.polls = 0

                async def notify_start(self):
                    pass

                async def notify_stop(self):
                    pass

                async def aclose(self):
                    pass

                async def get_updates(self, *_args, **_kwargs):
                    self.polls += 1
                    if self.polls == 2:
                        stop.set()
                    return {"get_updates_buf": str(self.polls), "msgs": [{
                        "from_user_id": "user", "context_token": "ctx", "message_id": "same",
                        "create_time_ms": 123, "message_type": 1,
                        "item_list": [{"type": 1, "text_item": {"text": "hello"}}],
                    }]}

                async def send_text(self, *args):
                    calls.append(args)

            async def on_message(_account, inbound):
                calls.append(inbound.message_id)
                return ["pong"]

            service = ImService(store, on_message, client_factory=FakeClient)
            await service.run(stop)
            self.assertEqual(calls.count("same"), 1)
            self.assertEqual(sum(1 for entry in calls if isinstance(entry, tuple)), 1)
            self.assertEqual(store.load()[0].context_token, "ctx")
        chunks = split_text("x" * 4000)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 3800 for chunk in chunks))

    async def test_run_waits_for_account_then_serves_it(self):
        """先起服务、后扫码绑定也要能用：没账号时等，账号落盘后自动接起来。"""
        with tempfile.TemporaryDirectory() as temp:
            store = AccountStore(Path(temp) / "accounts.json")
            events = []
            stop = asyncio.Event()

            class FakeClient:
                def __init__(self, *_args, **_kwargs):
                    pass

                async def notify_start(self):
                    events.append("start")

                async def notify_stop(self):
                    pass

                async def aclose(self):
                    pass

                async def get_updates(self, *_args, **_kwargs):
                    stop.set()
                    return {"get_updates_buf": "1", "msgs": []}

            async def on_message(_account, _inbound):
                return []

            service = ImService(store, on_message, client_factory=FakeClient)
            task = asyncio.create_task(service.run(stop, idle_poll=0.01))

            await asyncio.sleep(0.05)
            self.assertEqual(events, [])  # 没账号时不应该起客户端
            self.assertFalse(task.done())

            store.upsert(Account("bot", "token", user_id="user"))
            await asyncio.wait_for(task, timeout=3)
            self.assertEqual(events, ["start"])


class ImportAstrBotTests(unittest.TestCase):
    def test_imports_expected_fields(self):
        from serve import import_astrbot

        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "cmd_config.json"
            source.write_text(json.dumps({"platform": [{
                "type": "weixin_oc", "weixin_oc_token": "t",
                "weixin_oc_account_id": "bot@im.bot", "weixin_oc_base_url": "https://ilink.example/",
                "weixin_oc_sync_buf": "cursor", "weixin_oc_context_tokens": {"user@im.wechat": "ctx"},
            }]}), encoding="utf-8")
            store = AccountStore(Path(temp) / "data" / "accounts.json")
            imported = import_astrbot(source, store)
            self.assertEqual(len(imported), 1)
            account = store.load()[0]
            self.assertEqual((account.bot_id, account.token, account.base_url, account.cursor, account.context_token),
                             ("bot@im.bot", "t", "https://ilink.example", "cursor", "ctx"))
            self.assertEqual(account.user_id, "user@im.wechat")

    def test_cli_import_then_list_and_empty_list(self):
        from serve import main

        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "config.json"
            config.write_text("{}", encoding="utf-8")
            source = Path(temp) / "cmd_config.json"
            source.write_text(json.dumps({"platform": [{
                "type": "weixin_oc", "weixin_oc_token": "token",
                "weixin_oc_account_id": "bot@im.bot", "weixin_oc_context_tokens": {"user": "ctx"},
            }]}), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(["list", "--config", str(config)]), 0)
            self.assertIn("还没有绑定任何微信", output.getvalue())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["import-astrbot", "--config", str(config)]), 1)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["import-astrbot", "--config", str(config), "--source", str(source)]), 0)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(["list", "--config", str(config)]), 0)
            self.assertIn("bot@im.bot", output.getvalue())


if __name__ == "__main__":
    unittest.main()

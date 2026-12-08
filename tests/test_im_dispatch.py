import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import serve
from csw.commands import install_all
from csw.router import Router


class ImDispatchTests(unittest.TestCase):
    def test_install_all_registers_write_commands_and_cleanup_order(self):
        router = Router({}, lambda: None)
        install_all(router)
        names = [entry[0] for entry in router._handlers]
        self.assertIn("save_share", names)
        self.assertIn("follow", names)
        self.assertIn("number", names)
        self.assertLess(names.index("number"), names.index("delete_number"))

    def test_service_dispatches_save_command_to_router(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = SimpleNamespace(
                source_path=str(Path(tmp) / "config.json"),
                watch=SimpleNamespace(state_file="data/state.json"),
                im=SimpleNamespace(allow_from=["user"], base_url="https://example.test"),
            )
            captured = {}

            class FakeRouter:
                async def handle(self, text, ctx):
                    captured["text"] = text
                    captured["ctx"] = ctx
                    return SimpleNamespace(parts=[SimpleNamespace(kind="text", payload="saved")])

            class FakeService:
                def __init__(self, _store, callback, **_kwargs):
                    self.callback = callback

                async def run(self, _stop):
                    account = SimpleNamespace(user_id="user", bot_id="bot", note="note")
                    inbound = SimpleNamespace(user_id="user", text="/保存 https://pan.quark.cn/s/AbCd1234")
                    captured["result"] = await self.callback(account, inbound)

            with patch.object(serve, "build_mods", return_value={}), \
                 patch.object(serve, "Router", return_value=FakeRouter()), \
                 patch.object(serve, "install_all"), \
                 patch.object(serve, "ImService", FakeService):
                asyncio.run(serve._run_service(config, object()))

            self.assertEqual(captured["text"], "/保存 https://pan.quark.cn/s/AbCd1234")
            self.assertEqual(captured["ctx"].channel, "ilink")
            self.assertEqual(captured["ctx"].origin, "ilink:user")
            self.assertEqual(captured["result"], ["saved"])


class DriveClientTests(unittest.IsolatedAsyncioTestCase):
    """个人微信模式不该再被 qas 绑死：cookie 走统一取值入口。"""

    async def test_uses_unified_cookie_source(self):
        built = []

        class FakeDrive:
            def __init__(self, cookie):
                built.append(cookie)

        class FakeError(RuntimeError):
            pass

        mods = {
            "quark_cookie": lambda cfg, m: "cookie-abc",
            "QuarkDrive": FakeDrive,
            "DriveError": FakeError,
        }
        drive = await serve.make_drive_client(SimpleNamespace(), mods)
        self.assertIsInstance(drive, FakeDrive)
        self.assertEqual(built, ["cookie-abc"])

    async def test_no_cookie_raises_friendly_error(self):
        class FakeError(RuntimeError):
            pass

        mods = {
            "quark_cookie": lambda cfg, m: "",
            "QuarkDrive": object,
            "DriveError": FakeError,
        }
        with self.assertRaises(FakeError) as ctx:
            await serve.make_drive_client(SimpleNamespace(), mods)
        self.assertIn("search.quark_cookie", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

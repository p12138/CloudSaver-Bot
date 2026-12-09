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

                async def run(self, _stop, only_bots=None):
                    captured["only_bots"] = only_bots
                    account = SimpleNamespace(user_id="user", bot_id="bot", note="note")
                    inbound = SimpleNamespace(user_id="user", text="/保存 https://pan.quark.cn/s/AbCd1234")
                    captured["result"] = await self.callback(account, inbound)

            with patch.object(serve, "build_mods", return_value={}), \
                 patch.object(serve, "Router", return_value=FakeRouter()), \
                 patch.object(serve, "install_all"), \
                 patch.object(serve, "ImService", FakeService):
                asyncio.run(serve._run_service(config, object(), ["bot-a"]))

            self.assertEqual(captured["text"], "/保存 https://pan.quark.cn/s/AbCd1234")
            self.assertEqual(captured["ctx"].channel, "ilink")
            self.assertEqual(captured["ctx"].origin, "ilink:user")
            self.assertEqual(captured["result"], ["saved"])
            self.assertEqual(captured["only_bots"], ["bot-a"])



class HelpTextTests(unittest.TestCase):
    def test_help_text_is_natural_language_first(self):
        self.assertIn("直接说话就行", serve.HELP_TEXT)
        for example in (
            "我想看流浪地球2", "保存第2个", "删掉网盘里的 xxx 会跟你确认",
            "分享 xxx", "看看网盘目录", "把 xx 移到 xx", "追更 庆余年",
            "马上追更一遍", "看看有什么垃圾文件",
        ):
            self.assertIn(example, serve.HELP_TEXT)
        self.assertIn("中文快捷词", serve.HELP_TEXT)
        self.assertIn("目录、追更列表、追更状态、清理、取消", serve.HELP_TEXT)
        self.assertNotIn("/搜索", serve.HELP_TEXT)


class RunFilterTests(unittest.IsolatedAsyncioTestCase):
    """同一个 bot 只能有一个进程拉消息，所以 run 必须支持收窄范围。"""

    async def test_only_bots_skips_other_accounts(self):
        from csw.im.ilink import Account
        from csw.im.service import ImService

        class FakeStore:
            def load(self):
                return [
                    Account(bot_id="a@im.bot", token="t1", base_url="https://x", user_id="u1"),
                    Account(bot_id="b@im.bot", token="t2", base_url="https://x", user_id="u2"),
                ]

        seen = []
        service = ImService(FakeStore(), lambda _account, _inbound: None)
        stop = asyncio.Event()

        async def fake_run_account(account, _stop):
            seen.append(account.bot_id)
            stop.set()  # 跑一轮就停，避免真的去轮询

        service._safe_run_account = fake_run_account
        await service.run(stop, only_bots=["b@im.bot"])
        self.assertEqual(seen, ["b@im.bot"])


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

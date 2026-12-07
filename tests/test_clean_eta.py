import re
import unittest
from types import SimpleNamespace
from unittest import mock

from csw.clean import CLEAN_PROGRESS_PATTERN, estimate_delete_seconds, eta_text
from csw.cleanflow import CleanFlow
from csw.commands.cleanflow import register_cleanflow
from csw.router import Context, Router


class CleanEtaTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_router_progress_handler_reports_delete_status(self):
        cfg = SimpleNamespace(manage=SimpleNamespace(state_ttl_seconds=600))
        from csw.clean import parse_clean_depth, parse_clean_ext
        mods = {"estimate_delete_seconds": estimate_delete_seconds, "eta_text": eta_text,
                "parse_clean_depth": parse_clean_depth, "parse_clean_ext": parse_clean_ext}
        router = Router(mods, lambda: cfg)
        register_cleanflow(router)
        flow = router.clean_flow
        flow.states["u"] = {"status": "deleting", "progress": {
            "done": 12, "total": 45, "fail": 1, "started_at": 100.0,
        }}
        with mock.patch("csw.cleanflow.time.time", return_value=220.0):
            reply = await router.handle("清理进度", Context("u", "test", origin="u"))
        self.assertEqual(reply.texts(), ["已删 12/45（失败 1），已跑 2 分钟，还要 约 60 秒。"])


if __name__ == "__main__":
    unittest.main()

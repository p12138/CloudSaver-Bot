import asyncio
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from csw.commands.write import follow_once, register_write
from csw.router import Context, Router
from csw.runtime import build_mods


class QasError(Exception):
    pass


class SaveError(RuntimeError):
    pass


class FakeSaver:
    calls = []
    result = None
    error = None

    def __init__(self, cookie):
        self.cookie = cookie

    def save(self, url, parent, folder, **kwargs):
        type(self).calls.append((url, parent, folder, kwargs))
        if self.error:
            raise self.error
        return self.result


class FakeQas:
    tasks = []
    suggestions_data = []
    run_error = None
    run_count = 0
    adds = []

    def __init__(self, *_):
        pass

    def list_tasks(self):
        return list(self.tasks)

    def add_task(self, **kwargs):
        self.adds.append(kwargs)
        self.tasks.append({"taskname": kwargs["taskname"]})

    def run_now(self, name):
        type(self).run_count += 1
        if self.run_error:
            raise self.run_error
        return SimpleNamespace(lines=["执行完成"], files=["/影视/a.mp4"])

    def suggestions(self, _keyword):
        return list(self.suggestions_data)


class FakeStore:
    def __init__(self, _path):
        self.records = {}

    def items(self, _keyword):
        return {}

    def mark(self, keyword, uid, **values):
        self.records[uid] = {"keyword": keyword, **values}

    def save(self):
        pass

    def touch(self, _keyword):
        pass


@contextmanager
def fake_lock(*_args, **_kwargs):
    yield


class WriteCommandsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        FakeQas.tasks = []
        FakeQas.suggestions_data = []
        FakeQas.run_error = None
        FakeQas.run_count = 0
        FakeQas.adds = []
        FakeSaver.calls = []
        FakeSaver.error = None
        FakeSaver.result = SimpleNamespace(
            folder="/media/任务", files=["a.mp4"], added=1, skipped=2, pending=0,
            summary=lambda: "目录 /media/任务：新增 1 个文件，跳过已存在的 2 个",
        )
        self.manifests = []
        self.config = SimpleNamespace(
            qas=SimpleNamespace(base_url="http://qas", token="token"),
            search=SimpleNamespace(sources=["qas"], pansou_base_url="", pansou_timeout=20, pansou_refresh=False, quark_cookie=""),
            save=SimpleNamespace(engine="qas", max_wait=30, batch_size=50, max_depth=3),
            cloudsaver=SimpleNamespace(enabled=False, base_url="", username="", password=""),
            watch=SimpleNamespace(state_file=str(Path(self.tmp.name) / "state.json"), task_enddate_days=0,
                                  items=[SimpleNamespace(keyword="剧名", save_path="/media", max_new_per_run=1)]),
            filter=SimpleNamespace(require_title_match=False, max_age_days=0, dedupe_by_title=False),
            source_path=str(Path(self.tmp.name) / "config.json"),
        )
        mods = build_mods(Path(self.tmp.name), extras={
            "QasClient": FakeQas, "QasError": QasError, "StateStore": FakeStore,
            "state_lock": fake_lock,
            "QuarkSaver": FakeSaver, "SaveError": SaveError,
            "quark_cookie": lambda _cfg, _mods: "cookie",
            "ManifestStore": lambda _root: SimpleNamespace(save=lambda *args: self.manifests.append(args)),
            "manifest_root": Path(self.tmp.name) / "manifests",
        })
        self.router = Router(mods, lambda: self.config)
        register_write(self.router)
        self.ctx = Context("u1", "test")

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, text):
        return asyncio.run(self.router.handle(text, self.ctx))

    def test_save_success_includes_savepath_and_receipt(self):
        reply = self.call("/保存 https://pan.quark.cn/s/AbCd1234 My Task")
        self.assertIn("保存目录：/media/My Task", reply.texts()[0])
        self.assertIn("执行完成", reply.texts()[0])
        self.assertEqual(len(self.manifests), 1)

    def test_existing_task_does_not_run_again(self):
        FakeQas.tasks = [{"taskname": "AbCd1234"}]
        reply = self.call("/保存 https://pan.quark.cn/s/AbCd1234")
        self.assertIn("未重复创建", reply.texts()[0])
        self.assertEqual(FakeQas.run_count, 0)

    def test_run_now_qas_error_keeps_exact_message(self):
        FakeQas.run_error = QasError("暂时失败")
        reply = self.call("/保存 https://pan.quark.cn/s/AbCd1234")
        self.assertEqual(reply.texts()[0], "任务“AbCd1234”已创建；立即触发失败（暂时失败），后续由 qas 定时执行。")

    def test_invalid_share_url_returns_usage(self):
        reply = self.call("/保存 https://example.com/not-quark")
        self.assertEqual(reply.texts()[0], "用法：/保存 <夸克分享链接> [任务名]")

    def test_follow_quota_and_statistics(self):
        self.config.watch.items[0].max_new_per_run = 1
        FakeQas.suggestions_data = [
            SimpleNamespace(uid="a", title="剧名 第一集", url="https://pan.quark.cn/s/aaaa1111", published="2026-01-01"),
            SimpleNamespace(uid="b", title="剧名 第二集", url="https://pan.quark.cn/s/bbbb2222", published="2026-01-02"),
        ]
        reply = self.call("/追更 剧名")
        text = reply.texts()[0]
        self.assertIn("搜索到 2 条，新增资源 2 条", text)
        self.assertIn("已建任务 1 个", text)
        self.assertIn("超配额待下轮 1 个", text)

    def test_follow_once_is_shared_entrypoint(self):
        FakeQas.suggestions_data = [
            SimpleNamespace(uid="a", title="剧名 第一集", url="https://pan.quark.cn/s/aaaa1111", published="2026-01-01"),
        ]
        result = asyncio.run(follow_once(SimpleNamespace(mods=self.router.mods), self.config, "剧名"))
        self.assertIn("已建任务 1 个", result)

    def test_follow_require_title_match_filters_candidates(self):
        self.config.filter.require_title_match = True
        FakeQas.suggestions_data = [
            SimpleNamespace(uid="a", title="剧名资源", url="u1", published=""),
            SimpleNamespace(uid="b", title="无关资源", url="u2", published=""),
        ]
        reply = self.call("/追更 剧名")
        self.assertIn("新增资源 1 条", reply.texts()[0])
        self.assertEqual(len(FakeQas.adds), 1)

    def test_number_saves_current_page_entry(self):
        self.router.state(self.ctx)["pending"] = {"created": 9999999999, "entries": [
            {"title": "第一部", "url": "https://pan.quark.cn/s/aaaa1111"},
            {"title": "当前页作品", "url": "https://pan.quark.cn/s/bbbb2222"},
        ], "page": 1}
        self.router.mods["PAGE_SIZE"] = 1
        self.router.mods["page_entries"] = lambda entries, page: entries[page:page + 1]
        reply = self.call("1")
        self.assertIn("当前页作品", reply.texts()[0])
        self.assertEqual(FakeQas.adds[0]["taskname"], "当前页作品")

    def test_expiration_tombstone_blocks_stale_number(self):
        self.router.mark_pending_expired(self.ctx.user_id)
        reply = self.call("1")
        self.assertIn("之前的搜索结果已过期", reply.texts()[0])
        self.assertEqual(FakeQas.adds, [])

    def test_pending_delete_leaves_number_unhandled_by_save(self):
        self.router.state(self.ctx)["pending_delete"] = {"candidates": [{"taskname": "x"}]}
        self.router.state(self.ctx)["pending"] = {"created": 9999999999, "entries": [], "page": 0}
        self.assertIsNone(self.call("1"))

    def test_number_out_of_range_reports_current_page(self):
        self.router.state(self.ctx)["pending"] = {"created": 9999999999, "entries": [{"title": "only", "url": "x"}], "page": 0}
        self.assertEqual(self.call("2").texts()[0], "当前页只有 1-1 号。")

    def test_number_uses_quark_engine_and_clears_pending(self):
        self.config.save.engine = "quark"
        self.router.state(self.ctx)["pending"] = {"created": 9999999999, "entries": [
            {"title": "当前页作品", "url": "https://pan.quark.cn/s/bbbb2222"},
        ], "page": 0}
        reply = self.call("1")
        self.assertIn("已保存「当前页作品」", reply.texts()[0])
        self.assertIn("新增 1 个文件", reply.texts()[0])
        url, parent, folder, kwargs = FakeSaver.calls[0]
        self.assertEqual((url, parent, folder), ("https://pan.quark.cn/s/bbbb2222", "/media", "当前页作品"))
        self.assertEqual(kwargs["max_wait"], 30)
        self.assertNotIn("pending", self.router.state(self.ctx))
        self.assertEqual(len(self.manifests), 1)
        self.assertEqual(FakeQas.adds, [])

    def test_number_keeps_pending_when_quark_save_fails(self):
        self.config.save.engine = "quark"
        FakeSaver.error = SaveError("转存失败：分享链接已失效")
        self.router.state(self.ctx)["pending"] = {"created": 9999999999, "entries": [
            {"title": "当前页作品", "url": "https://pan.quark.cn/s/bbbb2222"},
        ], "page": 0}
        reply = self.call("1")
        self.assertIn("保存失败：转存失败：分享链接已失效", reply.texts()[0])
        self.assertIn("pending", self.router.state(self.ctx))

    def test_quark_engine_without_cookie_reports_hint(self):
        self.config.save.engine = "quark"
        self.router.mods["quark_cookie"] = lambda _cfg, _mods: ""
        self.router.state(self.ctx)["pending"] = {"created": 9999999999, "entries": [
            {"title": "当前页作品", "url": "https://pan.quark.cn/s/bbbb2222"},
        ], "page": 0}
        reply = self.call("1")
        self.assertIn("没有可用的夸克 cookie", reply.texts()[0])
        self.assertEqual(FakeSaver.calls, [])


if __name__ == "__main__":
    unittest.main()

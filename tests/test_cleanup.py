import asyncio
import time
import unittest
from types import SimpleNamespace

from csw.commands.cleanup import match_tasks, register_cleanup
from csw.router import Context, Router


class FakeQas:
    def __init__(self, tasks):
        self.tasks = tasks
        self.deleted = []

    def list_tasks(self):
        return list(self.tasks)

    def delete_task(self, taskname):
        self.deleted.append(taskname)
        self.tasks = [task for task in self.tasks if task["taskname"] != taskname]
        return True


class FakeNetdiskError(RuntimeError):
    def __init__(self, message, not_found=False):
        super().__init__(message)
        self.not_found = not_found


class FakeNetdisk:
    def __init__(self):
        self.deleted = []

    def delete(self, path):
        self.deleted.append(path)
        if path == "/影视/bad.mp4":
            raise FakeNetdiskError("permission denied")
        if path == "/影视/missing.mp4":
            raise FakeNetdiskError("not found", not_found=True)


class FakeManifestStore:
    def __init__(self, manifests):
        self.manifests = manifests
        self.removed = []

    def load(self, taskname):
        return self.manifests.get(taskname)

    def remove(self, taskname):
        self.removed.append(taskname)
        return self.manifests.pop(taskname, None) is not None


class CleanupCommandTests(unittest.TestCase):
    def setUp(self):
        self.tasks = [
            {"taskname": "痞子无间道", "savepath": "/影视"},
            {"taskname": "痞子无间道 2024 完整版", "savepath": "/影视"},
            {"taskname": "空枪", "savepath": "/影视"},
        ]
        self.qas = FakeQas(list(self.tasks))
        self.netdisk = FakeNetdisk()
        self.manifests = {
            "痞子无间道": {"taskname": "痞子无间道", "files": ["/影视/a.mp4", "/影视/b.mp4"]},
            "空枪": {"taskname": "空枪", "files": ["/影视/a.mp4"]},
        }
        self.manifest_store = FakeManifestStore(self.manifests)
        config = SimpleNamespace(qas=SimpleNamespace(base_url="", token=""))
        mods = {
            "QasClient": lambda *args: self.qas,
            "NetdiskClient": lambda *args: self.netdisk,
            "NetdiskError": FakeNetdiskError,
            "ManifestStore": lambda root: self.manifest_store,
            "manifest_root": "/tmp/manifests",
        }
        self.router = Router(mods, lambda: config)
        register_cleanup(self.router)
        self.ctx = Context("user", "cli")

    def handle(self, text):
        return asyncio.run(self.router.handle(text, self.ctx))

    def test_no_match_slash_command_lists_tasks(self):
        reply = self.handle("删任务 不存在")
        self.assertIn("没有匹配的任务。现有任务：", reply.texts()[0])
        self.assertIn("- 空枪", reply.texts()[0])

    def test_no_match_natural_language_is_unclaimed(self):
        self.assertIsNone(self.handle("删掉不存在的剧"))

    def test_multiple_matches_present_numbered_choices_and_store_pending(self):
        reply = self.handle("删剧 痞子无间道")
        self.assertIn("- 1. 痞子无间道", reply.texts()[0])
        self.assertIn("- 2. 痞子无间道 2024 完整版", reply.texts()[0])
        self.assertEqual(len(self.router.state(self.ctx)["pending_delete"]["candidates"]), 2)
        selected = self.handle("2")
        self.assertIn("任务：痞子无间道 2024 完整版", selected.texts()[0])

    def test_preview_does_not_delete_anything(self):
        reply = self.handle("删剧 空枪")
        self.assertIn("文件：1 个（清单记录）", reply.texts()[0])
        self.assertEqual(self.netdisk.deleted, [])
        self.assertEqual(self.qas.deleted, [])

    def test_confirm_delete_task_only_removes_task_and_manifest(self):
        self.handle("删任务 空枪")
        reply = self.handle("确认删任务")
        self.assertIn("网盘文件保留", reply.texts()[0])
        self.assertEqual(self.qas.deleted, ["空枪"])
        self.assertEqual(self.netdisk.deleted, [])
        self.assertIn("空枪", self.manifest_store.removed)

    def test_confirm_delete_drama_removes_manifest_files_and_task(self):
        reply = self.handle("删剧 痞子无间道")
        self.assertIn("找到多个匹配", reply.texts()[0])
        self.handle("1")
        self.handle("确认删剧")
        self.assertEqual(self.netdisk.deleted, ["/影视/a.mp4", "/影视/b.mp4"])
        self.assertEqual(self.qas.deleted, ["痞子无间道"])
        self.assertIn("痞子无间道", self.manifest_store.removed)

    def test_confirm_drama_without_manifest_only_deletes_task(self):
        self.manifests.pop("空枪")
        preview = self.handle("删剧 空枪")
        self.assertIn("没有保存清单", preview.texts()[0])
        reply = self.handle("确认删剧")
        self.assertIn("没有文件清单，已只删除任务", reply.texts()[0])
        self.assertEqual(self.netdisk.deleted, [])
        self.assertEqual(self.qas.deleted, ["空枪"])

    def test_one_file_failure_does_not_stop_other_deletions(self):
        self.manifests["空枪"]["files"] = ["/影视/a.mp4", "/影视/bad.mp4", "/影视/c.mp4"]
        self.handle("删剧 空枪")
        reply = self.handle("确认删剧")
        self.assertIn("文件清理成功 2 个、失败 1 个", reply.texts()[0])
        self.assertEqual(len(self.netdisk.deleted), 3)
        self.assertEqual(self.qas.deleted, ["空枪"])

    def test_not_found_file_is_skipped_without_counting_failure(self):
        self.manifests["空枪"]["files"] = ["/影视/missing.mp4", "/影视/a.mp4"]
        self.handle("删剧 空枪")
        reply = self.handle("确认删剧")
        self.assertIn("清理 1 个文件（0 个失败）", reply.texts()[0])

    def test_pending_delete_expires_after_five_minutes(self):
        self.router.state(self.ctx)["pending_delete"] = {"created": time.time() - 301}
        self.router.prune(time.time())
        self.assertNotIn("pending_delete", self.router.state(self.ctx))

    def test_task_matching_normalizes_whitespace_width_and_case(self):
        tasks = [{"taskname": "ＭＯＶＩＥ 2024"}]
        self.assertEqual(match_tasks(tasks, "movie2024"), tasks)


if __name__ == "__main__":
    unittest.main()

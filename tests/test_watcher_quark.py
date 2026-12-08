import unittest
from types import SimpleNamespace

from csw.quark_save import SaveError
from csw.quark_save import SaveResult
from watcher import build_savepath, compute_enddate, save_one


class FakeSaver:
    def __init__(self, cookie):
        self.cookie = cookie
        self.calls = []
        self.error = None
        self.result = None

    def save(self, url, save_path, taskname, **kwargs):
        self.calls.append((url, save_path, taskname, kwargs))
        if self.error is not None:
            raise self.error
        return self.result


class FakeQas:
    def __init__(self, tasks=(), error=None):
        self.tasks = list(tasks)
        self.error = error
        self.add_calls = []

    def list_tasks(self):
        return self.tasks

    def add_task(self, **kwargs):
        self.add_calls.append(kwargs)
        if self.error is not None:
            raise self.error


def make_cfg(engine="quark"):
    return SimpleNamespace(
        save=SimpleNamespace(engine=engine, max_wait=90, batch_size=50, max_depth=3),
        qas=SimpleNamespace(base_url="", token=""),
        watch=SimpleNamespace(items=[], task_enddate_days=0),
    )


WATCH = SimpleNamespace(keyword="赘婿", save_path="/来自：分享/影视")
ITEM = SimpleNamespace(uid="abcdef123456", title="赘婿 第1集", url="https://pan.quark.cn/s/aaa")


class SaveOneQuarkTest(unittest.TestCase):
    def test_quark_without_cookie(self):
        mods = {"quark_cookie": lambda cfg, mods: ""}
        status, note = save_one(make_cfg(), mods, WATCH, ITEM)
        self.assertEqual(status, "failed")
        self.assertIn("cookie", note)

    def test_quark_success(self):
        saver = FakeSaver("k=v")
        saver.result = SaveResult(folder="/a/b", added=2, files=["x"])
        mods = {
            "quark_cookie": lambda cfg, mods: "k=v",
            "QuarkSaver": lambda cookie: saver,
            "SaveError": SaveError,
        }
        status, note = save_one(make_cfg(), mods, WATCH, ITEM)
        self.assertEqual(status, "created")
        self.assertIn("/a/b", note)
        self.assertEqual(len(saver.calls), 1)
        url, save_path, taskname, kwargs = saver.calls[0]
        self.assertEqual(url, ITEM.url)
        self.assertEqual(save_path, WATCH.save_path)
        self.assertEqual(taskname, ITEM.title)
        self.assertEqual(kwargs["max_wait"], 90)
        self.assertEqual(kwargs["batch_size"], 50)
        self.assertEqual(kwargs["max_depth"], 3)

    def test_quark_skipped(self):
        saver = FakeSaver("k=v")
        saver.result = SaveResult(folder="/a/b", added=0, files=[])
        mods = {
            "quark_cookie": lambda cfg, mods: "k=v",
            "QuarkSaver": lambda cookie: saver,
            "SaveError": SaveError,
        }
        status, note = save_one(make_cfg(), mods, WATCH, ITEM)
        self.assertEqual(status, "skipped")
        self.assertIn("已存在", note)

    def test_quark_exception(self):
        saver = FakeSaver("k=v")
        saver.error = RuntimeError("boom")
        mods = {
            "quark_cookie": lambda cfg, mods: "k=v",
            "QuarkSaver": lambda cookie: saver,
            "SaveError": SaveError,
        }
        status, note = save_one(make_cfg(), mods, WATCH, ITEM)
        self.assertEqual(status, "failed")
        self.assertIn("boom", note)


class SaveOneQasTest(unittest.TestCase):
    def test_qas_created_and_skipped(self):
        cfg = make_cfg("qas")
        taskname = ITEM.title
        expected_path = build_savepath(WATCH.save_path, taskname)
        qas = FakeQas()
        status, note = save_one(cfg, {}, WATCH, ITEM, qas=qas)
        self.assertEqual(status, "created")
        self.assertEqual(note, expected_path)
        self.assertEqual(len(qas.add_calls), 1)

        existing = FakeQas([{"taskname": taskname}])
        status, note = save_one(cfg, {}, WATCH, ITEM, qas=existing)
        self.assertEqual(status, "skipped")
        self.assertEqual(existing.add_calls, [])

    def test_qas_add_task_error(self):
        from csw.qas import QasError

        cfg = make_cfg("qas")
        qas = FakeQas(error=QasError("bad task"))
        status, note = save_one(cfg, {}, WATCH, ITEM, qas=qas)
        self.assertEqual(status, "failed")
        self.assertIn("bad task", note)


if __name__ == "__main__":
    unittest.main()
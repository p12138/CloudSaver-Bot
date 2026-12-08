import unittest

from csw.quark_drive import DriveError, DriveItem
from csw.quark_save import QuarkSaver, SaveError


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class FakeProbe:
    def __init__(self, token=None):
        self.token = token if token is not None else {"stoken": "ST"}

    def _share_token(self, _pwd_id, _url):
        return self.token


class FakeDrive:
    def __init__(self):
        self.tree = {"0": []}
        self.counter = 0
        self.mkdirs = []
        self.waited = []

    def add_dir(self, parent_fid, name):
        self.counter += 1
        fid = f"f{self.counter}"
        self.tree[fid] = []
        self.tree.setdefault(parent_fid, []).append(DriveItem(fid=fid, name=name, is_dir=True, size=0))
        return fid

    def list_dir(self, fid="0"):
        return list(self.tree.get(fid, []))

    def mkdir(self, pdir_fid, name):
        fid = self.add_dir(pdir_fid, name)
        self.mkdirs.append((pdir_fid, name))
        return fid

    def resolve_path(self, path):
        fid = "0"
        for part in [p for p in (path or "").split("/") if p]:
            hit = next((it for it in self.tree.get(fid, []) if it.name == part and it.is_dir), None)
            if hit is None:
                raise DriveError(f"找不到夸克网盘路径：{path}")
            fid = hit.fid
        return fid

    def wait_task(self, task_id, timeout=120.0):
        self.waited.append(task_id)
        return True

    def _request(self, _method, _endpoint, json=None):
        self.deleted = getattr(self, "deleted", [])
        self.deleted.append((json or {}).get("filelist") or [])
        return {}


class FakeSession:
    def __init__(self, share_tree=None, names=None, drive=None, save_error=None, save_payload=None):
        self.share_tree = share_tree or {}
        self.names = names or {}
        self.drive = drive
        self.save_error = save_error
        self.save_payload = save_payload
        self.headers = {}
        self.saves = []
        self.detail_calls = 0

    def get(self, _url, params=None, timeout=None):
        self.detail_calls += 1
        fid = (params or {}).get("pdir_fid", "0")
        entries = self.share_tree.get(fid, [])
        return FakeResponse({"code": 0, "data": {"list": entries, "metadata": {"_total": len(entries)}}})

    def post(self, _url, params=None, json=None, timeout=None):
        self.saves.append(json)
        if self.save_error:
            return FakeResponse({"code": 500, "message": self.save_error})
        if self.save_payload is not None:
            return FakeResponse(self.save_payload)
        if self.drive is not None:
            to_fid = json["to_pdir_fid"]
            for share_fid in json["fid_list"]:
                name = self.names.get(share_fid)
                if name:
                    self.drive.tree.setdefault(to_fid, []).append(
                        DriveItem(fid=f"saved-{share_fid}", name=name, is_dir=False, size=1)
                    )
        return FakeResponse({"code": 0, "data": {"task_id": f"t{len(self.saves)}"}})


def entry(fid, name, is_dir=False, token=None):
    return {"fid": fid, "file_name": name, "dir": 1 if is_dir else 0, "size": 1,
            "share_fid_token": token or f"tok-{fid}"}


class QuarkSaverTests(unittest.TestCase):
    def build(self, share_tree, names=None, drive=None, save_error=None, save_payload=None, token=None):
        saver = QuarkSaver("cookie")
        drive = drive or FakeDrive()
        session = FakeSession(share_tree, names=names, drive=drive,
                              save_error=save_error, save_payload=save_payload)
        saver.probe = FakeProbe(token)
        saver.drive = drive
        saver.session = session
        return saver, drive, session

    def test_first_time_saves_every_root_entry(self):
        share = {"0": [entry("s1", "A.mp4"), entry("s2", "B.mp4")]}
        saver, drive, session = self.build(share, names={"s1": "A.mp4", "s2": "B.mp4"})

        result = saver.save("https://pan.quark.cn/s/abcd1234", "/media", "任务")

        self.assertEqual(result.folder, "/media/任务")
        self.assertEqual(len(session.saves), 1)
        self.assertEqual(session.saves[0]["fid_list"], ["s1", "s2"])
        self.assertEqual(session.saves[0]["stoken"], "ST")
        self.assertEqual(result.added, 2)
        self.assertEqual(result.skipped, 0)
        self.assertIn("新增 2 个文件", result.summary())
        # /media 被逐级创建，目标目录也建了
        self.assertIn(("0", "media"), drive.mkdirs)

    def test_incremental_skips_existing_file(self):
        share = {"0": [entry("s1", "A.mp4"), entry("s3", "C.mp4")]}
        drive = FakeDrive()
        media = drive.add_dir("0", "media")
        target = drive.add_dir(media, "任务")
        drive.tree[target].append(DriveItem(fid="local-a", name="A.mp4", is_dir=False, size=1))
        saver, _, session = self.build(share, names={"s1": "A.mp4", "s3": "C.mp4"}, drive=drive)

        result = saver.save("https://pan.quark.cn/s/abcd1234", "/media", "任务")

        self.assertEqual(session.saves[0]["fid_list"], ["s3"])
        self.assertEqual(result.skipped, 1)
        self.assertEqual(len(session.saves), 1)

    def test_missing_subdir_is_saved_as_a_whole(self):
        share = {"0": [entry("d1", "第01季", is_dir=True)],
                 "d1": [entry("s9", "E01.mp4")]}
        saver, _, session = self.build(share)

        saver.save("https://pan.quark.cn/s/abcd1234", "/media", "任务")

        self.assertEqual(session.saves[0]["fid_list"], ["d1"])
        # 没有递归去拉子目录的文件
        self.assertEqual(session.detail_calls, 1)

    def test_dead_share_raises(self):
        saver, _, _ = self.build({}, token={"alive": False, "note": "分享已失效"})

        with self.assertRaises(SaveError) as ctx:
            saver.save("https://pan.quark.cn/s/abcd1234", "/media", "任务")
        self.assertIn("分享已失效", str(ctx.exception))

    def test_non_quark_url_raises(self):
        saver, _, _ = self.build({})

        with self.assertRaises(SaveError) as ctx:
            saver.save("https://example.com/abc", "/media", "任务")
        self.assertIn("不是夸克分享链接", str(ctx.exception))

    def test_save_api_error_includes_quark_message(self):
        share = {"0": [entry("s1", "A.mp4")]}
        saver, _, _ = self.build(share, save_error="容量不足")

        with self.assertRaises(SaveError) as ctx:
            saver.save("https://pan.quark.cn/s/abcd1234", "/media", "任务")
        self.assertIn("容量不足", str(ctx.exception))

    def test_empty_share_raises_and_removes_folder(self):
        saver, drive, _ = self.build({"0": []})

        with self.assertRaises(SaveError) as ctx:
            saver.save("https://pan.quark.cn/s/abcd1234", "/media", "任务")
        self.assertIn("没有可转存的内容", str(ctx.exception))
        self.assertEqual(len(drive.deleted), 1)

    def test_settled_share_reports_nothing_new(self):
        share = {"0": [entry("s1", "A.mp4")]}
        drive = FakeDrive()
        media = drive.add_dir("0", "media")
        target = drive.add_dir(media, "任务")
        drive.tree[target].append(DriveItem(fid="local-a", name="A.mp4", is_dir=False, size=1))
        saver, _, session = self.build(share, drive=drive)

        result = saver.save("https://pan.quark.cn/s/abcd1234", "/media", "任务")

        self.assertEqual(session.saves, [])
        self.assertEqual(result.skipped, 1)
        self.assertIn("跳过已存在的 1 个", result.summary())


if __name__ == "__main__":
    unittest.main()

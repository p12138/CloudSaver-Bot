import json
import tempfile
import unittest
from pathlib import Path

from csw.manifest import ManifestStore


class ManifestStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "manifests"
        self.store = ManifestStore(self.root)

    def test_save_load_remove_round_trip(self):
        path = self.store.save("剧名", "/来自：分享/影视", ["/来自：分享/影视/a.mp4"])
        payload = self.store.load("剧名")
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["taskname"], "剧名")
        self.assertEqual(payload["savepath"], "/来自：分享/影视")
        self.assertEqual(payload["files"], ["/来自：分享/影视/a.mp4"])
        self.assertTrue(path.exists())
        self.assertTrue(self.store.remove("剧名"))
        self.assertIsNone(self.store.load("剧名"))
        self.assertFalse(self.store.remove("剧名"))

    def test_save_merges_files_without_duplicates_and_preserves_created_at(self):
        self.store.save("剧名", "/影视", ["/影视/a.mp4", "/影视/b.mp4"])
        before = self.store.load("剧名")
        self.store.save("剧名", "/影视", ["/影视/b.mp4", "/影视/c.mp4"])
        after = self.store.load("剧名")
        self.assertEqual(after["files"], ["/影视/a.mp4", "/影视/b.mp4", "/影视/c.mp4"])
        self.assertEqual(after["created_at"], before["created_at"])
        self.assertNotEqual(after["updated_at"], before["updated_at"])

    def test_atomic_write_is_readable_and_leaves_no_temp_file(self):
        path = self.store.save("剧名", "/影视", ["/影视/a.mp4"])
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["taskname"], "剧名")
        self.assertEqual(list(self.root.glob("*.tmp")), [])
        self.assertEqual(list(self.root.glob(".manifest-*.tmp")), [])

    def test_filename_replaces_illegal_characters(self):
        path = self.store.save('A/B:C?*"<D>|', "/影视", [])
        self.assertEqual(path.parent, self.root)
        self.assertFalse(any(char in path.name for char in '<>:"/\\|?*'))
        self.assertEqual(self.store.list_all(), ['A/B:C?*"<D>|'])


if __name__ == "__main__":
    unittest.main()

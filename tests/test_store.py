import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from csw.store import StateStore, is_new_resource, state_lock


class StateStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = Path(self.temp_dir.name) / "state.json"
        self.store = StateStore(self.path)

    def test_same_title_and_link_is_not_new(self):
        self.store.mark("剧名", "old-id", title="剧名", url="https://share/1")
        self.assertFalse(is_new_resource(self.store, "剧名", "new-id", "剧名", "https://share/1"))

    def test_same_title_with_replacement_link_is_new(self):
        self.store.mark("剧名", "old-id", title="剧名", url="https://share/1")
        self.assertTrue(is_new_resource(self.store, "剧名", "new-id", "剧名", "https://share/2"))

    def test_different_title_with_same_link_is_new(self):
        self.store.mark("剧名", "old-id", title="剧名", url="https://share/1")
        self.assertTrue(is_new_resource(self.store, "剧名", "new-id", "另一标题", "https://share/1"))

    def test_legacy_snapshot_gets_fingerprints_and_deduplicates(self):
        legacy = {
            "version": 1,
            "keywords": {"剧名": {"last_run": "yesterday", "items": {
                "old-id": {"title": "剧 名", "url": "https://share/1", "status": "created"}
            }}}
        }
        self.path.write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
        loaded = StateStore(self.path)
        entry = loaded.items("剧名")["old-id"]
        self.assertTrue(entry["title_fingerprint"])
        self.assertTrue(entry["link_fingerprint"])
        self.assertFalse(is_new_resource(loaded, "剧名", "new-id", "剧名", "https://share/1"))

    def test_state_lock_times_out_then_can_be_acquired_after_release(self):
        with state_lock(self.path):
            with self.assertRaises(TimeoutError):
                with state_lock(self.path, timeout=0.3):
                    self.fail("second lock unexpectedly acquired")
        with state_lock(self.path, timeout=0.3):
            self.assertTrue(Path(f"{self.path}.lock").is_dir())

    def test_save_writes_valid_json_with_version_two(self):
        self.store.mark("剧名", "id", title="剧名", url="https://share/1")
        self.store.save()
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["version"], 2)
        self.assertEqual(saved["keywords"]["剧名"]["items"]["id"]["url"], "https://share/1")

    def test_save_sets_group_read_permission_on_posix(self):
        self.store.save()
        if os.name == "posix":
            mode = self.path.stat().st_mode
            self.assertTrue(mode & stat.S_IRGRP)

    def test_mark_is_known_pending_and_stats(self):
        self.store.mark("剧名", "created", title="剧名", url="https://share/1")
        self.store.mark("剧名", "pending", title="剧名 2", url="https://share/2", status="pending")
        self.store.mark("剧名", "failed", title="剧名 3", url="https://share/3", status="failed")
        self.assertTrue(self.store.is_known("剧名", "created"))
        self.assertEqual({uid for uid, _ in self.store.pending("剧名")}, {"pending", "failed"})
        stats = self.store.stats("剧名")
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["created"], 1)
        self.assertEqual(stats["pending"], 1)
        self.assertEqual(stats["failed"], 1)


if __name__ == "__main__":
    unittest.main()

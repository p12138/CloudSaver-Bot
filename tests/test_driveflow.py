# -*- coding: utf-8 -*-
"""Tests for csw.driveflow (DriveWalker over QuarkDrive)."""
import unittest
from unittest.mock import MagicMock, patch

from csw import driveflow
from csw.quark_drive import DriveError, DriveItem


class FakeQuarkDrive:
    """Stand-in for QuarkDrive that records calls."""

    def __init__(self, resolve_map=None, dir_children=None):
        self.resolve_map = resolve_map or {}
        self.dir_children = dir_children or {}
        self.resolve_calls = []
        self.list_dir_calls = []
        self.delete_sync_calls = []
        self.wait_task_calls = []

    def resolve_path(self, path):
        self.resolve_calls.append(path)
        if path not in self.resolve_map:
            raise DriveError(f"找不到夸克网盘路径：{path}", not_found=True)
        return self.resolve_map[path]

    def list_dir(self, pdir_fid):
        self.list_dir_calls.append(pdir_fid)
        return list(self.dir_children.get(pdir_fid, []))

    def delete_sync(self, fids, timeout=30.0):
        self.delete_sync_calls.append((tuple(fids), timeout))
        return "task-1"

    def wait_task(self, task_id, timeout=None):
        self.wait_task_calls.append((task_id, timeout))
        return True


def make_drive_item(name, is_dir=False, fid=None, size=0):
    return DriveItem(
        fid=fid or f"fid-{name}",
        name=name,
        is_dir=is_dir,
        size=size,
        path="",
    )


class DriveWalkerWalkTests(unittest.TestCase):
    def test_walk_multi_level_returns_files_and_directories(self):
        fake = FakeQuarkDrive(
            resolve_map={"/root": "root-fid", "/root/subdir": "d1"},
            dir_children={
                "root-fid": [
                    make_drive_item("movie1.mkv", is_dir=False, fid="f1", size=100),
                    make_drive_item("subdir", is_dir=True, fid="d1"),
                ],
                "d1": [
                    make_drive_item("movie2.mkv", is_dir=False, fid="f2", size=200),
                ],
            },
        )
        with patch.object(driveflow, "QuarkDrive", return_value=fake):
            walker = driveflow.DriveWalker("fake-cookie")
            files, dirs = walker.walk("/root")

        self.assertEqual(len(files), 2)
        self.assertEqual(len(dirs), 2)
        paths = {f.path for f in files}
        self.assertIn("/root/movie1.mkv", paths)
        self.assertIn("/root/subdir/movie2.mkv", paths)
        dir_paths = {d.path for d in dirs}
        self.assertIn("/root", dir_paths)
        self.assertIn("/root/subdir", dir_paths)

    def test_walk_empty_directory_returns_empty_files_one_dir(self):
        fake = FakeQuarkDrive(
            resolve_map={"/root": "root-fid"},
            dir_children={"root-fid": []},
        )
        with patch.object(driveflow, "QuarkDrive", return_value=fake):
            walker = driveflow.DriveWalker("fake-cookie")
            files, dirs = walker.walk("/root")

        self.assertEqual(files, [])
        self.assertEqual(len(dirs), 1)
        self.assertEqual(dirs[0].path, "/root")
        self.assertTrue(dirs[0].is_dir)

    def test_walk_root_not_found_raises_not_found(self):
        fake = FakeQuarkDrive(resolve_map={})
        with patch.object(driveflow, "QuarkDrive", return_value=fake):
            walker = driveflow.DriveWalker("fake-cookie")
            with self.assertRaises(DriveError) as ctx:
                walker.walk("/nonexistent")
        self.assertTrue(ctx.exception.not_found)


class DriveWalkerDeleteTests(unittest.TestCase):
    def test_delete_calls_delete_sync_once(self):
        fake = FakeQuarkDrive(resolve_map={"/drama": "drama-fid"})
        with patch.object(driveflow, "QuarkDrive", return_value=fake):
            walker = driveflow.DriveWalker("fake-cookie")
            walker.delete("/drama")

        self.assertEqual(len(fake.delete_sync_calls), 1)
        fids, timeout = fake.delete_sync_calls[0]
        self.assertEqual(fids, ("drama-fid",))
        self.assertEqual(timeout, 30)

    def test_delete_path_not_found_raises_not_found(self):
        fake = FakeQuarkDrive(resolve_map={})
        with patch.object(driveflow, "QuarkDrive", return_value=fake):
            walker = driveflow.DriveWalker("fake-cookie")
            with self.assertRaises(DriveError) as ctx:
                walker.delete("/nonexistent")
        self.assertTrue(ctx.exception.not_found)
        self.assertEqual(len(fake.delete_sync_calls), 0)


class DriveWalkerErrorTests(unittest.TestCase):
    def test_empty_cookie_raises(self):
        with patch.object(driveflow, "QuarkDrive") as mock_drive:
            with self.assertRaises(DriveError):
                driveflow.DriveWalker("")


if __name__ == "__main__":
    unittest.main()
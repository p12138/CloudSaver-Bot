import unittest
from types import SimpleNamespace

from csw.clean import filter_junk, is_junk, is_within, norm_path, summarize, top_dirs


class CleanTests(unittest.TestCase):
    def test_junk_rules(self):
        for name in ("x.nfo", "x.NFO", "Thumbs.db", "movie.txt"):
            self.assertTrue(is_junk(name), name)
        for name in ("readme.txt", "说明.txt", "poster.jpg", "movie.mkv"):
            self.assertFalse(is_junk(name), name)

    def test_paths_and_containment(self):
        self.assertEqual(norm_path("//a///b/"), "/a/b")
        self.assertEqual(norm_path("/"), "/")
        self.assertTrue(is_within("/a", "/a/b"))
        self.assertFalse(is_within("/a", "/abc"))
        self.assertFalse(is_within("/a", "/a/../b"))
        self.assertTrue(is_within("/", "/anything"))

    def test_filter_summary_and_top_dirs(self):
        rows = [
            SimpleNamespace(name="a.nfo", path="/root/Drama/a.nfo", is_dir=False, size=5),
            SimpleNamespace(name="b.txt", path="/root/Drama/b.txt", is_dir=False, size=7),
            SimpleNamespace(name="c.jpg", path="/root/Movie/c.jpg", is_dir=False, size=11),
            SimpleNamespace(name="dir.nfo", path="/root/folder.nfo", is_dir=True, size=0),
        ]
        junk = filter_junk(rows)
        self.assertEqual([r.name for r in junk], ["a.nfo", "b.txt"])
        self.assertEqual(summarize(junk), {"count": 2, "bytes": 12, "by_ext": {".nfo": 1, ".txt": 1}})
        self.assertEqual(top_dirs(junk, root="/root"), [("Drama", 2)])


if __name__ == "__main__":
    unittest.main()

import asyncio
import time
import unittest
from types import SimpleNamespace

from csw.commands import install_readonly
from csw.router import PENDING_TOMBSTONE_TTL, PENDING_TTL, Context, Reply, Router, cmd, regex


class FakeQas:
    def suggestions(self, keyword):
        return []


class FakeSearchService:
    def __init__(self, _config, _mods):
        pass

    def search(self, _keyword, _source=None):
        return []


class FakeDrive:
    def stat(self, path):
        return SimpleNamespace(is_dir=True)

    def list_dir(self, fid):
        return []


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.config = SimpleNamespace(
            qas=SimpleNamespace(base_url="", token=""),
            filter=SimpleNamespace(require_title_match=False),
            manage=SimpleNamespace(roots=["/root"]),
            watch=SimpleNamespace(items=[]),
        )
        self.mods = {
            "SearchService": FakeSearchService,
            "QasClient": lambda *a: FakeQas(),
            "DoubanClient": lambda: SimpleNamespace(search=lambda *a, **k: [], detail=lambda *a: None),
            "extract_uid": lambda _url: "quark:test",
            "rank_items": lambda *a, **k: [],
            "score_title": lambda *a: 0,
            "parse_page_command": lambda text: ("next", 1) if text.strip() in {"下一页", "下页", "翻页", "继续"} else ("prev", 1) if text.strip() in {"上一页", "上页"} else None,
            "total_pages": lambda count: max(1, (count + 5) // 6),
            "directory_total_pages": lambda count: max(1, (count + 29) // 30),
            "directory_page_entries": lambda entries, page: entries[page * 30:(page + 1) * 30],
            "DIR_PAGE_SIZE": 30,
            "match_root": lambda roots, arg: "/root" if arg == "media" else None,
            "norm_path": lambda value: value or "/root",
            "allowed_drive_path": lambda path, roots: path == "/root" or path.startswith("/root/"),
            "drive_client": _drive_client,
            "list_drive_dir": lambda drive, path: ("rootfid", []),
            "drive_error_text": str,
            "state_lock": lambda *a, **k: _NullLock(),
            "StateStore": lambda path: SimpleNamespace(data={"keywords": {}}, stats=lambda keyword: {}),
            "store_path_provider": lambda config: "unused",
        }
        self.router = Router(self.mods, lambda: self.config)
        install_readonly(self.router)
        self.ctx = Context("user-a", "cli")

    def handle(self, value, ctx=None):
        return asyncio.run(self.router.handle(value, ctx or self.ctx))

    def test_priority_numeric_is_checked_first_and_not_search(self):
        calls = []
        name, matcher, _handler = self.router._handlers[0]

        async def numeric_probe(text, match, ctx, rt):
            calls.append("number")
            return None

        self.router._handlers[0] = (name, matcher, numeric_probe)
        self.assertIsNone(self.handle("1"))
        self.assertEqual(calls, ["number"])

    def test_priority_paging_is_claimed(self):
        reply = self.handle("下一页")
        self.assertEqual(reply.texts(), ["现在没有可翻页的内容。发‘目录’看网盘，或发‘我想看 片名’搜片。"])

    def test_priority_natural_language_search(self):
        reply = self.handle("我想看 赘婿")
        self.assertEqual(reply.texts(), ["没有找到「赘婿」的可转存资源，换个片名或稍后再试。"])

    def test_directory_command(self):
        self.mods["list_drive_dir"] = lambda drive, path: ("fid", [SimpleNamespace(is_dir=False, name="a")])
        self.mods["directory_page_entries"] = lambda entries, page: entries[page * 30:(page + 1) * 30]
        self.mods["DriveItem"] = lambda *a: None
        reply = self.handle("目录")
        self.assertTrue(reply.texts()[0].startswith("/root（共 1 项，显示 1 项）"))

    def test_directory_command_accepts_page_argument(self):
        self.mods["list_drive_dir"] = lambda drive, path: ("fid", [SimpleNamespace(is_dir=False, name="a")])
        self.mods["list_drive_dir"] = lambda drive, path: ("fid", [SimpleNamespace(is_dir=False, name="a")])
        reply = self.handle("目录 2")
        self.assertIn("/root", reply.texts()[0])

    def test_directory_command_accepts_root_and_page(self):
        self.mods["match_root"] = lambda roots, arg: "/root/media" if arg == "/root/media" else None
        self.mods["norm_path"] = lambda value: value
        self.mods["allowed_drive_path"] = lambda path, roots: True
        self.mods["list_drive_dir"] = lambda drive, path: ("fid", [])
        reply = self.handle("目录 /root/media 3")
        self.assertEqual(reply.texts(), ["这个目录是空的。"])

    def test_search_command(self):
        reply = self.handle("搜索 赘婿")
        self.assertEqual(reply.texts(), ["没有找到「赘婿」的可转存资源，换个片名或稍后再试。"])

    def test_prefix_command_accepts_slash(self):
        self.assertEqual(self.handle("/搜索 赘婿").texts(), ["没有找到「赘婿」的可转存资源，换个片名或稍后再试。"])

    def test_unclaimed_input_returns_none(self):
        self.assertIsNone(self.handle("随便聊聊"))

    def test_state_isolated_by_user(self):
        self.router.state(self.ctx)["pending"] = {"created": time.time()}
        other = Context("user-b", "cli")
        self.assertNotIn("pending", self.router.state(other))

    def test_pending_ttl_and_expiration_tombstone(self):
        now = time.time()
        self.router.state(self.ctx)["pending"] = {"created": now - 1799}
        self.router.prune(now)
        self.assertIn("pending", self.router.state(self.ctx))
        self.router.state(self.ctx)["pending"]["created"] = now - 1801
        self.router.prune(now)
        self.assertNotIn("pending", self.router.state(self.ctx))
        self.assertIn("pending_expired_at", self.router.state(self.ctx))
        self.assertTrue(self.router.pending_recently_expired(self.ctx.user_id, 1000 + PENDING_TOMBSTONE_TTL - 1))

    def test_tombstone_pruned_after_ttl_and_keeps_state_before_expiry(self):
        state = self.router.state(self.ctx)
        state["pending_expired_at"] = 1000
        self.router.prune(1000 + PENDING_TOMBSTONE_TTL - 1)
        self.assertTrue(self.router.pending_recently_expired(self.ctx.user_id, 1000 + PENDING_TOMBSTONE_TTL - 1))
        self.assertIn(self.ctx.user_id, self.router._states)
        self.router.prune(1000 + PENDING_TOMBSTONE_TTL + 1)
        self.assertFalse(self.router.pending_recently_expired(self.ctx.user_id, 1000 + PENDING_TOMBSTONE_TTL + 1))

    def test_mark_pending_expired(self):
        self.router.state(self.ctx)["pending"] = {"created": time.time()}
        self.router.mark_pending_expired(self.ctx.user_id)
        self.assertIsNone(self.router._pending_view.get(self.ctx.user_id))
        self.assertTrue(self.router.pending_recently_expired(self.ctx.user_id))

    def test_directory_ttl_is_five_minutes(self):
        self.router.state(self.ctx)["dirs"] = {"at": time.time() - 5 * 60 - 1}
        self.router.prune(time.time())
        self.assertNotIn("dirs", self.router.state(self.ctx))

    def test_pending_page_path_has_priority(self):
        self.router.state(self.ctx)["pending"] = {
            "created": time.time(), "page": 0,
            "entries": [{"title": "a", "tags": [], "size": "", "meta": "", "note": "", "dead": False}] * 7,
            "poster": "poster.png", "info": "test", "total_found": 7, "matched": 7,
            "total_alive": 7, "total_dead": 0, "unknown": 0, "filtered": 0,
        }
        self.mods["render_sheet"] = lambda *a: b"image"
        self.mods["Card"] = lambda **kwargs: kwargs
        self.mods["page_entries"] = lambda entries, page: entries[page * 6:(page + 1) * 6]
        self.mods["note_for"] = lambda *a: "note"
        reply = self.handle("下一页")
        self.assertEqual([part.kind for part in reply.parts], ["image", "text"])
        self.assertEqual(reply.parts[0].payload, "poster.png")
        self.assertIn("第 2/2 页", reply.texts()[0])

    def test_pending_page_card_style_renders_sheet(self):
        self.config.search = SimpleNamespace(reply_style="card")
        self.router.state(self.ctx)["pending"] = {
            "created": time.time(), "page": 0,
            "entries": [{"title": "a", "tags": [], "size": "", "meta": "", "note": "", "dead": False}] * 7,
            "poster": "poster.png", "info": "test", "total_found": 7, "matched": 7,
            "total_alive": 7, "total_dead": 0, "unknown": 0, "filtered": 0,
        }
        self.mods["render_sheet"] = lambda *a: "/tmp/sheet.png"
        self.mods["Card"] = lambda **kwargs: kwargs
        self.mods["page_entries"] = lambda entries, page: entries[page * 6:(page + 1) * 6]
        self.mods["note_for"] = lambda *a: "note"
        reply = self.handle("下一页")
        self.assertEqual([part.kind for part in reply.parts], ["image", "text"])
        self.assertEqual(reply.parts[0].payload, "/tmp/sheet.png")

    def test_dirs_page_path_is_used_without_search_state(self):
        items = [SimpleNamespace(is_dir=False, name=f"file-{i}") for i in range(31)]
        self.router.state(self.ctx)["dirs"] = {"at": time.time(), "page": 0, "path": "/root", "items": items}
        reply = self.handle("下一页")
        self.assertIn("第 2/2 页", reply.texts()[0])

    def test_follow_list_is_claimed(self):
        reply = self.handle("追更列表")
        self.assertEqual(reply.texts(), ["config.json 的 watch.items 中没有监听关键词。"])

    def test_follow_status_reads_state_store_stats(self):
        stats = {"baseline": 2, "created": 3, "pending": 4, "failed": 1, "last_run": "today"}
        self.mods["StateStore"] = lambda path: SimpleNamespace(
            data={"keywords": {"赘婿": {}}}, stats=lambda keyword: stats
        )
        reply = self.handle("追更状态")
        self.assertIn("- 赘婿：基线 2，已建 3，待建 4，失败 1（上次运行：today）", reply.texts()[0])

    def test_cancel_is_claimed_and_clears_pending(self):
        self.router.state(self.ctx)["pending"] = {"created": time.time()}
        reply = self.handle("取消")
        self.assertEqual(reply.texts(), ["已取消待选。"])
        self.assertNotIn("pending", self.router.state(self.ctx))


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


async def _drive_client(cfg):
    return FakeDrive()


if __name__ == "__main__":
    unittest.main()

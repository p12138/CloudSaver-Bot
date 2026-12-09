"""Tests for the optional FastAPI Web UI; skipped when FastAPI is not installed."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HAS_FASTAPI = bool(importlib.util.find_spec("fastapi"))

if HAS_FASTAPI:
    from fastapi.testclient import TestClient

    from csw.config import AppConfig
    from csw.im.accounts import AccountStore
    from csw.web.app import create_app


@unittest.skipUnless(HAS_FASTAPI, "fastapi is an optional dependency")
class WebApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config_path = self.root / "config.json"
        self.config_path.write_text(json.dumps({
            "watch": {"items": []},
            "manage": {"roots": ["/movies"]},
            "im": {"accounts_file": str(self.root / "accounts.json")},
        }, ensure_ascii=False), encoding="utf-8")
        self.config = AppConfig.load(self.config_path)
        self.store = AccountStore(self.root / "accounts.json")

        self.drive = SimpleNamespace(
            stat=lambda path: SimpleNamespace(fid="f1", name="demo.mkv", is_dir=False, size=10, path=path),
            delete_sync=lambda fids: self.deleted.append(fids),
            share=lambda fids, title: SimpleNamespace(url="https://pan.example/s/1", passcode="1234"),
            resolve_path=lambda path: "dir1",
            move=lambda fids, target: self.moved.append((fids, target)),
            rename=lambda fid, name: self.renamed.append((fid, name)),
        )
        self.deleted = []
        self.moved = []
        self.renamed = []

        def allowed_drive_path(path, roots):
            normalized = "/" + "/".join(part for part in str(path).split("/") if part)
            return any(normalized == str(root).rstrip("/") or normalized.startswith(str(root).rstrip("/") + "/") for root in roots)

        def norm_path(path):
            return "/" + "/".join(part for part in str(path or "").split("/") if part)

        def list_drive_dir(_drive, path):
            return "0", [SimpleNamespace(fid="f2", name="one.mkv", is_dir=False, size=5, path=norm_path(path + "/one.mkv"))]

        self.mods = {
            "norm_path": norm_path,
            "allowed_drive_path": allowed_drive_path,
            "list_drive_dir": list_drive_dir,
            "fmt_size": lambda value: str(value),
            "sanitize_name": lambda name: name,
            "store_path_provider": lambda cfg: self.root / "state.json",
            "state_lock": __import__("csw.store", fromlist=["state_lock"]).state_lock,
            "StateStore": __import__("csw.store", fromlist=["StateStore"]).StateStore,
            "quark_cookie": lambda cfg, mods: "cookie",
            "QuarkSaver": lambda cookie: None,
        }
        self.runtime = SimpleNamespace(
            config=self.config, store=self.store, mods=self.mods,
            on_message=None, make_drive_client=lambda: self._drive_client(),
        )
        # with 上下文让 TestClient 保持常驻 portal（同一事件循环）：
        # 绑定后台任务是 asyncio task，每次请求各起一个临时循环会把它取消掉。
        self._client_cm = TestClient(create_app(self.runtime, "secret-token"))
        self.client = self._client_cm.__enter__()
        self.addCleanup(self._client_cm.__exit__, None, None, None)

    def _drive_client(self):
        async def make():
            return self.drive
        return make()

    def _get(self, path, **kwargs):
        return self.client.get(path, headers={"Authorization": "Bearer secret-token"}, **kwargs)

    def _post(self, path, body=None):
        return self.client.post(path, json=body or {}, headers={"Authorization": "Bearer secret-token"})

    def test_static_pages_are_public_and_api_requires_token(self):
        index = self.client.get("/")
        self.assertEqual(index.status_code, 200)
        self.assertIn('id="login"', index.text)

        self.assertEqual(self.client.get("/?token=xxx").status_code, 200)
        self.assertEqual(self.client.get("/api/llm?token=secret-token").status_code, 200)
        self.assertEqual(self.client.get("/api/llm").status_code, 401)
        self.assertEqual(self.client.post("/api/search", json={"keyword": "x"}).status_code, 401)
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        self.assertNotEqual(self.client.get("/favicon.ico").status_code, 401)

        app_js = self.client.get("/app.js")
        self.assertEqual(app_js.status_code, 200)
        self.assertIn("localStorage", app_js.text)
        self.assertIn("login", app_js.text.lower())

    def test_llm_read_write_masks_api_key_and_appends_v1(self):
        response = self._get("/api/llm")
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(len(response.json()["presets"]), 6)
        saved = self._post("/api/llm", {
            "enabled": True, "base_url": "https://api.example.com", "api_key": "abcdefghijkl",
            "model": "demo-model", "max_tool_rounds": 2,
        })
        self.assertEqual(saved.status_code, 200)
        self.assertNotIn("abcdefghijkl", saved.json()["api_key"])
        loaded = AppConfig.load(self.config_path)
        self.assertEqual(loaded.llm.base_url, "https://api.example.com/v1")
        self.assertEqual(loaded.llm.api_key, "abcdefghijkl")
        current = self._get("/api/llm").json()
        self.assertIn("abcd", current["api_key"])
        self.assertIn("ijkl", current["api_key"])

    def test_watch_crud_persists_to_config(self):
        created = self._post("/api/watch", {
            "keyword": "流浪地球", "save_path": "/movies", "source": "auto",
            "max_new_per_run": 2, "enabled": True,
        })
        self.assertEqual(created.status_code, 200)
        self.assertEqual(len(AppConfig.load(self.config_path).watch.items), 1)
        listed = self._get("/api/watch")
        self.assertEqual(listed.json()["items"][0]["keyword"], "流浪地球")
        self.assertIn("流浪地球", listed.json()["stats"])
        updated = self.client.put(
            "/api/watch/" + "流浪地球", json={
                "keyword": "流浪地球2", "save_path": "/movies", "source": "pansou",
                "max_new_per_run": 0, "enabled": False,
            }, headers={"Authorization": "Bearer secret-token"},
        )
        self.assertEqual(updated.status_code, 200)
        deleted = self.client.delete(
            "/api/watch/" + "流浪地球2", headers={"Authorization": "Bearer secret-token"},
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(AppConfig.load(self.config_path).watch.items, [])
        invalid = self._post("/api/watch", {
            "keyword": "x", "save_path": "", "source": "bad", "max_new_per_run": 1, "enabled": True,
        })
        self.assertEqual(invalid.status_code, 400)

    def test_search_api_returns_structured_items(self):
        async def fake_search_items(_mods, _config, keyword):
            return {
                "keyword": keyword, "movie": {"title": "Demo", "year": "2024", "rate": "8.0"},
                "poster_url": "https://img.example/p.jpg", "info": "《Demo》(2024)",
                "results": [{"title": "Demo 1080p", "url": "https://pan.quark.cn/s/1", "tags": ["1080p"]}],
                "total_found": 1, "total_alive": 1, "total_dead": 0,
                "unknown": 0, "matched": 1, "filtered": 0,
            }
        with patch("csw.web.app.search_items", fake_search_items):
            response = self._post("/api/search", {"keyword": "Demo"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["results"][0]["title"], "Demo 1080p")
        self.assertIn("token=secret-token", data["poster_url"])

    def test_drive_delete_requires_two_step_confirmation(self):
        self.assertEqual(self._post("/api/drive/delete", {"path": "/movies/demo.mkv"}).status_code, 200)
        self.assertEqual(self.deleted, [])
        self.assertEqual(self._post("/api/drive/delete/confirm").status_code, 200)
        self.assertEqual(self.deleted, [["f1"]])
        self._post("/api/drive/delete", {"path": "/movies/demo.mkv"})
        self.assertEqual(self._post("/api/drive/delete/cancel").status_code, 200)
        self.assertEqual(self.deleted, [["f1"]])
        self.assertEqual(self._post("/api/drive/delete/confirm").status_code, 400)


    def test_binding_qr_url_and_verifycode(self):
        import asyncio
        import time

        async def fake_bind(service, tokens, on_qr=None, on_prompt=None):
            await on_qr("https://weixin.example/qr")
            await asyncio.sleep(0.2)
            code = await on_prompt("输入配对码")
            self.assertEqual(code, "123456")
            return SimpleNamespace(bot_id="bot-1", user_id="user-1")
        with patch("csw.web.app.ImService.bind", fake_bind):
            started = self._post("/api/bind/start")
            self.assertEqual(started.status_code, 200)
            self.assertEqual(started.json()["qrcode_url"], "https://weixin.example/qr")
            time.sleep(0.25)
            self.assertEqual(self._get("/api/bind/status").json()["status"], "need_verifycode")
            submitted = self._post("/api/bind/verifycode", {"code": "123456"})
            self.assertEqual(submitted.status_code, 200)
            for _ in range(100):
                status = self._get("/api/bind/status").json()["status"]
                if status in ("confirmed", "idle"):
                    break
                time.sleep(0.01)
            self.assertIn(status, ("confirmed", "idle"))

    def test_drive_share_move_rename_and_root_guard(self):
        denied = self._post("/api/drive/delete", {"path": "/etc/passwd"})
        self.assertEqual(denied.status_code, 403)
        share = self._post("/api/drive/share", {"path": "/movies/demo.mkv"})
        self.assertEqual(share.json()["passcode"], "1234")
        move = self._post("/api/drive/move", {"path": "/movies/demo.mkv", "target": "/movies/sub"})
        self.assertEqual(move.status_code, 200)
        rename = self._post("/api/drive/rename", {"path": "/movies/demo.mkv", "new_name": "new.mkv"})
        self.assertEqual(rename.status_code, 200)
        self.assertEqual(self.renamed, [("f1", "new.mkv")])


if __name__ == "__main__":
    unittest.main()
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
    from csw.web.app import _reset_login_failures, create_app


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
            list_dir=lambda fid="0", pdir_fid=None: [SimpleNamespace(fid="root1", name="root.mkv", is_dir=False, size=7)],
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
        # 账号系统：每个用例独立的 web_auth.json；先初始化管理员并登录（cookie 由 TestClient 保存）。
        self.auth_path = self.root / "web_auth.json"
        _reset_login_failures()
        # with 上下文让 TestClient 保持常驻 portal（同一事件循环）：
        # 绑定后台任务是 asyncio task，每次请求各起一个临时循环会把它取消掉。
        self._client_cm = TestClient(create_app(self.runtime, "", auth_path=str(self.auth_path)))
        self.client = self._client_cm.__enter__()
        self.addCleanup(self._client_cm.__exit__, None, None, None)
        setup = self.client.post("/api/auth/setup", json={"username": "admin", "password": "secret1"})
        self.assertEqual(setup.status_code, 200)

    def _drive_client(self):
        async def make():
            return self.drive
        return make()

    def _anon_client(self):
        """未登录的独立客户端（共享同一个 web_auth.json）。"""
        cm = TestClient(create_app(self.runtime, "", auth_path=str(self.auth_path)))
        client = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        return client

    def _get(self, path, **kwargs):
        return self.client.get(path, **kwargs)

    def _post(self, path, body=None):
        return self.client.post(path, json=body or {})

    def test_static_pages_are_public_but_api_requires_login(self):
        anon = self._anon_client()
        index = anon.get("/")
        self.assertEqual(index.status_code, 200)
        self.assertIn('id="login"', index.text)
        self.assertIn('id="login-user"', index.text)
        self.assertIn('id="login-confirm"', index.text)

        self.assertEqual(anon.get("/?token=xxx").status_code, 200)
        self.assertEqual(anon.get("/api/health").status_code, 200)
        self.assertEqual(anon.get("/api/auth/state").status_code, 200)
        self.assertEqual(anon.get("/api/llm").status_code, 401)
        self.assertEqual(anon.post("/api/search", json={"keyword": "x"}).status_code, 401)
        self.assertNotEqual(anon.get("/favicon.ico").status_code, 401)

        app_js = anon.get("/app.js")
        self.assertEqual(app_js.status_code, 200)
        self.assertIn("/api/auth/login", app_js.text)
        self.assertIn("/api/auth/setup", app_js.text)
        self.assertIn("credentials", app_js.text)
        # 会话不落 localStorage：token/密码都不许持久化到浏览器
        self.assertNotIn("localStorage.setItem", app_js.text)
        self.assertNotIn("localStorage.getItem", app_js.text)

        # 已登录的会话可正常访问
        self.assertEqual(self._get("/api/llm").status_code, 200)

    def test_auth_state_setup_login_logout(self):
        anon = self._anon_client()
        state = anon.get("/api/auth/state").json()
        self.assertTrue(state["initialized"])
        self.assertEqual(state["username"], "")
        self.assertEqual(anon.post("/api/auth/setup", json={"username": "other", "password": "secret1"}).status_code, 400)
        self.assertEqual(anon.post("/api/auth/login", json={"username": "admin", "password": "wrong1"}).status_code, 401)
        ok = anon.post("/api/auth/login", json={"username": "admin", "password": "secret1"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(anon.get("/api/llm").status_code, 200)
        self.assertIn("csw_session", anon.cookies)
        self.assertEqual(anon.post("/api/auth/logout").status_code, 200)
        self.assertEqual(anon.get("/api/llm").status_code, 401)

    def test_password_change_invalidates_other_sessions(self):
        other = self._anon_client()
        self.assertEqual(
            other.post("/api/auth/login", json={"username": "admin", "password": "secret1"}).status_code,
            200,
        )
        self.assertEqual(other.get("/api/llm").status_code, 200)

        bad = self._post("/api/auth/password", {"old_password": "nope", "new_password": "secret2"})
        self.assertEqual(bad.status_code, 400)

        changed = self._post("/api/auth/password", {"old_password": "secret1", "new_password": "secret2"})
        self.assertEqual(changed.status_code, 200)
        # 当前会话保留
        self.assertEqual(self._get("/api/llm").status_code, 200)
        # 其它会话被清掉
        self.assertEqual(other.get("/api/llm").status_code, 401)

    def test_login_failures_are_throttled(self):
        anon = self._anon_client()
        for _ in range(4):
            self.assertEqual(
                anon.post("/api/auth/login", json={"username": "admin", "password": "bad-bad"}).status_code,
                401,
            )
        # 第 5 次触发锁定
        self.assertEqual(
            anon.post("/api/auth/login", json={"username": "admin", "password": "bad-bad"}).status_code,
            429,
        )
        # 锁定期内即使密码正确也拒绝
        self.assertEqual(
            anon.post("/api/auth/login", json={"username": "admin", "password": "secret1"}).status_code,
            429,
        )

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

    def test_llm_models_endpoint_validation(self):
        empty = self._post("/api/llm/models", {"base_url": ""})
        self.assertEqual(empty.status_code, 400)
        unreachable = self._post(
            "/api/llm/models", {"base_url": "http://127.0.0.1:1"}
        )
        self.assertEqual(unreachable.status_code, 400)

    def test_llm_base_url_normalize(self):
        saved = self._post("/api/llm", {
            "enabled": True,
            "base_url": "https://api.example.com",
            "model": "m",
            "api_key": "sk-test",
        })
        self.assertEqual(saved.status_code, 200)
        loaded = self._get("/api/llm")
        self.assertEqual(
            loaded.json()["base_url"], "https://api.example.com/v1"
        )

        saved = self._post("/api/llm", {
            "enabled": True,
            "base_url": "https://open.bigmodel.cn/api/paas/v4",
            "model": "m",
            "api_key": "sk-test",
        })
        self.assertEqual(saved.status_code, 200)
        loaded = self._get("/api/llm")
        self.assertEqual(
            loaded.json()["base_url"],
            "https://open.bigmodel.cn/api/paas/v4",
        )

    def test_llm_api_key_keep_on_empty(self):
        first = self._post("/api/llm", {
            "enabled": True,
            "base_url": "https://api.example.com",
            "api_key": "keep-me-123456",
            "model": "m",
            "max_tool_rounds": 2,
        })
        self.assertEqual(first.status_code, 200, first.text)

        kept = self._post("/api/llm", {
            "enabled": True,
            "base_url": "https://api.example.com",
            "api_key": "",
            "model": "m",
            "max_tool_rounds": 2,
        })
        self.assertEqual(kept.status_code, 200, kept.text)
        self.assertEqual(
            AppConfig.load(self.config_path).llm.api_key,
            "keep-me-123456",
        )
        current = self._get("/api/llm").json()
        self.assertIn("keep", current["api_key"])
        self.assertIn("3456", current["api_key"])

    def test_llm_test_returns_status(self):
        saved = self._post("/api/llm", {
            "enabled": True,
            "base_url": "https://api.example.com",
            "api_key": "sk-test",
            "model": "m",
            "max_tool_rounds": 2,
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        with patch("csw.llm.LLMClient._request", return_value={"content": "pong"}):
            tested = self._post("/api/llm/test")
        self.assertEqual(tested.status_code, 200, tested.text)
        self.assertEqual(
            tested.json(),
            {"ok": True, "status": 200, "content": "pong"},
        )

    def test_quark_login_start_invalid(self):
        with patch("csw.web.app.httpx.get", side_effect=RuntimeError("offline")):
            started = self._post("/api/quark/login/start")
        self.assertEqual(started.status_code, 400, started.text)
        self.assertIn("获取二维码失败", started.json()["detail"])
        idle = self._get("/api/quark/login/status")
        self.assertEqual(idle.status_code, 200)
        self.assertEqual(idle.json(), {"ok": False, "status": "idle"})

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
            },
        )
        self.assertEqual(updated.status_code, 200)
        deleted = self.client.delete("/api/watch/" + "流浪地球2")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(AppConfig.load(self.config_path).watch.items, [])
        invalid = self._post("/api/watch", {
            "keyword": "x", "save_path": "", "source": "bad", "max_new_per_run": 1, "enabled": True,
        })
        self.assertEqual(invalid.status_code, 400)

    def test_watch_reorder(self):
        for keyword in ("a", "b", "c"):
            created = self._post("/api/watch", {
                "keyword": keyword,
                "save_path": "/movies",
                "source": "auto",
                "max_new_per_run": 1,
                "enabled": True,
            })
            self.assertEqual(created.status_code, 200, created.text)
        reordered = self._post(
            "/api/watch/reorder",
            {"keywords": ["c", "a", "b"]},
        )
        self.assertEqual(reordered.status_code, 200, reordered.text)
        listed = self._get("/api/watch")
        self.assertEqual(
            [item["keyword"] for item in listed.json()["items"]],
            ["c", "a", "b"],
        )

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
        self.assertTrue(data["poster_url"].startswith("/api/poster?url="))
        self.assertNotIn("token=", data["poster_url"])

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



    def test_settings_search_masks_secrets(self):
        cookie = "quark-cookie-0123456789abcdefghijklmnopqrstuvwxyz"
        posted = self._post("/api/settings/search", {
            "sources": ["pansou", "pansou"],
            "pansou_base_url": " https://pansou.example/ ",
            "pansou_timeout": 30,
            "quark_cookie": cookie,
        })
        self.assertEqual(posted.status_code, 200, posted.text)
        data = self._get("/api/settings/search").json()
        self.assertEqual(data["sources"], ["pansou"])
        self.assertEqual(data["pansou"]["base_url"], "https://pansou.example")
        self.assertEqual(data["quark"]["length"], len(cookie))
        self.assertEqual(data["quark"]["source"], "config")
        self.assertNotIn(cookie, posted.text)
        self.assertTrue(data["quark"]["cookie"].startswith(cookie[:8]))
        self.assertTrue(data["quark"]["cookie"].endswith(cookie[-8:]))

    def test_settings_minimal_body_keeps_cookie(self):
        saved = self._post("/api/settings/search", {"quark_cookie": "abc"})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(
            AppConfig.load(self.config_path).search.quark_cookie,
            "abc",
        )

        kept = self._post("/api/settings/search", {"quark_cookie": ""})
        self.assertEqual(kept.status_code, 200, kept.text)
        self.assertEqual(
            AppConfig.load(self.config_path).search.quark_cookie,
            "abc",
        )
        data = self._get("/api/settings/search").json()["quark"]
        self.assertEqual(data["length"], 3)
        self.assertEqual(data["source"], "config")

    def test_settings_search_validation(self):
        self.assertEqual(self._post("/api/settings/search", {"sources": []}).status_code, 400)
        self.assertEqual(self._post("/api/settings/search", {"sources": ["bogus"]}).status_code, 400)
        self.assertEqual(self._post("/api/settings/search", {
            "sources": ["pansou"], "pansou_base_url": "",
        }).status_code, 400)
        self.assertEqual(self._post("/api/settings/search", {"sources": ["qas"]}).status_code, 400)
        self.assertEqual(self._post("/api/settings/search", {"sources": ["cloudsaver"]}).status_code, 400)

    def test_settings_available_sources_only_pansou(self):
        data = self._get("/api/settings/search").json()
        self.assertEqual(data["available_sources"], ["pansou"])
        self.assertNotIn("qas", data["available_sources"])
        self.assertNotIn("cloudsaver", data["available_sources"])
        self.assertIn("pansou", data)

    def test_settings_save_leaves_cloudsaver_untouched(self):
        before = self._get("/api/settings/search").json()["cloudsaver"]
        self._post("/api/settings/search", {
            "sources": ["pansou"],
            "pansou_base_url": "https://pansou.example",
            "cloudsaver_enabled": True,
            "cloudsaver_base_url": "https://x.example",
            "cloudsaver_password": "secret",
        })
        after = self._get("/api/settings/search").json()["cloudsaver"]
        self.assertEqual(after, before)

    def test_settings_quark_test_requires_cookie(self):
        original = self.mods["quark_cookie"]
        self.mods["quark_cookie"] = lambda cfg, mods: ""
        try:
            missing = self._post("/api/settings/quark/test")
        finally:
            self.mods["quark_cookie"] = original
        self.assertEqual(missing.status_code, 400)

        saved = self._post("/api/settings/search", {
            "sources": ["pansou"],
            "pansou_base_url": "https://pansou.example",
            "quark_cookie": "cookie",
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        tested = self._post("/api/settings/quark/test")
        self.assertEqual(tested.status_code, 200, tested.text)
        data = tested.json()
        self.assertTrue(data["ok"])
        self.assertGreaterEqual(data["root_count"], 1)
        self.assertEqual(data["sample"], ["root.mkv"])
        self.assertEqual(data["cookie_source"], "config")



    def _watch_items_for_share_mode(self, data):
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for key in ('items', 'watch', 'data'):
                value = data.get(key)
                if isinstance(value, list):
                    return value
                if isinstance(value, dict) and isinstance(value.get('items'), list):
                    return value['items']
        return []

    def test_watch_share_mode_roundtrip(self):
        payload = {
            'keyword': '分享追更测试',
            'mode': 'share',
            'share_url': 'https://pan.quark.cn/s/abc',
            'save_path': '/tmp',
            'enabled': True,
        }
        resp = self.client.post('/api/watch', json=payload)
        self.assertIn(resp.status_code, (200, 201))
        resp = self.client.get('/api/watch')
        self.assertEqual(resp.status_code, 200)
        items = self._watch_items_for_share_mode(resp.json())
        item = next(
            (x for x in items if isinstance(x, dict) and x.get('keyword') == payload['keyword']),
            None,
        )
        self.assertIsNotNone(item)
        self.assertEqual(item.get('mode'), 'share')
        self.assertEqual(item.get('share_url'), payload['share_url'])

    def test_watch_share_mode_validation(self):
        base = {
            'keyword': '分享校验失败',
            'mode': 'share',
            'share_url': '',
            'save_path': '/tmp',
            'enabled': True,
        }
        resp = self.client.post('/api/watch', json=base)
        self.assertEqual(resp.status_code, 400)
        bad = dict(base)
        bad['share_url'] = 'https://example.com/s/abc'
        resp = self.client.post('/api/watch', json=bad)
        self.assertEqual(resp.status_code, 400)
if __name__ == "__main__":
    unittest.main()
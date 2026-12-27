"""FastAPI application exposing CloudSaver-Bot management over a single page."""

from __future__ import annotations

import asyncio
import base64
import inspect
import os
import re
import secrets
import time
from dataclasses import asdict
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
import posixpath
from pydantic import BaseModel

from csw.commands.search import search_items
from csw.config import AppConfig, LlmConfig, MediaConfig, SearchConfig, WatchItem
from csw.im import Account, AccountStore, ImService, qr_png_bytes
from csw.im.ilink import ILinkError
from csw.web.auth import AuthError, AuthStore
from csw.quark_tv import QuarkTV
from csw.media_files import scan_webdav_videos
from csw.media_subtitles import list_webdav_subtitles
from csw.media_online_subs import (
    download_subtitle, search_online_subtitles, subtitle_filename,
)
from csw.quark_upload import upload_subtitle_for_video
from csw.media_state import (
    clear_skip, load_state, merge_progress, merge_skip, save_state,
    set_progress, set_skip, state_path, state_summary,
)
from csw.media_scrape import (
    POSTER_KEY_RE, data_dirs, get_detail, load_index, poster_file_path,
    query_items, scrape_media,
)
from csw.webdav import WebDAVService

STATIC_DIR = Path(__file__).with_name("static")
LLM_PRESETS = [
    {"name": "OpenAI", "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini", "key_prefix": "sk-"},
    {"name": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat", "key_prefix": "sk-"},
    {"name": "Moonshot/Kimi", "base_url": "https://api.moonshot.cn/v1", "model": "moonshot-v1-8k", "key_prefix": "sk-"},
    {"name": "智谱 GLM", "base_url": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-4-flash", "key_prefix": ""},
    {"name": "通义千问", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus", "key_prefix": "sk-"},
    {"name": "自定义 OpenAI 兼容", "base_url": "", "model": "", "key_prefix": ""},
]
from types import SimpleNamespace
from csw.follow import follow_share

WATCH_SOURCES = ("auto", "pansou")
WATCH_MODES = ("keyword", "share")
# 对外暴露的可用搜索源（设置页可显式选择）；builtin 是内部自动兜底，不作为用户可选项展示。
SEARCH_SOURCE_OPTIONS = ("builtin", "pansou")
USER_VISIBLE_SEARCH_SOURCES = ("pansou",)
PENDING_TTL = 600
BIND_TTL = 300


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


class WebDAVStartPayload(BaseModel):
    port: int = 5246
    host: str = ""


class WebDAVTranscodePayload(BaseModel):
    enabled: bool = False


class ScrapePayload(BaseModel):
    path: str = "/"
    recursive: bool = True


class MediaProgressPayload(BaseModel):
    path: str
    time: float = 0
    duration: float = 0


class MediaSkipPayload(BaseModel):
    path: str
    intro_end: int = 0
    outro_start: int = 0
    auto_skip: bool = True
    clear: bool = False


class LlmPayload(BaseModel):
    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    max_tool_rounds: int = 4


class LlmModelsPayload(BaseModel):
    base_url: str = ""
    api_key: str = ""


class AuthPayload(BaseModel):
    username: str
    password: str
    old_password: str = ""


class ResetPayload(BaseModel):
    username: str
    password: str
    old_password: str


class PasswordPayload(BaseModel):
    old_password: str
    new_password: str


class WatchPayload(BaseModel):
    keyword: str
    save_path: str = ""
    source: str = "auto"
    max_new_per_run: int = 3
    enabled: bool = True
    mode: str = "keyword"
    share_url: str = ""


class WatchReorderPayload(BaseModel):
    keywords: list[str]


class SearchPayload(BaseModel):
    keyword: str


class SearchSettingsPayload(BaseModel):
    sources: list[str] = []
    external_sources: list[dict] = []
    builtin_enabled: bool = True
    pansou_base_url: str = ""
    pansou_timeout: int = 20
    pansou_refresh: bool = False
    quark_cookie: str = ""
    cloudsaver_enabled: bool = False
    cloudsaver_base_url: str = ""
    cloudsaver_username: str = ""
    cloudsaver_password: str = ""

class MediaSettingsPayload(BaseModel):
    douban_cookie: str = ""
    tmdb_api_key: str = ""
    douban_wish_users: list[str] = []


class DoubanLoginPayload(BaseModel):
    username: str = ""
    password: str = ""


class DoubanCredentialPayload(BaseModel):
    cookie: str = ""


class WatchProfilePayload(BaseModel):
    user_id: str = ""
    label: str = ""
    enabled: bool = True


class SavePayload(BaseModel):
    keyword: str
    index: int


def _payload_paths(payload):
    """兼容单 path 与多 paths：合并去重保序。"""
    vals = list(getattr(payload, "paths", None) or [])
    p = getattr(payload, "path", "")
    if p:
        vals.append(p)
    seen, out = set(), []
    for v in vals:
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out


class PathPayload(BaseModel):
    path: str = ""
    paths: list[str] = []


class TargetPayload(BaseModel):
    path: str = ""
    paths: list[str] = []
    target: str = ""


class RenamePayload(BaseModel):
    path: str
    new_name: str


class VerifyCodePayload(BaseModel):
    code: str


class UnbindPayload(BaseModel):
    bot_id: str = ""
    all: bool = False


class BindPayload(BaseModel):
    note: str = ""


class AccountNotePayload(BaseModel):
    bot_id: str
    note: str = ""


def _normalize_base_url(url: str) -> str:
    u = url.strip().rstrip("/")
    if not u:
        return ""
    if re.search(r"/v\d+$", u):
        return u
    return u + "/v1"


def _parse_wish_profiles(users: list[str]) -> list[dict]:
    """把媒体源里的想看用户（'数字ID' 或 '数字ID|label'）解析为前端结构。"""
    out: list[dict] = []
    for idx, raw in enumerate(users or [], 1):
        text = str(raw).strip()
        if not text:
            continue
        if "|" in text:
            uid, label = text.split("|", 1)
        else:
            uid, label = text, "用户 %s" % idx
        uid = uid.strip()
        if not uid.isdigit():
            continue
        out.append({"user_id": uid, "label": label.strip() or ("用户 %s" % idx), "enabled": True})
    return out


def _verify_cookie_with(client, cookie: str) -> tuple[bool, str]:
    client.cookie = cookie
    return client.verify_cookie()


def _mask(value: str, keep: int = 4) -> str:
    if not value:
        return ""
    if len(value) <= keep * 2:
        return "***"
    return f"{value[:keep]}...{value[-keep:]}"


COOKIE_NAME = "csw_session"
LOGIN_WINDOW = 5 * 60
LOGIN_LIMIT = 5
_LOGIN_FAILURES: dict[str, list[float]] = {}


def _reset_login_failures() -> None:
    _LOGIN_FAILURES.clear()


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _recent_login_failures(ip: str) -> list[float]:
    cutoff = time.time() - LOGIN_WINDOW
    values = [stamp for stamp in _LOGIN_FAILURES.get(ip, []) if stamp >= cutoff]
    if values:
        _LOGIN_FAILURES[ip] = values
    else:
        _LOGIN_FAILURES.pop(ip, None)
    return values


def _resolve_auth(request: Request, auth: AuthStore, token: str):
    cookie_sid = request.cookies.get(COOKIE_NAME, "")
    sid = cookie_sid
    username = auth.user_of(sid) if sid else ""

    if not username:
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            bearer = header[7:].strip()
            username = auth.user_of(bearer)
            if username:
                sid = bearer
            elif token and secrets.compare_digest(bearer, token):
                return "master", "", True

    if not username:
        sid = ""
    return username, sid, False


def _origin(request: Request) -> str:
    if getattr(request.state, "is_master", False):
        return "web:master"
    username = getattr(request.state, "username", "")
    if username:
        return "web:" + username
    return "web:unknown"


def _validate_watch(payload: WatchPayload) -> None:
    if not payload.keyword.strip():
        raise ApiError("keyword 不能为空")
    if payload.max_new_per_run < 0:
        raise ApiError("max_new_per_run 不能小于 0")
    mode = (payload.mode or "keyword").strip().lower()
    if mode not in WATCH_MODES:
        raise ApiError("mode 必须是 keyword 或 share")
    if mode == "share":
        url = (payload.share_url or "").strip()
        if not url:
            raise ApiError("分享追更必须填写分享链接")
        if "pan.quark.cn/s/" not in url:
            raise ApiError("只支持夸克网盘分享链接（pan.quark.cn/s/...）")
        return
    if payload.source not in WATCH_SOURCES:
        raise ApiError(f"source 必须是 {'/'.join(WATCH_SOURCES)} 之一")


def _watch_item_from(payload: WatchPayload) -> WatchItem:
    data = payload.model_dump()
    data["keyword"] = data["keyword"].strip()
    data["mode"] = (data.get("mode") or "keyword").strip().lower()
    data["share_url"] = (data.get("share_url") or "").strip()
    if data["mode"] != "share":
        data["share_url"] = ""
    return WatchItem(**data)


class _RunCtx:
    """follow_once 只需要 mods，这里给个最小实现。"""

    def __init__(self, mods):
        self.mods = mods


def _watch_dict(item: WatchItem) -> dict:
    return asdict(item)


class WebState:
    def __init__(self, runtime):
        self.runtime = runtime
        self.pending: dict[str, dict] = {}
        self.quark_login: dict = {}
        self.quark_tv_login: dict = {}
        self.bind: dict = {
            "status": "idle", "bot_id": "", "qrcode_url": "", "qr_png": "",
            "error": "", "task": None, "future": None,
        }

    @property
    def config(self) -> AppConfig:
        return self.runtime.config

    @property
    def store(self) -> AccountStore:
        return self.runtime.store

    def save_config(self) -> None:
        self.config.atomic_save()

    async def drive(self, config=None):
        return await self.runtime.make_drive_client()

    def active_mods(self):
        return self.runtime.mods

    def allowed(self, path: str, config=None) -> bool:
        cfg = config or self.config
        norm = self.runtime.mods["norm_path"](path or "")
        return bool(self.runtime.mods["allowed_drive_path"](norm, cfg.manage.roots))

    def roots(self) -> list[str]:
        return [str(root) for root in self.config.manage.roots]

    async def list_dir(self, path: str):
        mods = self.active_mods()
        drive = await self.drive()
        fid, items = await asyncio.to_thread(mods["list_drive_dir"], drive, path)
        return fid, [{
            "name": item.name,
            "type": "dir" if item.is_dir else "file",
            "is_dir": bool(item.is_dir),
            "size": mods["fmt_size"](int(item.size or 0)) if not item.is_dir else "",
            "fid": item.fid,
            "path": item.path,
        } for item in items]

    async def stat(self, path: str):
        drive = await self.drive()
        return await asyncio.to_thread(drive.stat, path)

    def prune_pending(self) -> None:
        now = time.time()
        for key, item in list(self.pending.items()):
            if now - item["created"] > PENDING_TTL:
                self.pending.pop(key, None)


def create_app(runtime, token: str = "", auth_path=None) -> FastAPI:
    app = FastAPI(title="CloudSaver-Bot Web UI", docs_url=None, redoc_url=None)
    state = WebState(runtime)
    auth = AuthStore(
        Path(auth_path or Path(runtime.config.path).parent / "data" / "web_auth.json")
    )
    webdav_service = WebDAVService(runtime, auth)
    media_data_dir = Path(runtime.config.path).parent / "data"
    media_state_path = state_path(media_data_dir)

    def media_settings_dict() -> dict:
        cfg = state.config
        media = getattr(cfg, "media", None)
        return {
            "douban_cookie": _mask(media.douban_cookie, 6) if media and media.douban_cookie else "",
            "douban_configured": bool(media and media.douban_cookie),
            "tmdb_api_key": _mask(media.tmdb_api_key, 4) if media and media.tmdb_api_key else "",
            "tmdb_configured": bool(media and media.tmdb_api_key),
            "douban_wish_users": list(getattr(media, "douban_wish_users", []) or []) if media else [],
            "douban_wish_profiles": _parse_wish_profiles(
                list(getattr(media, "douban_wish_users", []) or []) if media else []
            ),
        }

    def search_settings_dict() -> dict:
        cfg = state.config
        cookie = cfg.search.quark_cookie
        return {
            "sources": [s for s in cfg.search.sources if s in SEARCH_SOURCE_OPTIONS],
            "available_sources": list(USER_VISIBLE_SEARCH_SOURCES),
            "builtin_enabled": bool(getattr(cfg.search, "builtin_enabled", True)),
            "external_sources": list(getattr(cfg.search, "external_sources", []) or []),
            "deprecated_sources": [s for s in cfg.search.sources if s not in SEARCH_SOURCE_OPTIONS],
            "pansou": {
                "base_url": cfg.search.pansou_base_url,
                "timeout": cfg.search.pansou_timeout,
                "refresh": cfg.search.pansou_refresh,
            },
            "cloudsaver": {
                "enabled": cfg.cloudsaver.enabled,
                "base_url": cfg.cloudsaver.base_url,
                "username": cfg.cloudsaver.username,
                "password": _mask(cfg.cloudsaver.password),
            },
            "quark": {
                "cookie": _mask(cookie, 8),
                "length": len(cookie),
                "source": "config" if cookie else "",
            },
            "allowed_roots": [str(r) for r in cfg.manage.roots],
        }

    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):
        path = request.url.path
        public = (
            path == "/"
            or path == "/app.js"
            or path == "/styles.css"
            or path == "/api/health"
            or path == "/api/auth/state"
            or path == "/api/auth/setup"
            or path == "/api/auth/login"
            or path == "/api/auth/reset"
            or path.startswith("/qr/")
            or path == "/api/poster"
            or not path.startswith("/api/")
        )
        username, sid, is_master = _resolve_auth(request, auth, token)
        request.state.username = username
        request.state.session_sid = sid
        request.state.is_master = is_master
        if not public and not (username or is_master):
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, exc: ApiError):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.exception_handler(AuthError)
    async def auth_error(_request: Request, exc: AuthError):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.get("/api/health")
    async def health():
        return {"ok": True}

    @app.get("/api/auth/state")
    async def auth_state(request: Request):
        return {
            "initialized": auth.initialized(),
            "username": getattr(request.state, "username", "") or "",
        }

    def session_response(body: dict, sid: str) -> JSONResponse:
        response = JSONResponse(body)
        response.set_cookie(
            COOKIE_NAME, sid, max_age=604800,
            httponly=True, samesite="lax", path="/",
        )
        return response

    @app.post("/api/auth/setup")
    async def auth_setup(payload: AuthPayload):
        sid = auth.setup(payload.username, payload.password)
        return session_response(
            {"ok": True, "username": str(payload.username).strip()}, sid
        )

    @app.post("/api/auth/reset")
    async def auth_reset(request: Request, payload: ResetPayload):
        sid = auth.reset(payload.old_password, payload.username, payload.password)
        return session_response(
            {"ok": True, "username": str(payload.username).strip()}, sid
        )

    @app.post("/api/auth/login")
    async def auth_login(request: Request, payload: AuthPayload):
        ip = _client_ip(request)
        if len(_recent_login_failures(ip)) >= LOGIN_LIMIT:
            raise ApiError("尝试过于频繁，请 5 分钟后再试", status=429)
        try:
            sid = auth.login(payload.username, payload.password)
        except AuthError as exc:
            if exc.status == 401:
                failures = _recent_login_failures(ip)
                failures.append(time.time())
                _LOGIN_FAILURES[ip] = failures
                if len(failures) >= LOGIN_LIMIT:
                    raise ApiError("尝试过于频繁，请 5 分钟后再试", status=429)
            raise
        _LOGIN_FAILURES.pop(ip, None)
        return session_response(
            {"ok": True, "username": str(payload.username).strip()}, sid
        )

    @app.post("/api/auth/logout")
    async def auth_logout(request: Request):
        auth.logout(getattr(request.state, "session_sid", ""))
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    @app.post("/api/auth/password")
    async def auth_password(request: Request, payload: PasswordPayload):
        username = getattr(request.state, "username", "")
        if not username or getattr(request.state, "is_master", False):
            raise AuthError("仅账号密码会话可修改密码")
        auth.change_password(
            username, payload.old_password, payload.new_password,
            getattr(request.state, "session_sid", ""),
        )
        return {"ok": True}

    @app.get("/api/version")
    async def version():
        return {"name": "CloudSaver-Bot Web UI", "version": "0.3.32"}

    @app.get("/api/llm")
    async def get_llm():
        llm = state.config.llm
        return {
            "enabled": llm.enabled, "base_url": llm.base_url,
            "api_key": _mask(llm.api_key), "model": llm.model,
            "max_tool_rounds": llm.max_tool_rounds,
            "presets": LLM_PRESETS,
        }

    @app.post("/api/llm/models")
    async def list_llm_models(payload: LlmModelsPayload):
        llm = state.config.llm
        key = payload.api_key.strip() or llm.api_key
        url = _normalize_base_url(payload.base_url or llm.base_url)
        if not url:
            raise HTTPException(400, "Base URL 不能为空")
        if not key:
            raise HTTPException(400, "缺少 API Key")
        try:
            resp = await asyncio.to_thread(
                httpx.get,
                f"{url}/models",
                headers={"Authorization": f"Bearer {key}"},
                timeout=15,
            )
            if not (200 <= resp.status_code < 300):
                raise HTTPException(400, f"拉取失败：HTTP {resp.status_code}")
            data = resp.json().get("data", [])
            models = set()
            for item in data:
                model_id = item.get("id") if isinstance(item, dict) else item
                if isinstance(model_id, str) and model_id:
                    models.add(model_id)
            return {"ok": True, "models": sorted(models)}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(400, f"拉取失败：{exc}") from exc

    @app.post("/api/llm")
    async def post_llm(payload: LlmPayload):
        base_url = _normalize_base_url(payload.base_url)
        key = payload.api_key.strip() or state.config.llm.api_key
        state.config.llm = LlmConfig(
            enabled=payload.enabled, base_url=base_url,
            api_key=key, model=payload.model.strip(),
            max_tool_rounds=max(1, payload.max_tool_rounds),
        )
        state.save_config()
        return {"ok": True, "api_key": _mask(state.config.llm.api_key)}

    @app.post("/api/llm/test")
    async def test_llm():
        llm = state.config.llm
        if not (llm.base_url and llm.api_key and llm.model):
            raise ApiError("模型配置不完整")
        from csw.llm import LLMClient
        client = LLMClient(state.config)
        try:
            message = await asyncio.to_thread(
                client._request, [{"role": "user", "content": "ping"}]
            )
            return {
                "ok": True,
                "status": 200,
                "content": str(message.get("content") or "")[:200],
            }
        except Exception as exc:
            raise ApiError(f"连接失败：{exc}") from exc

    @app.get("/api/settings/media")
    async def get_media_settings():
        return media_settings_dict()

    @app.post("/api/settings/media")
    async def post_media_settings(payload: MediaSettingsPayload):
        cfg = state.config
        if not hasattr(cfg, "media"):
            raise ApiError("当前后端版本不支持媒体源配置")
        media = cfg.media
        provided = getattr(payload, "model_fields_set", None)
        if provided is None:
            provided = getattr(payload, "__fields_set__", set())
        if "douban_cookie" in provided:
            media.douban_cookie = payload.douban_cookie.strip()
        if "tmdb_api_key" in provided:
            media.tmdb_api_key = payload.tmdb_api_key.strip()
        if "douban_wish_users" in provided:
            media.douban_wish_users = [
                str(uid).strip() for uid in (payload.douban_wish_users or [])
                if str(uid).strip().isdigit()
            ]
        state.save_config()
        return media_settings_dict()

    @app.post("/api/douban/credential")
    async def douban_credential(payload: DoubanCredentialPayload):
        """粘贴完整 Cookie -> 后端实测豆瓣验证 -> 存库（对齐上游 /api/douban/credential）。"""
        cookie = (payload.cookie or "").strip()
        if not cookie:
            raise ApiError("Cookie 不能为空")
        dc = state.active_mods()["DoubanClient"]()
        ok, msg = await asyncio.to_thread(_verify_cookie_with, dc, cookie)
        if not ok:
            raise ApiError(msg)
        cfg = state.config
        if not hasattr(cfg, "media"):
            raise ApiError("当前后端版本不支持媒体源配置")
        cfg.media.douban_cookie = cookie
        state.save_config()
        return {"ok": True, "configured": True, "message": msg}

    @app.delete("/api/douban/credential")
    async def douban_credential_delete():
        cfg = state.config
        if hasattr(cfg, "media"):
            cfg.media.douban_cookie = ""
            state.save_config()
        return {"ok": True, "configured": False}

    @app.get("/api/douban/config")
    async def douban_config():
        media = getattr(state.config, "media", None)
        users = list(getattr(media, "douban_wish_users", []) or []) if media else []
        return {
            "configured": bool(getattr(media, "douban_cookie", "") if media else ""),
            "recommendation": {
                "configured": bool(getattr(media, "douban_cookie", "") if media else ""),
            },
            "watchProfiles": _parse_wish_profiles(users),
        }

    @app.get("/api/douban/watch-profiles")
    async def watch_profiles_list():
        users = list(getattr(getattr(state.config, "media", None), "douban_wish_users", []) or [])
        return {"profiles": _parse_wish_profiles(users)}

    @app.post("/api/douban/watch-profiles")
    async def watch_profiles_add(payload: WatchProfilePayload):
        uid = str(payload.user_id or "").strip()
        if not uid.isdigit():
            raise ApiError("豆瓣用户 ID 只能是数字")
        media = getattr(state.config, "media", None)
        if media is None:
            raise ApiError("当前后端版本不支持媒体源配置")
        users = list(getattr(media, "douban_wish_users", []) or [])
        label = str(payload.label or "").strip()
        entry = uid + ("|" + label if label else "")
        for existing in users:
            if str(existing).split("|", 1)[0].strip() == uid:
                raise ApiError("该豆瓣用户已添加")
        users.append(entry)
        media.douban_wish_users = users
        state.save_config()
        return {"ok": True, "profiles": _parse_wish_profiles(users)}

    @app.put("/api/douban/watch-profiles/{uid}")
    async def watch_profiles_update(uid: str, payload: WatchProfilePayload):
        media = getattr(state.config, "media", None)
        if media is None:
            raise ApiError("当前后端版本不支持媒体源配置")
        users = list(getattr(media, "douban_wish_users", []) or [])
        label = str(payload.label or "").strip()
        enabled = bool(payload.enabled)
        found = False
        for i, existing in enumerate(users):
            parts = str(existing).split("|", 1)
            if parts[0].strip() == uid:
                users[i] = uid + ("|" + label if label else "")
                found = True
                break
        if not found:
            raise ApiError("未找到该豆瓣用户")
        media.douban_wish_users = users
        state.save_config()
        return {"ok": True, "profiles": _parse_wish_profiles(users)}

    @app.delete("/api/douban/watch-profiles/{uid}")
    async def watch_profiles_delete(uid: str):
        media = getattr(state.config, "media", None)
        if media is None:
            raise ApiError("当前后端版本不支持媒体源配置")
        users = [u for u in (getattr(media, "douban_wish_users", []) or [])
                 if str(u).split("|", 1)[0].strip() != uid]
        media.douban_wish_users = users
        state.save_config()
        return {"ok": True, "profiles": _parse_wish_profiles(users)}

    @app.get("/api/douban/recommendations")
    async def douban_recommendations(start: int = 0, count: int = 20):
        """基于已保存 Cookie 的个性化推荐，统一海报墙格式。"""
        mods = state.active_mods()
        media = getattr(state.config, "media", None)
        cookie = getattr(media, "douban_cookie", "") if media else ""
        if not cookie:
            raise ApiError("请先在设置 → 媒体源保存豆瓣 Cookie")
        dc = mods["DoubanClient"](timeout=8, cookie=cookie)

        def load():
            out = []
            for row in dc.recommendations(count + start):
                if not row.get("img"):
                    continue
                out.append({
                    "title": row.get("title", ""), "year": row.get("year", ""),
                    "poster": row.get("img", ""), "id": row.get("id", ""),
                    "source": "douban-recommend", "rate": row.get("rate", ""),
                })
            return out

        try:
            rows = await asyncio.to_thread(load)
        except Exception as exc:  # noqa: BLE001
            raise ApiError(f"推荐加载失败：{exc}") from exc
        rows = rows[start:start + count]
        for it in rows:
            it["poster_url"] = _proxy_url(it["poster"])
        return {"items": rows, "configured": True}

    @app.post("/api/douban/login")
    async def douban_login(payload: DoubanLoginPayload):
        client = state.active_mods()["DoubanClient"]()
        result = await asyncio.to_thread(
            client.login, payload.username.strip(), payload.password.strip()
        )
        if result.get("ok"):
            cfg = state.config
            if hasattr(cfg, "media"):
                cfg.media.douban_cookie = result.get("cookie", "")
                state.save_config()
        return result

    @app.get("/api/poster-wall")
    async def poster_wall(keyword: str = ""):
        kw = (keyword or "").strip()
        if not kw:
            raise ApiError("keyword 不能为空")
        mods = state.active_mods()
        cfg = state.config
        media = getattr(cfg, "media", None)
        api_key = getattr(media, "tmdb_api_key", "") if media else ""
        errors: dict[str, str] = {}

        def douban_task() -> list[dict]:
            dc = mods["DoubanClient"](
                timeout=8,
                cookie=getattr(media, "douban_cookie", "") if media else "",
            )
            out = []
            for row in dc.search(kw, 12):
                if not row.get("img"):
                    continue
                out.append({
                    "title": row.get("title", ""), "year": row.get("year", ""),
                    "poster": row.get("img", ""), "id": row.get("id", ""),
                    "source": "douban", "rate": "",
                })
            return out

        def tmdb_task() -> list[dict]:
            tc = mods["TMDBClient"](api_key, timeout=6)
            out = []
            for row in tc.search(kw, 8):
                if not row.get("img"):
                    continue
                out.append({
                    "title": row.get("title", ""), "year": row.get("year", ""),
                    "poster": row.get("img", ""), "id": row.get("id", ""),
                    "source": "tmdb", "rate": row.get("rate", ""),
                })
            return out

        async def gather_one(name, fn):
            try:
                return await asyncio.to_thread(fn), None
            except Exception as exc:  # noqa: BLE001
                return [], str(exc)[:80]

        tasks = [asyncio.create_task(gather_one("douban", douban_task))]
        if api_key:
            tasks.append(asyncio.create_task(gather_one("tmdb", tmdb_task)))
        else:
            errors["tmdb"] = "未配置 API Key"
        gathered = await asyncio.gather(*tasks)
        items: list[dict] = []
        for (rows, err), name in zip(gathered, ["douban", "tmdb"] if api_key else ["douban"]):
            items.extend(rows)
            if err:
                errors[name] = err
        for it in items:
            it["poster_url"] = _proxy_url(it["poster"])
        return {
            "items": items, "keyword": kw, "errors": errors,
            "configured": bool(getattr(media, "douban_cookie", "") or api_key),
        }

    @app.get("/api/douban/wish")
    async def douban_wish(limit: int = 30):
        """聚合已订阅的豆瓣想看清单为海报墙条目（免登录）。"""
        mods = state.active_mods()
        cfg = state.config
        media = getattr(cfg, "media", None)
        users = list(getattr(media, "douban_wish_users", []) or []) if media else []
        if not users:
            raise ApiError("还没有配置豆瓣想看用户ID，请在设置 → 媒体源里添加")
        cookie = getattr(media, "douban_cookie", "") if media else ""

        def load_one(uid: str):
            dc = mods["DoubanClient"](timeout=8, cookie=cookie)
            out = []
            for row in dc.wish_list(uid, limit):
                if not row.get("img"):
                    continue
                out.append({
                    "title": row.get("title", ""), "year": "",
                    "poster": row.get("img", ""), "id": row.get("id", "") or uid,
                    "source": "douban-wish", "rate": "",
                })
            return out

        async def gather_one(uid):
            try:
                return await asyncio.to_thread(load_one, uid), None
            except Exception as exc:  # noqa: BLE001
                return [], str(exc)[:80]

        tasks = [asyncio.create_task(gather_one(uid)) for uid in users[:5]]
        gathered = await asyncio.gather(*tasks)
        items: list[dict] = []
        errors: dict[str, str] = {}
        seen: set[str] = set()
        for (rows, err), uid in zip(gathered, users[:5]):
            if err:
                errors[uid] = err
            for it in rows:
                key = it["title"]
                if key in seen:
                    continue
                seen.add(key)
                it["poster_url"] = _proxy_url(it["poster"])
                items.append(it)
        return {
            "items": items, "users": users[:5], "errors": errors,
            "configured": True,
        }

    @app.get("/api/douban/daily")
    async def douban_daily(tag: str = "热门", limit: int = 30):
        """每日推荐：豆瓣公开榜单（免登录），统一海报墙条目格式。"""
        mods = state.active_mods()
        media = getattr(state.config, "media", None)
        cookie = getattr(media, "douban_cookie", "") if media else ""

        def load():
            dc = mods["DoubanClient"](timeout=8, cookie=cookie)
            out = []
            for row in dc.daily_recommend(tag, limit):
                if not row.get("img"):
                    continue
                out.append({
                    "title": row.get("title", ""), "year": row.get("year", ""),
                    "poster": row.get("img", ""), "id": row.get("id", ""),
                    "source": "douban-daily", "rate": row.get("rate", ""),
                })
            return out

        try:
            rows = await asyncio.to_thread(load)
        except Exception as exc:  # noqa: BLE001
            raise ApiError(f"每日推荐加载失败：{exc}") from exc
        for it in rows:
            it["poster_url"] = _proxy_url(it["poster"])
        return {"items": rows, "tag": tag, "configured": True}

    @app.get("/api/connections/check")
    async def check_connections():
        """并发检测 PanSou / 豆瓣 / TMDB / 夸克 Cookie 的连通性。
        区分「网络不通」与「服务不可达」，每项返回 ok / latency_ms / message。"""
        cfg = state.config
        media = getattr(cfg, "media", None)

        def probe(name: str, url: str, *, method: str = "GET",
                  timeout: float = 6.0) -> dict:
            start = time.monotonic()
            try:
                resp = httpx.request(method, url, timeout=timeout, follow_redirects=True)
                ms = int((time.monotonic() - start) * 1000)
                if 200 <= resp.status_code < 400:
                    return {"name": name, "ok": True, "latency_ms": ms,
                            "message": f"HTTP {resp.status_code}"}
                if resp.status_code in (401, 403, 418):
                    return {"name": name, "ok": True, "latency_ms": ms,
                            "message": f"HTTP {resp.status_code}（可达·疑似反爬）"}
                return {"name": name, "ok": False, "latency_ms": ms,
                        "message": f"服务返回 HTTP {resp.status_code}"}
            except httpx.TimeoutException:
                ms = int((time.monotonic() - start) * 1000)
                return {"name": name, "ok": False, "latency_ms": ms,
                        "message": "超时：网络不通或服务不可达"}
            except Exception as exc:  # noqa: BLE001
                ms = int((time.monotonic() - start) * 1000)
                return {"name": name, "ok": False, "latency_ms": ms,
                        "message": f"连接失败：{str(exc)[:60]}"}

        pansou = (cfg.search.pansou_base_url or "").rstrip("/")
        api_key = getattr(media, "tmdb_api_key", "") if media else ""
        checks = {
            "pansou": (f"{pansou}/api/search?kw=test",) if pansou else None,
            "douban": ("https://movie.douban.com/j/subject_suggest?q=test",),
            "tmdb": (f"https://api.themoviedb.org/3/movie/popular?api_key={api_key}",) if api_key else None,
        }
        tasks = []
        names = []
        for name, args in checks.items():
            if args is None:
                continue
            tasks.append(asyncio.create_task(asyncio.to_thread(probe, name, args[0])))
            names.append(name)
        # 夸克 cookie：用现有 drive list 探测，单独处理
        quark_cookie = cfg.search.quark_cookie or ""
        if quark_cookie:
            async def quark_probe():
                start = time.monotonic()
                try:
                    mods = state.active_mods()
                    cookie = await asyncio.to_thread(mods["quark_cookie"], cfg, mods)
                    if not cookie:
                        return {"name": "quark", "ok": False, "latency_ms": 0, "message": "Cookie 已失效"}
                    return {"name": "quark", "ok": True,
                            "latency_ms": int((time.monotonic() - start) * 1000), "message": "Cookie 可用"}
                except Exception as exc:  # noqa: BLE001
                    return {"name": "quark", "ok": False, "latency_ms": 0,
                            "message": f"校验失败：{str(exc)[:60]}"}
            tasks.append(asyncio.create_task(quark_probe()))
            names.append("quark")
        results = await asyncio.gather(*tasks) if tasks else []
        items = list(results)
        for name, args in checks.items():
            if args is None:
                items.append({"name": name, "ok": False, "latency_ms": 0, "message": "未配置"})
        if not quark_cookie:
            items.append({"name": "quark", "ok": False, "latency_ms": 0, "message": "未配置 Cookie"})
        order = {"pansou": 0, "douban": 1, "tmdb": 2, "quark": 3}
        items.sort(key=lambda x: order.get(x.get("name"), 9))
        return {"items": items, "all_ok": all(x["ok"] for x in items)}

    @app.get("/api/settings/search")
    async def get_search_settings():
        return search_settings_dict()

    @app.post("/api/settings/search")
    async def post_search_settings(payload: SearchSettingsPayload):
        old_search = state.config.search
        provided = getattr(payload, "model_fields_set", None)
        if provided is None:
            provided = getattr(payload, "__fields_set__", set())

        sources = []
        if "sources" in provided:
            for source in payload.sources:
                if source not in sources:
                    sources.append(source)
            if not sources:
                raise ApiError("至少启用一个搜索源")
            available = set(SEARCH_SOURCE_OPTIONS)
            for source in sources:
                if source == "cloudsaver":
                    raise ApiError("CloudSaver 已从设置页下线，目前只支持 pansou 搜索源")
                if source not in available and not source.startswith("ext:"):
                    raise ApiError(f"未知搜索源：{source}")
        else:
            sources = list(old_search.sources)

        pansou_base_url = (
            payload.pansou_base_url.strip().rstrip("/")
            if "pansou_base_url" in provided
            else old_search.pansou_base_url
        )
        if (
            ("sources" in provided or "pansou_base_url" in provided)
            and "pansou" in sources
            and not pansou_base_url
        ):
            raise ApiError("启用 pansou 必须填写地址")
        pansou_timeout = (
            max(1, min(120, payload.pansou_timeout))
            if "pansou_timeout" in provided
            else old_search.pansou_timeout
        )
        pansou_refresh = (
            payload.pansou_refresh
            if "pansou_refresh" in provided
            else old_search.pansou_refresh
        )

        builtin_enabled = (
            bool(payload.builtin_enabled)
            if "builtin_enabled" in provided
            else bool(getattr(old_search, "builtin_enabled", True))
        )
        quark_cookie = payload.quark_cookie.strip() or old_search.quark_cookie
        external_sources = (
            [s for s in payload.external_sources
             if isinstance(s, dict) and "{keyword}" in str(s.get("url_template") or "")]
            if "external_sources" in provided
            else list(getattr(old_search, "external_sources", []) or [])
        )
        state.config.search = SearchConfig(
            sources=sources,
            builtin_enabled=builtin_enabled,
            pansou_base_url=pansou_base_url,
            pansou_timeout=pansou_timeout,
            pansou_refresh=pansou_refresh,
            quark_cookie=quark_cookie,
            reply_style=old_search.reply_style,
            external_sources=external_sources,
        )
        state.save_config()
        return search_settings_dict()

    @app.post("/api/quark/login/start")
    async def start_quark_qr_login():
        state.quark_login = {}
        request_id = str(uuid4())
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Referer": "https://pan.quark.cn/",
            "Origin": "https://pan.quark.cn",
        }
        try:
            response = await asyncio.to_thread(
                httpx.get,
                "https://uop.quark.cn/cas/ajax/getTokenForQrcodeLogin",
                params={"client_id": 532, "v": "1.2", "request_id": request_id},
                headers=headers,
                timeout=15,
            )
            if not (200 <= response.status_code < 300):
                raise RuntimeError(f"HTTP {response.status_code}")
            data = response.json()
            if data.get("status") != 2000000:
                message = (
                    data.get("message")
                    or data.get("msg")
                    or f"status {data.get('status')}"
                )
                raise RuntimeError(str(message))
            members = (data.get("data") or {}).get("members") or {}
            token = str(members.get("token") or "").strip()
            if not token:
                raise RuntimeError("响应缺少 token")
            qr_url = (
                f"https://su.quark.cn/4_eMHBJ?token={token}"
                "&client_id=532&ssb=weblogin&uc_param_str="
                "&uc_biz_str=S:custom|OPT:SAREA@0|OPT:IMMERSIVE@1|OPT:BACK_BTN_STYLE@0"
            )
            png = await asyncio.to_thread(qr_png_bytes, qr_url)
            if not png:
                raise RuntimeError("二维码生成失败")
        except Exception as exc:
            raise HTTPException(400, f"获取二维码失败：{exc}") from exc

        state.quark_login = {
            "token": token,
            "request_id": request_id,
            "created_at": time.time(),
        }
        return {
            "ok": True,
            "qr_png": base64.b64encode(png).decode("ascii"),
            "token": token,
            "request_id": request_id,
        }

    @app.get("/api/quark/login/status")
    async def get_quark_qr_login_status():
        login = state.quark_login
        if not login:
            return {"ok": False, "status": "idle"}
        if time.time() - float(login.get("created_at", 0)) > 180:
            state.quark_login = {}
            return {"ok": False, "status": "expired"}

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Referer": "https://pan.quark.cn/",
            "Origin": "https://pan.quark.cn",
        }
        try:
            response = await asyncio.to_thread(
                httpx.get,
                "https://uop.quark.cn/cas/ajax/getServiceTicketByQrcodeToken",
                params={
                    "client_id": 532,
                    "v": "1.2",
                    "token": login["token"],
                    "request_id": login["request_id"],
                },
                headers=headers,
                timeout=15,
            )
            data = response.json()
            st = data.get("status")
            if st != 2000000:
                if st == 50004002:
                    state.quark_login = {}
                    return {"ok": False, "status": "expired",
                            "message": "登录请求已过期，请重新扫码（需在夸克 App 内扫码并确认）"}
                if st == 50004004:
                    state.quark_login = {}
                    return {"ok": False, "status": "canceled", "message": "已取消登录"}
                return {"ok": True, "status": "waiting"}

            members = (data.get("data") or {}).get("members") or {}
            service_ticket = str(members.get("service_ticket") or "").strip()
            if not service_ticket:
                state.quark_login = {}
                return {"ok": False, "status": "no_cookie"}

            info = await asyncio.to_thread(
                httpx.get,
                (
                    "https://pan.quark.cn/account/info"
                    f"?st={quote(service_ticket, safe='')}&lw=scan"
                ),
                headers=headers,
                timeout=15,
            )
            cookies = {}
            for item in info.cookies.jar:
                domain = str(getattr(item, "domain", "")).lstrip(".").lower()
                if domain == "quark.cn" or domain.endswith(".quark.cn"):
                    cookies[item.name] = item.value
            cookie = "; ".join(f"{name}={value}" for name, value in cookies.items())
        except Exception as exc:
            state.quark_login = {}
            return {"ok": False, "status": "error", "message": str(exc)}

        if "__pus" not in cookies or "__uid" not in cookies:
            state.quark_login = {}
            return {"ok": False, "status": "no_cookie"}

        state.config.search.quark_cookie = cookie
        state.save_config()
        state.quark_login = {}
        return {
            "ok": True,
            "status": "confirmed",
            "cookie_masked": _mask(cookie),
        }

    @app.post("/api/settings/quark/test")
    async def test_quark_settings():
        mods = state.active_mods()
        try:
            cookie = await asyncio.to_thread(
                mods["quark_cookie"], state.config, mods
            )
        except Exception as exc:
            raise ApiError(f"夸克校验失败：{exc}") from exc
        if not cookie:
            raise ApiError("还没有配置夸克 cookie")
        try:
            drive = await state.drive()
            items = await asyncio.to_thread(drive.list_dir, "0")
        except Exception as exc:
            raise ApiError(f"夸克校验失败：{exc}") from exc
        return {
            "ok": True,
            "root_count": len(items),
            "sample": [item.name for item in items[:5]],
            "cookie_source": "config" if state.config.search.quark_cookie else "",
        }

    @app.get("/api/accounts")
    async def accounts():
        return [{
            "bot_id": account.bot_id,
            "note": account.note,
            "user_id": _mask(account.user_id, 4),
            "stale": account.stale,
            "last_active_ms": account.last_active_ms,
        } for account in state.store.load()]

    @app.post("/api/accounts/note")
    async def account_note(payload: AccountNotePayload):
        bot_id = payload.bot_id.strip()
        if not bot_id:
            raise ApiError("bot_id 不能为空")
        if not state.store.set_note(bot_id, payload.note.strip()):
            raise ApiError("未找到账号", status=404)
        return {"ok": True}

    async def bind_prompt(_prompt: str) -> str:
        future = state.bind.get("future")
        if future is None:
            raise ILinkError("没有等待中的配对码")
        state.bind["status"] = "need_verifycode"
        return str(await future)

    async def bind_qr(url: str) -> None:
        png = await asyncio.to_thread(qr_png_bytes, url)
        state.bind.update({
            "status": "waiting", "qrcode_url": url,
            "qr_png": base64.b64encode(png).decode("ascii") if png else "",
        })

    async def run_bind(note: str = "") -> None:
        service = ImService(
            state.store, runtime.on_message,
            base_url=state.config.im.base_url, note=note,
        )
        try:
            account = await service.bind(state.store.tokens(), on_qr=bind_qr, on_prompt=bind_prompt)
            state.bind.update({
                "status": "confirmed", "bot_id": account.bot_id,
                "qrcode_url": "", "qr_png": "",
            })
        except asyncio.CancelledError:
            state.bind["status"] = "canceled"
            raise
        except Exception as exc:
            state.bind.update({"status": "error", "error": str(exc), "qrcode_url": "", "qr_png": ""})

    @app.post("/api/bind/start")
    async def bind_start(payload: BindPayload | None = None):
        if state.bind.get("status") in ("starting", "waiting", "need_verifycode"):
            raise ApiError("已有绑定任务进行中", status=409)
        note = (payload.note if payload else "").strip()
        state.bind = {
            "status": "starting", "bot_id": "", "qrcode_url": "", "qr_png": "",
            "error": "", "task": None, "future": None, "note": note,
        }
        state.bind["future"] = asyncio.get_running_loop().create_future()
        state.bind["task"] = asyncio.create_task(run_bind(note))
        for _ in range(200):
            if state.bind["qrcode_url"] or state.bind["status"] in ("error", "confirmed"):
                break
            await asyncio.sleep(0.05)
        if state.bind["status"] == "error":
            raise ApiError(state.bind["error"] or "启动绑定失败")
        return {
            "status": state.bind["status"],
            "qrcode_url": state.bind["qrcode_url"],
            "qrcode_img_content": state.bind["qrcode_url"],
            "qr_png": "/qr/current.png",
        }

    @app.get("/api/bind/status")
    async def bind_status():
        item = state.bind
        status = item.get("status", "idle")
        task = item.get("task")
        if task is not None and task.done() and status in ("waiting", "need_verifycode", "starting"):
            status = "idle"
        return {
            "status": status, "bot_id": item.get("bot_id", ""),
            "error": item.get("error", ""), "qrcode_url": item.get("qrcode_url", ""),
        }

    @app.post("/api/bind/verifycode")
    async def bind_verifycode(payload: VerifyCodePayload):
        future = state.bind.get("future")
        if future is None or future.done():
            raise ApiError("当前没有等待配对码的绑定任务")
        code = payload.code.strip()
        if not code:
            raise ApiError("配对码不能为空")
        future.set_result(code)
        return {"ok": True}

    @app.post("/api/bind/cancel")
    async def bind_cancel():
        task = state.bind.get("task")
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        future = state.bind.get("future")
        if future is not None and not future.done():
            future.cancel()
        state.bind["status"] = "canceled"
        state.bind["qrcode_url"] = ""
        state.bind["qr_png"] = ""
        return {"ok": True}

    @app.get("/qr/current.png")
    async def current_qr():
        raw = state.bind.get("qr_png", "")
        if not raw:
            raise HTTPException(status_code=404, detail="二维码不可用")
        return Response(base64.b64decode(raw), media_type="image/png")

    @app.post("/api/unbind")
    async def unbind(payload: UnbindPayload):
        accounts = state.store.load()
        if payload.all:
            state.store.save([])
            return {"ok": True, "removed": len(accounts)}
        if not state.store.remove(payload.bot_id.strip()):
            raise ApiError("未找到账号", status=404)
        return {"ok": True, "removed": 1}

    @app.post("/api/search")
    async def search(payload: SearchPayload):
        keyword = payload.keyword.strip()
        if not keyword:
            raise ApiError("keyword 不能为空")
        try:
            data = await search_items(state.active_mods(), state.config, keyword)
            data["poster_url"] = _proxy_url(data.get("poster_url", ""))
            lv = state.active_mods().get("link_validity")
            if lv and data.get("results"):
                lv.update(data["results"])
                data["results"] = lv.annotate(data["results"])
            return data
        except Exception as exc:
            raise ApiError(f"搜索失败：{exc}") from exc

    @app.post("/api/save")
    async def save(payload: SavePayload):
        if payload.index < 1:
            raise ApiError("index 必须从 1 开始")
        data = await search_items(state.active_mods(), state.config, payload.keyword.strip())
        results = data["results"]
        if payload.index > len(results):
            raise ApiError(f"当前只有 1-{len(results)} 号")
        picked = results[payload.index - 1]
        mods = state.active_mods()
        config = state.config
        try:
            cookie = await asyncio.to_thread(mods["quark_cookie"], config, mods)
            if not cookie:
                raise ApiError("没有可用的夸克 cookie")
            parent = config.watch.items[0].save_path if config.watch.items else "/"
            parent = parent or "/"
            folder = mods["sanitize_name"](picked["title"])
            saver = mods["QuarkSaver"](cookie)

            def do_save():
                return saver.save(
                    picked["url"], parent, folder, max_wait=config.save.max_wait,
                    batch_size=config.save.batch_size, max_depth=config.save.max_depth,
                )

            result = await asyncio.to_thread(do_save)
            webdav_service.invalidate_paths(parent, parent.rstrip("/") + "/" + folder)
            return {"ok": True, "message": f"已保存「{picked['title']}」\n{result.summary()}"}
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(f"保存失败：{exc}") from exc

    @app.get("/api/watch")
    async def get_watch():
        mods = state.active_mods()
        config = state.config
        store_path = mods["store_path_provider"](config)
        stats = {}
        try:
            with mods["state_lock"](store_path, timeout=3):
                snapshot = mods["StateStore"](store_path)
                keywords = list(dict.fromkeys(
                    [item.keyword for item in config.watch.items]
                    + list(snapshot.data.get("keywords", {}).keys())
                ))
                for keyword in keywords:
                    stats[keyword] = snapshot.stats(keyword)
        except TimeoutError as exc:
            raise ApiError("快照正被占用，请稍后再试", status=503) from exc
        return {
            "items": [_watch_dict(item) for item in config.watch.items],
            "stats": stats,
        }

    @app.post("/api/watch")
    async def add_watch(payload: WatchPayload):
        _validate_watch(payload)
        if any(item.keyword == payload.keyword.strip() for item in state.config.watch.items):
            raise ApiError("关键词已存在")
        item = _watch_item_from(payload)
        state.config.watch.items.append(item)
        state.save_config()
        return {"ok": True, "item": _watch_dict(item)}

    @app.post("/api/watch/reorder")
    async def reorder_watch(payload: WatchReorderPayload):
        by_keyword = {item.keyword: item for item in state.config.watch.items}
        ordered = []
        seen = set()
        for keyword in payload.keywords:
            item = by_keyword.get(keyword)
            if item is not None and keyword not in seen:
                ordered.append(item)
                seen.add(keyword)
        ordered.extend(
            item for item in state.config.watch.items
            if item.keyword not in seen
        )
        state.config.watch.items = ordered
        state.save_config()
        return {"ok": True, "keywords": [item.keyword for item in ordered]}

    @app.put("/api/watch/{keyword}")
    async def update_watch(keyword: str, payload: WatchPayload):
        _validate_watch(payload)
        target = next((item for item in state.config.watch.items if item.keyword == keyword), None)
        if target is None:
            raise ApiError("未找到关键词", status=404)
        updated = _watch_item_from(payload)
        state.config.watch.items[state.config.watch.items.index(target)] = updated
        state.save_config()
        return {"ok": True, "item": _watch_dict(updated)}

    @app.post("/api/watch/{keyword}/run")
    async def run_watch(keyword: str):
        item = next((i for i in state.config.watch.items if i.keyword == keyword), None)
        if item is None:
            raise ApiError("未找到追更项", status=404)
        mods = state.active_mods()
        try:
            if getattr(item, "mode", "keyword") == "share":
                status, note = await asyncio.to_thread(
                    follow_share, state.config, mods, item
                )
            else:
                from csw.commands.write import follow_once
                note = await follow_once(_RunCtx(mods), state.config, keyword)
                status = "created"
        except Exception as exc:
            raise ApiError(f"追更执行失败：{exc}") from exc
        return {"ok": status != "failed", "status": status, "note": note}

    @app.delete("/api/watch/{keyword}")
    async def delete_watch(keyword: str):
        before = len(state.config.watch.items)
        state.config.watch.items = [item for item in state.config.watch.items if item.keyword != keyword]
        if len(state.config.watch.items) == before:
            raise ApiError("未找到关键词", status=404)
        state.save_config()
        return {"ok": True}

    @app.get("/api/drive")
    async def drive_list(path: str = ""):
        path = state.active_mods()["norm_path"](path or "/")
        if not state.allowed(path):
            return JSONResponse({
                "detail": "路径不在白名单内", "allowed_roots": state.roots(),
            }, status_code=403)
        try:
            _fid, items = await state.list_dir(path)
            return {"path": path, "items": items, "allowed_roots": state.roots()}
        except Exception as exc:
            raise ApiError(f"列目录失败：{exc}") from exc

    @app.post("/api/drive/delete")
    async def drive_delete(request: Request, payload: PathPayload):
        t0 = time.monotonic()
        state.prune_pending()
        raw_paths = _payload_paths(payload)
        if not raw_paths:
            raise ApiError("未指定路径")
        norm = state.active_mods()["norm_path"]
        roots_norm = [norm(root) for root in state.roots()]
        items = []
        for rp in raw_paths:
            path = norm(rp)
            if not state.allowed(path):
                raise ApiError("路径不在白名单内，允许的根目录：" + "、".join(state.roots()), status=403)
            if path in roots_norm:
                raise ApiError("不允许删除白名单根目录本身")
            try:
                items.append(await state.stat(path))
            except Exception as exc:
                raise ApiError(f"找不到路径：{exc}") from exc
        origin = _origin(request)
        state.pending[origin] = {
            "fids": [it.fid for it in items],
            "paths": [it.path or norm(rp) for it, rp in zip(items, raw_paths)],
            "names": [it.name for it in items],
            "created": time.time(),
        }
        names = "、".join(str(it.path or "") for it in items)
        return {
            "ok": True, "pending": True,
            "message": f"待确认删除：{names}（10 分钟内有效，文件将进入回收站）",
            "items": [{"name": it.name, "path": it.path or ""} for it in items],
            "elapsed_ms": int((time.monotonic() - t0) * 1000),
        }

    @app.post("/api/drive/delete/confirm")
    async def drive_delete_confirm(request: Request):
        """提交即返回 task_id，由前端轮询 /api/drive/task/status，避免长时间无反馈。"""
        t0 = time.monotonic()
        state.prune_pending()
        origin = _origin(request)
        pending = state.pending.pop(origin, None)
        if pending is None:
            raise ApiError("没有待确认的删除操作")
        drive = await state.drive()
        try:
            # 兼容同步删除驱动（delete_sync / delete 返回 fids）与异步任务型驱动（返回 task_id 由前端轮询）。
            delete_fn = getattr(drive, "delete", None) or getattr(drive, "delete_sync", None)
            task_id = await asyncio.to_thread(delete_fn, pending["fids"])
            if not inspect.iscoroutinefunction(delete_fn) and not isinstance(task_id, (str, int)):
                return {
                    "ok": True,
                    "message": f"已删除：{'、'.join(pending['names'])}",
                    "elapsed_ms": int((time.monotonic() - t0) * 1000),
                }
        except Exception as exc:
            raise ApiError(f"删除提交失败：{exc}") from exc
        return {
            "ok": True, "submitted": True, "task_id": str(task_id),
            "message": f"删除已提交：{'、'.join(pending['names'])}（夸克后台处理中）",
            "elapsed_ms": int((time.monotonic() - t0) * 1000),
        }

    @app.get("/api/drive/task/status")
    async def drive_task_status(task_id: str):
        """非阻塞单次查询夸克任务状态：2=完成，3/4/-1=失败，其余=进行中。"""
        drive = await state.drive()
        try:
            data = await asyncio.to_thread(
                drive._request, "GET", "/task",
                params={"task_id": str(task_id), "retry_index": 0},
            )
        except Exception as exc:
            raise ApiError(f"任务状态查询失败：{exc}") from exc
        status = int(data.get("status") or 0)
        return {
            "ok": True, "status": status,
            "done": status == 2, "failed": status in (3, 4, -1),
            "message": str(data.get("message") or ""),
        }

    @app.post("/api/drive/delete/cancel")
    async def drive_delete_cancel(request: Request):
        state.pending.pop(_origin(request), None)
        return {"ok": True, "message": "已取消删除操作"}

    @app.post("/api/drive/share")
    async def drive_share(payload: PathPayload):
        t0 = time.monotonic()
        raw_paths = _payload_paths(payload)
        if not raw_paths:
            raise ApiError("未指定路径")
        norm = state.active_mods()["norm_path"]
        items = []
        for rp in raw_paths:
            path = norm(rp)
            if not state.allowed(path):
                raise ApiError("路径不在白名单内", status=403)
            try:
                items.append(await state.stat(path))
            except Exception as exc:
                raise ApiError(f"找不到路径：{exc}") from exc
        try:
            drive = await state.drive()
            result = await asyncio.to_thread(drive.share, [it.fid for it in items], items[0].name or "分享")
            return {
                "ok": True, "share_url": result.url, "passcode": result.passcode,
                "elapsed_ms": int((time.monotonic() - t0) * 1000),
            }
        except Exception as exc:
            raise ApiError(f"分享失败：{exc}") from exc

    @app.post("/api/drive/move")
    async def drive_move(payload: TargetPayload):
        t0 = time.monotonic()
        raw_paths = _payload_paths(payload)
        if not raw_paths:
            raise ApiError("未指定路径")
        norm = state.active_mods()["norm_path"]
        target = norm(payload.target)
        paths = [norm(rp) for rp in raw_paths]
        if any(not state.allowed(p) for p in paths) or not state.allowed(target):
            raise ApiError("路径或目标不在白名单内", status=403)
        try:
            items = [await state.stat(p) for p in paths]
            drive = await state.drive()
            target_fid = await asyncio.to_thread(drive.resolve_path, target)
            await asyncio.to_thread(drive.move, [it.fid for it in items], target_fid)
            inv = list(paths) + [target, target.rstrip("/") + "/"]
            for it in items:
                inv.append(target.rstrip("/") + "/" + str(it.name or ""))
            webdav_service.invalidate_paths(*inv)
            return {"ok": True, "message": f"已移动：{'、'.join(str(it.name) for it in items)} → {target}", "elapsed_ms": int((time.monotonic() - t0) * 1000)}
        except Exception as exc:
            raise ApiError(f"移动失败：{exc}") from exc

    @app.post("/api/drive/rename")
    async def drive_rename(payload: RenamePayload):
        t0 = time.monotonic()
        path = state.active_mods()["norm_path"](payload.path)
        if not state.allowed(path):
            raise ApiError("路径不在白名单内", status=403)
        if not payload.new_name.strip() or "/" in payload.new_name:
            raise ApiError("新名称无效")
        try:
            item = await state.stat(path)
            drive = await state.drive()
            await asyncio.to_thread(drive.rename, item.fid, payload.new_name.strip())
            return {"ok": True, "message": f"已重命名：{item.name} → {payload.new_name.strip()}", "elapsed_ms": int((time.monotonic() - t0) * 1000)}
        except Exception as exc:
            raise ApiError(f"重命名失败：{exc}") from exc

    @app.get("/api/poster")
    async def poster(url: str):
        if not url.startswith(("http://", "https://")):
            raise ApiError("无效海报地址")
        import requests
        try:
            referer = "https://www.themoviedb.org/" if "tmdb" in url else "https://movie.douban.com/"
            response = await asyncio.to_thread(
                requests.get, url, headers={"Referer": referer}, timeout=15,
            )
            response.raise_for_status()
            return Response(response.content, media_type=response.headers.get("content-type", "image/jpeg"))
        except Exception as exc:
            raise ApiError(f"海报加载失败：{exc}") from exc

    @app.get("/", response_class=HTMLResponse)
    async def index():
        return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

    @app.get("/app.js")
    async def app_js():
        return Response((STATIC_DIR / "app.js").read_text(encoding="utf-8"), media_type="text/javascript", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

    @app.get("/styles.css")
    async def styles_css():
        return Response((STATIC_DIR / "styles.css").read_text(encoding="utf-8"), media_type="text/css", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

    @app.get("/liquid-glass.css")
    async def liquid_glass_css():
        return Response((STATIC_DIR / "liquid-glass.css").read_text(encoding="utf-8"), media_type="text/css", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

    @app.get("/liquid-glass.js")
    async def liquid_glass_js():
        return Response((STATIC_DIR / "liquid-glass.js").read_text(encoding="utf-8"), media_type="text/javascript", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

    @app.get("/extension.zip")
    async def extension_zip():
        data = (STATIC_DIR / "cloudsaver-cookie-sync.zip").read_bytes()
        return Response(data, media_type="application/zip", headers={
            "Content-Disposition": 'attachment; filename="cloudsaver-cookie-sync.zip"',
            "Cache-Control": "no-cache, no-store, must-revalidate",
        })

    def webdav_status_dict() -> dict:
        cfg = getattr(state.config, "webdav", None)
        return {
            "running": webdav_service.running,
            "enabled": bool(getattr(cfg, "enabled", False)),
            "port": int(getattr(cfg, "port", 5246) or 5246),
            "host": str(getattr(cfg, "host", "") or ""),
            "detected_hosts": webdav_service.detected_hosts(),
            "path": "/dav",
            "transcode_302": bool(getattr(cfg, "transcode_302", False)),
            "tv_authorized": bool(getattr(cfg, "tv_refresh_token", "")),
            **webdav_service.tv_status_dict(),
        }

    @app.get("/api/media/files")
    async def media_files(path: str = "/", recursive: bool = True):
        """P1 媒体库：列出本机 WebDAV /dav 下的视频文件。"""
        try:
            return await asyncio.to_thread(scan_webdav_videos, webdav_service, path, recursive)
        except Exception as exc:
            raise ApiError(f"扫描 WebDAV 媒体失败：{exc}") from exc

    @app.post("/api/media/scrape")
    async def media_scrape(payload: ScrapePayload = ScrapePayload()):
        """P2 刮削：豆瓣优先 → TMDB 兜底，海报缓存 + 索引落盘。"""
        cfg = state.config
        media = getattr(cfg, "media", None)
        cookie = getattr(media, "douban_cookie", "") if media else ""
        api_key = getattr(media, "tmdb_api_key", "") if media else ""
        mods = state.active_mods()
        douban = mods["DoubanClient"](timeout=8, cookie=cookie)
        tmdb = None
        if api_key:
            try:
                tmdb = mods["TMDBClient"](api_key, timeout=8)
            except Exception:
                tmdb = None
        try:
            return await asyncio.to_thread(
                scrape_media, webdav_service, douban, tmdb, media_data_dir,
                payload.path, payload.recursive,
            )
        except Exception as exc:
            raise ApiError(f"刮削失败：{exc}") from exc

    @app.get("/api/media/items")
    async def media_items(type: str = "", q: str = "", source: str = ""):
        _, index_path = data_dirs(media_data_dir)
        index = await asyncio.to_thread(load_index, index_path)
        st = await asyncio.to_thread(load_state, media_state_path)
        items = merge_skip(merge_progress(query_items(index, type, q, source), st), st)
        return {"items": items, "updated_at": index.get("updated_at", "")}

    @app.get("/api/media/detail/{item_id}")
    async def media_detail(item_id: str):
        _, index_path = data_dirs(media_data_dir)
        index = await asyncio.to_thread(load_index, index_path)
        item = get_detail(index, item_id)
        if item is None:
            raise ApiError("未找到媒体条目", 404)
        st = await asyncio.to_thread(load_state, media_state_path)
        return merge_skip(merge_progress([item], st), st)[0]

    @app.get("/api/media/subtitles")
    async def media_subtitles(path: str = "", mode: str = "same"):
        """F14 字幕：发现同目录可挂载字幕(SRT/VTT/TTML)，url 为 /dav 路径。"""
        try:
            return await asyncio.to_thread(list_webdav_subtitles, webdav_service, path, mode)
        except Exception as exc:
            raise ApiError(f"字幕扫描失败：{exc}") from exc

    @app.get("/api/media/online-subtitles/search")
    async def online_subtitles_search(q: str = "", path: str = "", size: int = 0):
        """F16 中文源优先的在线字幕检索；上游不可达时返回 sources 状态而非 500。"""
        try:
            return await asyncio.to_thread(search_online_subtitles, q, path, size)
        except Exception as exc:
            raise ApiError(f"在线字幕搜索失败：{exc}") from exc

    @app.post("/api/media/online-subtitles/download")
    async def online_subtitles_download(payload: dict):
        """F16 下载在线字幕并上传到视频同目录，随后刷新 F14 同名挂载。"""
        url = str((payload or {}).get("url") or "").strip()
        vpath = str((payload or {}).get("path") or "").strip()
        item = (payload or {}).get("item") or {}
        if not url.startswith(("http://", "https://")) or not vpath:
            raise ApiError("缺少合法字幕地址或视频路径", 400)
        try:
            raw = await asyncio.to_thread(download_subtitle, url)
            name = subtitle_filename(vpath, item)
            res = await asyncio.to_thread(upload_subtitle_for_video, webdav_service, vpath, name, raw)
            return {"ok": True, "name": name, "path": posixpath.join(posixpath.dirname(vpath), name),
                    "size": res.get("size") or len(raw)}
        except Exception as exc:
            raise ApiError(f"在线字幕下载失败：{exc}") from exc

    @app.get("/api/media/state")
    async def media_state_get():
        data = await asyncio.to_thread(load_state, media_state_path)
        return {**data, **state_summary(data)}

    @app.post("/api/media/progress")
    async def media_progress_post(payload: MediaProgressPayload):
        """P3 播放进度回写；time<=0 或临近结尾视为清空。"""
        def work():
            data = load_state(media_state_path)
            set_progress(data, payload.path, payload.time, payload.duration)
            save_state(media_state_path, data)
            return {"progress": data["progress"], **state_summary(data)}
        try:
            return await asyncio.to_thread(work)
        except Exception as exc:
            raise ApiError(f"进度回写失败：{exc}") from exc

    @app.post("/api/media/skip")
    async def media_skip_post(payload: MediaSkipPayload):
        """P3 单片 F06 片头片尾配置；clear=true 清除单片配置回退全局。"""
        def work():
            data = load_state(media_state_path)
            if payload.clear:
                clear_skip(data, payload.path)
            else:
                set_skip(data, payload.path, payload.intro_end,
                         payload.outro_start, payload.auto_skip)
            save_state(media_state_path, data)
            return {"skip": data["skip"], **state_summary(data)}
        try:
            return await asyncio.to_thread(work)
        except Exception as exc:
            raise ApiError(f"单片跳过配置保存失败：{exc}") from exc

    @app.get("/api/media/poster/{key}")
    async def media_poster(key: str):
        if not POSTER_KEY_RE.match(key or ""):
            raise ApiError("无效海报键", 404)
        poster_dir, _ = data_dirs(media_data_dir)
        target = poster_file_path(poster_dir, key)
        if not target.is_file():
            raise ApiError("海报未缓存", 404)
        return Response(target.read_bytes(), media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/api/webdav/cred")
    async def webdav_cred(request: Request):
        """返回当前登录会话派生的 WebDAV 用户名与 token(sid)，供一键推送复制配置。
        token 绑定会话，退出登录或会话过期即失效。"""
        sid = getattr(request.state, "session_sid", "") or ""
        username = getattr(request.state, "username", "") or auth.user_of(sid)
        if not username or not sid:
            raise ApiError("未登录或会话已失效，请重新登录", 401)
        return {"username": username, "token": sid}

    @app.get("/api/webdav/status")
    async def webdav_status():
        return webdav_status_dict()

    @app.post("/api/webdav/start")
    async def webdav_start(payload: WebDAVStartPayload):
        port = max(1, min(65535, int(payload.port or 5246)))
        host = (payload.host or "").strip()
        try:
            await asyncio.to_thread(webdav_service.start, port, host)
        except Exception as exc:
            raise ApiError(f"WebDAV 启动失败：{exc}") from exc
        cfg = getattr(state.config, "webdav", None)
        if cfg is not None:
            cfg.port = port
            cfg.host = host
            cfg.enabled = True
            state.save_config()
        return webdav_status_dict()

    @app.post("/api/webdav/stop")
    async def webdav_stop():
        webdav_service.stop()
        cfg = getattr(state.config, "webdav", None)
        if cfg is not None:
            cfg.enabled = False
            state.save_config()
        return webdav_status_dict()

    @app.post("/api/webdav/transcode")
    async def webdav_transcode(payload: WebDAVTranscodePayload):
        cfg = getattr(state.config, "webdav", None)
        if cfg is not None:
            cfg.transcode_302 = bool(payload.enabled)
            state.save_config()
        if payload.enabled:
            try:
                webdav_service.clear_tv_state()
            except Exception:
                pass
        return webdav_status_dict()

    @app.post("/api/quark/tv/login/start")
    async def start_quark_tv_login():
        state.quark_tv_login = {}
        cfg = getattr(state.config, "webdav", None)
        try:
            tv = QuarkTV(device_id=str(getattr(cfg, "tv_device_id", "") or ""))
            # ① device_id 固定化：一进入扫码流程就生成并落盘，登录成功/失败都复用同一个设备 ID，
            # 避免每次重试生成新随机 ID 继续消耗夸克TV 设备名额。
            tv._ensure_device()
            if cfg is not None and tv.device_id and tv.device_id != str(getattr(cfg, "tv_device_id", "") or ""):
                cfg.tv_device_id = tv.device_id
                state.save_config()
            qr_data, query_token = await asyncio.to_thread(tv.get_login_code)
        except Exception as exc:
            raise HTTPException(400, f"获取夸克TV二维码失败：{exc}") from exc
        state.quark_tv_login = {
            "query_token": query_token, "device_id": tv.device_id,
            "refresh_token": tv.refresh_token, "access_token": tv.access_token,
            "created_at": time.time(),
        }
        return {"ok": True, "qr_png": qr_data, "qr_mime": "image/jpeg", "query_token": query_token}

    @app.get("/api/quark/tv/login/status")
    async def get_quark_tv_login_status():
        login = state.quark_tv_login
        if not login:
            return {"ok": False, "status": "idle"}
        if time.time() - float(login.get("created_at", 0)) > 180:
            state.quark_tv_login = {}
            return {"ok": False, "status": "expired"}
        tv = QuarkTV(refresh_token=login.get("refresh_token", ""),
                     device_id=login.get("device_id", ""),
                     access_token=login.get("access_token", ""))
        try:
            code = await asyncio.to_thread(tv.get_code, login.get("query_token", ""))
        except Exception as exc:
            msg, low = str(exc), str(exc).lower()
            if "过期" in msg or "expire" in low or "失效" in msg:
                state.quark_tv_login = {}
                return {"ok": False, "status": "expired", "message": msg}
            if "取消" in msg or "cancel" in low:
                state.quark_tv_login = {}
                return {"ok": False, "status": "canceled", "message": msg}
            return {"ok": True, "status": "waiting", "message": msg}
        try:
            refresh, _access = await asyncio.to_thread(tv.exchange, code)
        except Exception as exc:
            state.quark_tv_login = {}
            return {"ok": False, "status": "error", "message": str(exc)}
        cfg = getattr(state.config, "webdav", None)
        if cfg is not None:
            cfg.tv_refresh_token, cfg.tv_device_id = refresh, tv.device_id
            state.save_config()
        try:
            webdav_service.clear_tv_state()
        except Exception:
            pass
        state.quark_tv_login = {}
        return {"ok": True, "status": "confirmed"}

    # 开机自启：配置里 enabled 为真时尝试拉起（端口占用等失败静默跳过）
    _wd_cfg = getattr(state.config, "webdav", None)
    if _wd_cfg is not None and _wd_cfg.enabled:
        try:
            webdav_service.start(int(_wd_cfg.port or 5246), str(_wd_cfg.host or ""))
        except Exception:
            pass

    return app


def _proxy_url(url: str) -> str:
    if not url:
        return ""
    return f"/api/poster?url={quote(url, safe='')}"


__all__ = ["create_app", "_reset_login_failures"]
"""FastAPI application exposing CloudSaver-Bot management over a single page."""

from __future__ import annotations

import asyncio
import base64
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
from pydantic import BaseModel

from csw.commands.search import search_items
from csw.config import AppConfig, LlmConfig, SearchConfig, WatchItem
from csw.im import Account, AccountStore, ImService, qr_png_bytes
from csw.im.ilink import ILinkError
from csw.web.auth import AuthError, AuthStore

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
SEARCH_SOURCE_OPTIONS = ("pansou",)
PENDING_TTL = 600
BIND_TTL = 300


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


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


class RegisterPayload(BaseModel):
    username: str
    password: str
    invite_code: str = ""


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
    pansou_base_url: str = ""
    pansou_timeout: int = 20
    pansou_refresh: bool = False
    quark_cookie: str = ""
    cloudsaver_enabled: bool = False
    cloudsaver_base_url: str = ""
    cloudsaver_username: str = ""
    cloudsaver_password: str = ""

class SavePayload(BaseModel):
    keyword: str
    index: int


class PathPayload(BaseModel):
    path: str


class TargetPayload(BaseModel):
    path: str
    target: str


class RenamePayload(BaseModel):
    path: str
    new_name: str


class VerifyCodePayload(BaseModel):
    code: str


class UnbindPayload(BaseModel):
    bot_id: str = ""
    all: bool = False


def _normalize_base_url(url: str) -> str:
    u = url.strip().rstrip("/")
    if not u:
        return ""
    if re.search(r"/v\d+$", u):
        return u
    return u + "/v1"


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

    def search_settings_dict() -> dict:
        cfg = state.config
        cookie = cfg.search.quark_cookie
        return {
            "sources": [s for s in cfg.search.sources if s in SEARCH_SOURCE_OPTIONS],
            "available_sources": list(SEARCH_SOURCE_OPTIONS),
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
            or path == "/api/auth/register"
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

    @app.post("/api/auth/register")
    async def auth_register(payload: RegisterPayload):
        # 邀请码 = 服务端 WEB_TOKEN；未配置 token 时不开放注册
        if not token:
            raise ApiError("服务端未开启用户注册", status=403)
        if not secrets.compare_digest(payload.invite_code.strip(), token):
            raise ApiError("邀请码不正确", status=403)
        try:
            sid = auth.register(payload.username, payload.password)
        except AuthError as exc:
            raise ApiError(exc.message, status=exc.status)
        return session_response(
            {"ok": True, "username": payload.username.strip()}, sid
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
        return {"name": "CloudSaver-Bot Web UI", "version": 1}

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
                if source not in available:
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

        quark_cookie = payload.quark_cookie.strip() or old_search.quark_cookie
        state.config.search = SearchConfig(
            sources=sources,
            pansou_base_url=pansou_base_url,
            pansou_timeout=pansou_timeout,
            pansou_refresh=pansou_refresh,
            quark_cookie=quark_cookie,
            reply_style=old_search.reply_style,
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
            qr_url = f"https://su.quark.cn/4_eMHBJ?token={token}"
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
        if time.time() - float(login.get("created_at", 0)) > 300:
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
            if data.get("status") != 2000000:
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
    async def bind_start():
        if state.bind.get("status") in ("starting", "waiting", "need_verifycode"):
            raise ApiError("已有绑定任务进行中", status=409)
        state.bind = {
            "status": "starting", "bot_id": "", "qrcode_url": "", "qr_png": "",
            "error": "", "task": None, "future": None,
        }
        state.bind["future"] = asyncio.get_running_loop().create_future()
        state.bind["task"] = asyncio.create_task(run_bind())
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
            if config.save.engine != "quark":
                raise ApiError("当前保存引擎不是 quark，网页转存暂不可用")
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
        state.prune_pending()
        path = state.active_mods()["norm_path"](payload.path)
        if not state.allowed(path):
            raise ApiError("路径不在白名单内，允许的根目录：" + "、".join(state.roots()), status=403)
        if path in [state.active_mods()["norm_path"](root) for root in state.roots()]:
            raise ApiError("不允许删除白名单根目录本身")
        try:
            item = await state.stat(path)
        except Exception as exc:
            raise ApiError(f"找不到路径：{exc}") from exc
        origin = _origin(request)
        state.pending[origin] = {
            "fids": [item.fid], "paths": [item.path or path], "names": [item.name],
            "created": time.time(),
        }
        return {
            "ok": True, "pending": True,
            "message": f"待确认删除：{item.path or path}（10 分钟内有效，文件将进入回收站）",
            "item": {"name": item.name, "path": item.path or path},
        }

    @app.post("/api/drive/delete/confirm")
    async def drive_delete_confirm(request: Request):
        state.prune_pending()
        origin = _origin(request)
        pending = state.pending.pop(origin, None)
        if pending is None:
            raise ApiError("没有待确认的删除操作")
        drive = await state.drive()
        try:
            await asyncio.to_thread(drive.delete_sync, pending["fids"])
        except Exception as exc:
            raise ApiError(f"删除失败：{exc}") from exc
        return {"ok": True, "message": f"已删除：{'、'.join(pending['names'])}（已进回收站）"}

    @app.post("/api/drive/delete/cancel")
    async def drive_delete_cancel(request: Request):
        state.pending.pop(_origin(request), None)
        return {"ok": True, "message": "已取消删除操作"}

    @app.post("/api/drive/share")
    async def drive_share(payload: PathPayload):
        path = state.active_mods()["norm_path"](payload.path)
        if not state.allowed(path):
            raise ApiError("路径不在白名单内", status=403)
        try:
            item = await state.stat(path)
            drive = await state.drive()
            result = await asyncio.to_thread(drive.share, [item.fid], item.name or "分享")
            return {
                "ok": True, "share_url": result.url, "passcode": result.passcode,
            }
        except Exception as exc:
            raise ApiError(f"分享失败：{exc}") from exc

    @app.post("/api/drive/move")
    async def drive_move(payload: TargetPayload):
        path = state.active_mods()["norm_path"](payload.path)
        target = state.active_mods()["norm_path"](payload.target)
        if not state.allowed(path) or not state.allowed(target):
            raise ApiError("路径或目标不在白名单内", status=403)
        try:
            item = await state.stat(path)
            drive = await state.drive()
            target_fid = await asyncio.to_thread(drive.resolve_path, target)
            await asyncio.to_thread(drive.move, [item.fid], target_fid)
            return {"ok": True, "message": f"已移动：{item.name} → {target}"}
        except Exception as exc:
            raise ApiError(f"移动失败：{exc}") from exc

    @app.post("/api/drive/rename")
    async def drive_rename(payload: RenamePayload):
        path = state.active_mods()["norm_path"](payload.path)
        if not state.allowed(path):
            raise ApiError("路径不在白名单内", status=403)
        if not payload.new_name.strip() or "/" in payload.new_name:
            raise ApiError("新名称无效")
        try:
            item = await state.stat(path)
            drive = await state.drive()
            await asyncio.to_thread(drive.rename, item.fid, payload.new_name.strip())
            return {"ok": True, "message": f"已重命名：{item.name} → {payload.new_name.strip()}"}
        except Exception as exc:
            raise ApiError(f"重命名失败：{exc}") from exc

    @app.get("/api/poster")
    async def poster(url: str):
        if not url.startswith(("http://", "https://")):
            raise ApiError("无效海报地址")
        import requests
        try:
            response = await asyncio.to_thread(
                requests.get, url, headers={"Referer": "https://movie.douban.com/"}, timeout=15,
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

    return app


def _proxy_url(url: str) -> str:
    if not url:
        return ""
    return f"/api/poster?url={quote(url, safe='')}"


__all__ = ["create_app", "_reset_login_failures"]
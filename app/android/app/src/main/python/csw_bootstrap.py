"""CloudSaver mobile runtime bootstrap.

Runs the REAL CloudSaver FastAPI backend inside the Android app process via
Chaquopy. Java/Kotlin calls start(host, port, files_dir, token) / stop() / status().
"""
from __future__ import annotations

import os
import sys
import threading

_state = {"server": None, "thread": None, "status": "stopped", "error": ""}


def _patch_pydantic_v1() -> None:
    """Backend uses pydantic v2's model_dump(); we ship pydantic v1 (pure Python,
    Android-compatible). Add the v2 alias so unchanged backend code works."""
    try:
        from pydantic import BaseModel
        if not hasattr(BaseModel, "model_dump"):
            BaseModel.model_dump = BaseModel.dict
    except Exception:
        pass


def probe() -> str:
    return "ok|" + sys.version.replace("\n", " ")


def _build_app(files_dir: str, token: str, force_webdav: bool = False):
    _patch_pydantic_v1()

    from pathlib import Path

    from csw.config import AppConfig
    from csw.im import AccountStore
    from csw.web.app import create_app
    from serve import build_runtime

    base = Path(files_dir)
    data_dir = base / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    config_path = base / "config.json"
    config = AppConfig.load(str(config_path))
    # Force all persistent paths into the app-private writable directory.
    config.watch.state_file = str(data_dir / "state.json")
    config.im.accounts_file = str(data_dir / "im_accounts.json")

    store = AccountStore(str(data_dir / "im_accounts.json"))
    runtime = build_runtime(config, store)
    auth_path = str(data_dir / "web_auth.json")
    # 开机自启路径：内存里强制打开 WebDAV，让 create_app 末尾自动拉起 5246。
    # 不落盘，不改用户手动设置的 webdav.enabled 偏好。
    if force_webdav:
        config.webdav.enabled = True
    return create_app(runtime, token or "", auth_path)


def start(host: str = "0.0.0.0", port: int = 8790, files_dir: str = "", token: str = "", force_webdav: bool = False) -> str:
    global _state
    if _state["server"] is not None:
        return "already-running"
    try:
        import uvicorn

        host = host or "0.0.0.0"
        port = int(port)
        app = _build_app(files_dir, token, force_webdav)
        config = uvicorn.Config(
            app,
            host=host,
            port=port,
            log_level="info",
            lifespan="off",
            access_log=False,
        )
        server = uvicorn.Server(config)
        # Android has no POSIX signal handlers.
        server.install_signal_handlers = lambda: None
        t = threading.Thread(target=server.run, name="csw-server", daemon=True)
        _state.update(server=server, thread=t, status="running", error="")
        t.start()
        return "started|%s:%s" % (host, port)
    except Exception as exc:
        import traceback
        detail = "%s: %s" % (type(exc).__name__, exc)
        _state.update(status="error", error=detail)
        try:
            sys.stderr.write(traceback.format_exc())
        except Exception:
            pass
        return "error|" + detail


def stop() -> str:
    global _state
    server = _state["server"]
    if server is None:
        return "already-stopped"
    server.should_exit = True
    t = _state["thread"]
    if t is not None:
        t.join(timeout=5)
    _state.update(server=None, thread=None, status="stopped", error="")
    return "stopped"


def status() -> str:
    return _state["status"] + "|" + _state["error"]

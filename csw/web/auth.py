"""Local account and session storage for the CloudSaver-Bot web console."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any


SESSION_TTL = 7 * 24 * 60 * 60
PBKDF2_ITERATIONS = 200_000


class AuthError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def _empty_data() -> dict[str, Any]:
    return {"version": 1, "users": [], "sessions": []}


def _is_hex(value: str, length: int) -> bool:
    if len(value) != length:
        return False
    try:
        bytes.fromhex(value)
    except (TypeError, ValueError):
        return False
    return True


class AuthStore:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.RLock()

    def load(self) -> dict[str, Any]:
        with self._lock:
            try:
                with self.path.open("r", encoding="utf-8") as handle:
                    data = json.load(handle)
            except (OSError, ValueError, TypeError):
                return _empty_data()

            if not isinstance(data, dict) or data.get("version") != 1:
                return _empty_data()
            users = data.get("users")
            sessions = data.get("sessions")
            if not isinstance(users, list) or not isinstance(sessions, list):
                return _empty_data()
            if not all(
                isinstance(user, dict)
                and isinstance(user.get("username"), str)
                and isinstance(user.get("salt"), str)
                and _is_hex(user["salt"], 32)
                and isinstance(user.get("password_hash"), str)
                and _is_hex(user["password_hash"], 64)
                for user in users
            ):
                return _empty_data()
            if not all(
                isinstance(session, dict)
                and isinstance(session.get("sid"), str)
                and isinstance(session.get("username"), str)
                and isinstance(session.get("last_seen"), (int, float))
                for session in sessions
            ):
                return _empty_data()
            return data

    def _write(self, data: dict[str, Any]) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(
                f".{self.path.name}.{secrets.token_hex(8)}.tmp"
            )
            try:
                with tmp.open("w", encoding="utf-8", newline="\n") as handle:
                    json.dump(data, handle, ensure_ascii=False, indent=2)
                    handle.write("\n")
                os.chmod(tmp, 0o600)
                os.replace(tmp, self.path)
            finally:
                try:
                    if tmp.exists():
                        tmp.unlink()
                except OSError:
                    pass

    @staticmethod
    def _validate_username(username: str) -> str:
        value = str(username or "").strip()
        if not value:
            raise AuthError("用户名不能为空")
        if len(value) > 32:
            raise AuthError("用户名不能超过 32 个字符")
        return value

    @staticmethod
    def _validate_password(password: str) -> str:
        if not isinstance(password, str) or len(password) < 6:
            raise AuthError("密码至少需要 6 位")
        return password

    @staticmethod
    def _password_hash(password: str, salt: bytes) -> str:
        return hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
        ).hex()

    def initialized(self) -> bool:
        return bool(self.load().get("users"))

    def setup(self, username: str, password: str) -> str:
        with self._lock:
            data = self.load()
            if data["users"]:
                raise AuthError("系统已初始化")
            username = self._validate_username(username)
            password = self._validate_password(password)
            salt = secrets.token_bytes(16)
            data["users"].append({
                "username": username,
                "salt": salt.hex(),
                "password_hash": self._password_hash(password, salt),
            })
            sid = secrets.token_hex(32)
            data["sessions"].append({
                "sid": sid,
                "username": username,
                "last_seen": time.time(),
            })
            self._write(data)
            return sid

    def reset(self, old_password: str, username: str, password: str) -> str:
        """重置管理员账号：校验当前密码后清空所有账号与会话并重建。"""
        old_password = old_password if isinstance(old_password, str) else ""
        username = self._validate_username(username)
        password = self._validate_password(password)
        with self._lock:
            data = self.load()
            users = data.get("users") or []
            if not users:
                raise AuthError("系统尚未初始化", 404)
            # 校验当前密码：对任一现有账号匹配即通过
            ok = False
            for user in users:
                try:
                    salt = bytes.fromhex(user["salt"])
                    candidate = self._password_hash(old_password, salt)
                    if secrets.compare_digest(candidate, user["password_hash"]):
                        ok = True
                        break
                except (ValueError, KeyError):
                    continue
            if not ok:
                raise AuthError("当前密码错误", 401)
            # 重置：清空全部账号与会话（旧会话全部失效）
            data["users"] = []
            data["sessions"] = []
            salt = secrets.token_bytes(16)
            data["users"].append({
                "username": username,
                "salt": salt.hex(),
                "password_hash": self._password_hash(password, salt),
            })
            sid = secrets.token_hex(32)
            data["sessions"].append({
                "sid": sid,
                "username": username,
                "last_seen": time.time(),
            })
            self._write(data)
            return sid

    def verify(self, username: str, password: str) -> bool:
        """只校验账号密码，不建会话、不写文件（供 WebDAV Basic Auth 使用）。"""
        username = str(username or "").strip()
        password = password if isinstance(password, str) else ""
        with self._lock:
            data = self.load()
            now = time.time()
            user = next((u for u in data["users"] if u["username"] == username), None)
            # 会话派生凭据：密码可用当前有效 session 的 sid（绑定登录态，退出即失效）
            if password and any(
                s.get("sid") == password and s.get("username") == username
                and now - float(s.get("last_seen", 0)) <= SESSION_TTL
                for s in data.get("sessions", [])
            ):
                return True
            if user is None:
                return False
            try:
                salt = bytes.fromhex(user["salt"])
                return bool(secrets.compare_digest(
                    self._password_hash(password, salt), user["password_hash"]))
            except (ValueError, KeyError):
                return False

    def login(self, username: str, password: str) -> str:
        username = str(username or "").strip()
        password = password if isinstance(password, str) else ""
        with self._lock:
            data = self.load()
            user = next(
                (item for item in data["users"] if item["username"] == username),
                None,
            )
            if user is None:
                raise AuthError("用户名或密码错误", 401)
            salt = bytes.fromhex(user["salt"])
            candidate = self._password_hash(password, salt)
            if not secrets.compare_digest(candidate, user["password_hash"]):
                raise AuthError("用户名或密码错误", 401)

            now = time.time()
            data["sessions"] = [
                session for session in data["sessions"]
                if now - session["last_seen"] <= SESSION_TTL
            ]
            sid = secrets.token_hex(32)
            data["sessions"].append({
                "sid": sid,
                "username": user["username"],
                "last_seen": now,
            })
            self._write(data)
            return sid

    def logout(self, sid: str) -> None:
        if not sid:
            return
        with self._lock:
            data = self.load()
            before = len(data["sessions"])
            data["sessions"] = [
                session for session in data["sessions"] if session["sid"] != sid
            ]
            if len(data["sessions"]) != before:
                self._write(data)

    def user_of(self, sid: str) -> str:
        if not sid:
            return ""
        with self._lock:
            data = self.load()
            now = time.time()
            active = [
                session for session in data["sessions"]
                if now - session["last_seen"] <= SESSION_TTL
            ]
            changed = len(active) != len(data["sessions"])
            if changed:
                data["sessions"] = active
            for session in active:
                if session["sid"] == sid:
                    session["last_seen"] = now
                    self._write(data)
                    return session["username"]
            if changed:
                self._write(data)
            return ""

    def change_password(
        self, username: str, old: str, new: str, keep_sid: str
    ) -> None:
        username = str(username or "").strip()
        old = old if isinstance(old, str) else ""
        with self._lock:
            data = self.load()
            user = next(
                (item for item in data["users"] if item["username"] == username),
                None,
            )
            if user is None:
                raise AuthError("用户不存在")
            salt = bytes.fromhex(user["salt"])
            candidate = self._password_hash(old, salt)
            if not secrets.compare_digest(candidate, user["password_hash"]):
                raise AuthError("旧密码错误")
            self._validate_password(new)

            new_salt = secrets.token_bytes(16)
            user["salt"] = new_salt.hex()
            user["password_hash"] = self._password_hash(new, new_salt)
            data["sessions"] = [
                session for session in data["sessions"]
                if session["username"] != username or session["sid"] == keep_sid
            ]
            self._write(data)


__all__ = ["AuthError", "AuthStore", "SESSION_TTL"]

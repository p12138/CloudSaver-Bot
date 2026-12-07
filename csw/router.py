"""Framework independent message routing and per-user transient state."""

from __future__ import annotations

import re
import time
from collections.abc import MutableMapping
from dataclasses import dataclass, field
from typing import Any, Callable

PENDING_TTL = 1800
PENDING_TOMBSTONE_TTL = 1800


@dataclass
class Part:
    kind: str
    payload: Any


@dataclass
class Reply:
    parts: list[Part] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    @classmethod
    def text(cls, text: str) -> "Reply":
        return cls([Part("text", text)])

    def texts(self) -> list[str]:
        return [part.payload for part in self.parts if part.kind == "text"]


@dataclass
class Context:
    user_id: str
    channel: str
    origin: str = ""
    raw: Any = None


@dataclass(frozen=True)
class Matcher:
    kind: str
    value: str


def cmd(name: str) -> Matcher:
    return Matcher("cmd", name)


def regex(pattern: str) -> Matcher:
    return Matcher("regex", pattern)


class _StateView(MutableMapping):
    """Legacy user-id keyed view used by the unmigrated numeric save handler."""

    def __init__(self, router: "Router", key: str):
        self.router, self.key = router, key

    def __getitem__(self, user_id):
        state = self.router._states.get(user_id)
        if state is None or self.key not in state:
            raise KeyError(user_id)
        return state[self.key]

    def __setitem__(self, user_id, value):
        self.router._states.setdefault(str(user_id), {})[self.key] = value

    def __delitem__(self, user_id):
        state = self.router._states.get(user_id)
        if state is None or self.key not in state:
            raise KeyError(user_id)
        del state[self.key]

    def __iter__(self):
        return (user_id for user_id, state in self.router._states.items() if self.key in state)

    def __len__(self):
        return sum(self.key in state for state in self.router._states.values())

    def get(self, user_id, default=None):
        state = self.router._states.get(user_id)
        return state.get(self.key, default) if state else default

    def pop(self, user_id, default=None):
        state = self.router._states.get(user_id)
        if state is None:
            return default
        return state.pop(self.key, default)


class Router:
    def __init__(self, mods: dict, config_provider: Callable[[], Any]) -> None:
        self.mods = mods
        self.config_provider = config_provider
        self._handlers: list[tuple[str, Matcher, Callable]] = []
        self._states: dict[str, dict] = {}
        self._pending_view = _StateView(self, "pending")
        self._dirs_view = _StateView(self, "dirs")

    def register(self, name: str, matcher, handler) -> None:
        self._handlers.append((name, matcher, handler))

    def state(self, ctx: Context) -> dict:
        return self._states.setdefault(str(ctx.user_id), {})

    def reset(self, ctx: Context) -> None:
        self._states.pop(str(ctx.user_id), None)

    def mark_pending_expired(self, user_id: str) -> None:
        state = self._states.setdefault(str(user_id), {})
        state.pop("pending", None)
        state["pending_expired_at"] = time.time()

    def clear_pending_expiration(self, user_id: str) -> None:
        state = self._states.get(str(user_id))
        if state is not None:
            state.pop("pending_expired_at", None)
            if not state:
                self._states.pop(str(user_id), None)

    def pending_recently_expired(self, user_id: str, now: float | None = None) -> bool:
        state = self._states.get(str(user_id), {})
        expired_at = state.get("pending_expired_at")
        return expired_at is not None and (time.time() if now is None else now) - expired_at <= PENDING_TOMBSTONE_TTL

    def prune(self, now: float) -> None:
        for user_id, state in list(self._states.items()):
            pending = state.get("pending")
            if pending and now - pending.get("created", now) > PENDING_TTL:
                state.pop("pending", None)
                state["pending_expired_at"] = now
            expired_at = state.get("pending_expired_at")
            if expired_at is not None and now - expired_at > PENDING_TOMBSTONE_TTL:
                state.pop("pending_expired_at", None)
            pending_delete = state.get("pending_delete")
            if pending_delete and now - pending_delete.get("created", now) > 300:
                state.pop("pending_delete", None)
            dirs = state.get("dirs")
            if dirs and now - dirs.get("at", now) > 300:
                state.pop("dirs", None)
            if not state:
                self._states.pop(user_id, None)

    @staticmethod
    def _match(matcher: Matcher, text: str):
        if matcher.kind == "regex":
            return re.match(matcher.value, text)
        # AstrBot may remove the slash before invoking a command handler; accept both forms here.
        value = text[1:] if text.startswith("/") else text
        if value == matcher.value:
            return re.match(r"^", value)
        if value.startswith(matcher.value + " "):
            return re.match(r"^(.+)$", value[len(matcher.value) + 1:])
        return None

    async def handle(self, text: str, ctx: Context) -> Reply | None:
        self.prune(time.time())
        value = (text or "").strip()
        for _name, matcher, handler in self._handlers:
            match = self._match(matcher, value)
            if match is not None:
                reply = await handler(value, match, ctx, self)
                if reply is not None:
                    return reply
        return None

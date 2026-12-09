"""OpenAI-compatible LLM client, session memory, and tool-call loop."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

try:
    import httpx
except ImportError:
    httpx = None

logger = logging.getLogger(__name__)

SESSION_TTL = 600
_HISTORY_TURNS = 10
_TOOL_RESULT_LIMIT = 1200


def _accepts_origin(handler: Callable) -> bool:
    """handler 是否能接收 origin 形参（显式声明或 **kwargs 兜底）。"""
    try:
        parameters = inspect.signature(handler).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        param.kind == inspect.Parameter.VAR_KEYWORD or param.name == "origin"
        for param in parameters
    )

SYSTEM_PROMPT = """你是 CloudSaver-Bot 的夸克网盘管家。
用户用中文随意聊天，你用简洁中文回复，忠实转述工具结果，不要编造结果里没有的信息。
你可以使用 13 个工具：
- search_resource / save_resource：搜索资源、按结果序号转存；
- list_drive / share_file：浏览网盘、分享文件；
- list_watch / add_watch / remove_watch / run_follow：查看、添加、移除追更，立即执行一轮追更；
- move_file / copy_file / rename_file：在允许目录内移动、复制、重命名；
- request_delete：只发起删除确认，不直接删除；
- scan_junk：只读扫描垃圾文件，不删除。
追更、移动、复制、重命名可以直接执行；执行前参数不全时先问清楚。
删除单个文件只能调用 request_delete 发起二次确认，你没有真正执行删除的工具；调用后必须明确提醒用户回复「确认删除」执行或「取消删除」放弃。
scan_junk 只读，绝不能把它当成删除工具；批量清理要让用户说「清理网盘垃圾」走命令链路，扫描完成后由用户回复「确认清理」执行。
重要：所有浏览、分享、移动、复制、重命名、删除、扫描都只允许在用户网盘允许的根目录内；工具返回白名单提示时，不要越界重试。
删除和分享只针对用户自己网盘里的文件。用户说的片名（如「删某某」）不是网盘路径，
绝不能把搜索结果里的分享链接或序号当 path 传给删除工具；先用 list_drive 浏览网盘，找到文件的准确路径，
或请用户给出准确路径后再发起删除。用户回复的搜索结果序号只适用于 save_resource 转存，不适用于删除。
origin 由服务端注入，不能伪造；不要向用户索取或传递 origin。
不确定用户想做什么、缺少必要参数或工具返回失败时，先问清楚，不要猜。"""


class LLMError(RuntimeError):
    pass


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., str]


@dataclass
class ToolResponse:
    content: str
    pending_delete: dict | None = None

    @property
    def summary(self) -> str:
        return self.content[:200]

@dataclass
class ChatSession:
    messages: list[dict[str, Any]] = field(default_factory=list)
    updated: float = field(default_factory=time.time)


class ChatSessionStore:
    """按 origin 保存最近 10 轮对话，进程内有效，10 分钟未活动即过期。"""

    def __init__(self, ttl: float = SESSION_TTL, history_turns: int = _HISTORY_TURNS) -> None:
        self.ttl = float(ttl)
        self.history_turns = int(history_turns)
        self.sessions: dict[str, ChatSession] = {}

    def history(self, origin: str, now: float | None = None) -> list[dict[str, Any]]:
        self.prune(now)
        session = self.sessions.get(origin)
        return [dict(message) for message in session.messages] if session else []

    def record(self, origin: str, messages: list[dict[str, Any]], now: float | None = None) -> None:
        stamp = time.time() if now is None else now
        session = self.sessions.get(origin)
        if session is None or stamp - session.updated > self.ttl:
            session = ChatSession(updated=stamp)
            self.sessions[origin] = session
        for message in messages:
            compact = dict(message)
            content = compact.get("content")
            if isinstance(content, str) and len(content) > _TOOL_RESULT_LIMIT:
                compact["content"] = content[:_TOOL_RESULT_LIMIT] + "…（已截断）"
            session.messages.append(compact)
        limit = max(1, self.history_turns) * 2
        pairs: list[list[dict[str, Any]]] = []
        for message in session.messages:
            if not pairs or message.get("role") == "user":
                pairs.append([message])
            else:
                pairs[-1].append(message)
        pairs = pairs[-max(1, self.history_turns):]
        session.messages = [message for pair in pairs for message in pair]
        if len(session.messages) > limit:
            session.messages = session.messages[-limit:]
        session.updated = stamp

    def clear(self, origin: str) -> None:
        self.sessions.pop(origin, None)

    def prune(self, now: float | None = None) -> None:
        stamp = time.time() if now is None else now
        for origin, session in list(self.sessions.items()):
            if stamp - session.updated > self.ttl:
                self.sessions.pop(origin, None)


class LLMClient:
    def __init__(self, config, client_factory=None, sessions: ChatSessionStore | None = None) -> None:
        llm = getattr(config, "llm", None)
        self.base_url = str(getattr(llm, "base_url", "") or "").strip().rstrip("/")
        if self.base_url and not self.base_url.endswith("/v1"):
            self.base_url += "/v1"
        self.api_key = str(getattr(llm, "api_key", "") or "").strip()
        self.model = str(getattr(llm, "model", "") or "").strip()
        self.max_tool_rounds = max(1, int(getattr(llm, "max_tool_rounds", 4) or 4))
        self.client_factory = client_factory
        self.sessions = sessions or ChatSessionStore()
        self.tools: dict[str, ToolSpec] = {}
        self.system_prompt = SYSTEM_PROMPT

    @property
    def configured(self) -> bool:
        return bool(getattr(self, "_enabled", True) and self.base_url and self.api_key and self.model)

    def register_tool(self, name: str, description: str, parameters: dict[str, Any], handler: Callable[..., str]) -> None:
        self.tools[name] = ToolSpec(name, description, parameters, handler)

    def _client(self):
        if self.client_factory is not None:
            return self.client_factory()
        if httpx is None:
            raise LLMError("缺少 httpx 依赖，无法调用 LLM")
        return httpx.Client(timeout=60.0)

    def _request(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        client = self._client()
        try:
            response = client.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "messages": messages,
                    "tools": [
                        {
                            "type": "function",
                            "function": {
                                "name": tool.name,
                                "description": tool.description,
                                "parameters": tool.parameters,
                            },
                        }
                        for tool in self.tools.values()
                    ],
                },
            )
            payload = response.json()
        finally:
            close = getattr(client, "close", None)
            if close is not None:
                close()
        if response.status_code >= 400:
            detail = payload.get("error") if isinstance(payload, dict) else payload
            raise LLMError(f"大模型请求失败（HTTP {response.status_code}）：{str(detail)[:160]}")
        if not isinstance(payload, dict):
            raise LLMError("大模型返回了无效响应")
        choices = payload.get("choices") or []
        if not choices:
            raise LLMError("大模型没有返回任何候选结果")
        return choices[0].get("message") or {}

    def _run_tool(self, call: dict[str, Any], origin: str = "") -> tuple[dict[str, Any], ToolResponse | None]:
        name = str((call.get("function") or {}).get("name") or "")
        raw_args = (call.get("function") or {}).get("arguments") or "{}"
        try:
            arguments = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
        except (TypeError, ValueError):
            arguments = {}
        if not isinstance(arguments, dict):
            arguments = {}
        tool = self.tools.get(name)
        if tool is None:
            result = ToolResponse(f"未知工具：{name}")
        else:
            try:
                # origin 只信任服务端会话上下文：剥掉模型自己填的，再强制注入真实值，
                # 防止模型伪造 origin 把删除确认写到别人名下。
                arguments.pop("origin", None)
                if origin and _accepts_origin(tool.handler):
                    arguments["origin"] = origin
                output = tool.handler(**arguments)
                # 工具 handler 可能是 async（serve.py 注册的都是 async）；
                # reply 跑在 to_thread 或同步单测里，此线程没有运行中的 loop，
                # 用 asyncio.run 真正执行，而不是把 coroutine 当字符串返回。
                if inspect.isawaitable(output):
                    output = asyncio.run(output)
                if isinstance(output, ToolResponse):
                    result = output
                else:
                    result = ToolResponse(str(output))
            except Exception as exc:
                logger.warning("LLM 工具 %s 执行失败：%s", name, exc)
                result = ToolResponse(f"工具 {name} 执行失败：{exc}")
        message: dict[str, Any] = {
            "role": "tool",
            "tool_call_id": call.get("id") or name,
            "content": result.content,
        }
        return message, result.pending_delete

    def reply(self, text: str, origin: str = "") -> str:
        if not self.configured:
            raise LLMError("LLM 未配置")
        messages: list[dict[str, Any]] = [{"role": "system", "content": self.system_prompt}]
        if origin:
            messages.extend(self.sessions.history(origin))
        messages.append({"role": "user", "content": text})

        accumulated = ""
        exhausted = False
        turn_messages: list[dict[str, Any]] = []
        for _round in range(self.max_tool_rounds):
            message = self._request(messages)
            turn_messages.append(message)
            content = message.get("content")
            if content:
                accumulated = str(content)
            calls = message.get("tool_calls") or []
            if not calls:
                break
            messages.append(message)
            for call in calls:
                tool_message, _pending = self._run_tool(call, origin)
                messages.append(tool_message)
                turn_messages.append(tool_message)
        else:
            exhausted = True
            logger.warning("LLM 工具调用达到上限 %d 轮，返回已有文本", self.max_tool_rounds)

        if origin:
            self.sessions.record(origin, turn_messages)
        return accumulated


def create_llm_client(config) -> LLMClient | None:
    """从配置创建客户端；未启用或字段不全时返回 None。"""
    llm = getattr(config, "llm", None)
    if llm is None or not getattr(llm, "enabled", False):
        return None
    if not (getattr(llm, "base_url", "") and getattr(llm, "api_key", "") and getattr(llm, "model", "")):
        return None
    return LLMClient(config)
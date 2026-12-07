"""quark-auto-save 客户端。

所有接口都支持 `?token=` 鉴权（实测通过），不需要 WebUI session。

已验证的接口行为：
- POST /api/add_task  -> 必填 taskname / shareurl / savepath，其余字段自动补默认
- GET  /data          -> 返回全量配置（含夸克 cookie，敏感，不要打日志）
- POST /update        -> 整体写回配置，可用来删任务
- GET  /task_suggestions?q= -> 搜索，返回 [{shareurl, taskname, content, datetime, channel, source}]
- POST /run_script_now -> 立即触发一次任务执行
"""

from __future__ import annotations

import logging
import time
from typing import Any

import requests

from .models import ResourceItem
from .utils import extract_uid

logger = logging.getLogger(__name__)


class QasError(RuntimeError):
    """qas 接口返回业务错误时抛出。"""


class QasClient:
    def __init__(self, base_url: str, token: str, timeout: int = 30) -> None:
        if not base_url:
            raise ValueError("qas base_url 未配置")
        if not token:
            raise ValueError("qas token 未配置")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.session = requests.Session()

    # ---------- 内部 ----------

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base_url}{path}"
        params = kwargs.pop("params", {}) or {}
        params["token"] = self.token
        try:
            resp = self.session.request(
                method, url, params=params, timeout=self.timeout, **kwargs
            )
        except requests.RequestException as exc:
            raise QasError(f"请求 {path} 失败: {exc}") from exc
        if resp.status_code >= 500:
            raise QasError(f"qas 服务异常 {resp.status_code}: {resp.text[:200]}")
        try:
            return resp.json()
        except ValueError as exc:
            raise QasError(f"qas 返回非 JSON（{resp.status_code}）: {resp.text[:200]}") from exc

    # ---------- 搜索 ----------

    def suggestions(self, keyword: str) -> list[ResourceItem]:
        """搜索可建任务的候选资源。"""
        payload = self._request("GET", "/task_suggestions", params={"q": keyword})
        if not payload.get("success"):
            raise QasError(f"搜索失败: {payload.get('message') or payload}")

        items: list[ResourceItem] = []
        for raw in payload.get("data") or []:
            url = (raw.get("shareurl") or "").strip()
            if not url:
                continue
            items.append(
                ResourceItem(
                    uid=extract_uid(url),
                    url=url,
                    title=(raw.get("taskname") or "").strip(),
                    source=(raw.get("source") or "").strip(),
                    channel=(raw.get("channel") or "").strip(),
                    published=(raw.get("datetime") or "").strip(),
                    extra={"content": raw.get("content") or ""},
                )
            )
        return items

    # ---------- 建任务 ----------

    def add_task(
        self,
        taskname: str,
        shareurl: str,
        savepath: str,
        enddate: str | None = None,
    ) -> dict:
        """建一条追更任务。

        只传三个必填字段最安全：qas 会自动补 addition 默认值，
        其余字段（pattern/replace/runweek 等）缺失时执行侧全部走 .get() 默认分支。
        特别注意不要传 runweek=None，那会让 `1 in None` 抛 TypeError。
        """
        body: dict[str, Any] = {
            "taskname": taskname,
            "shareurl": shareurl,
            "savepath": savepath,
        }
        if enddate:
            body["enddate"] = enddate

        payload = self._request("POST", "/api/add_task", json=body)
        if not payload.get("success"):
            raise QasError(
                f"建任务失败({payload.get('code')}): {payload.get('message')}"
            )
        return payload

    # ---------- 配置读写 ----------

    def get_config(self) -> dict:
        """读取全量配置。返回值含夸克 cookie，调用方不要直接打印。"""
        payload = self._request("GET", "/data")
        if not payload.get("success"):
            raise QasError(f"读取配置失败: {payload.get('message') or payload}")
        return payload.get("data") or {}

    def list_tasks(self) -> list[dict]:
        """只取任务列表，不含敏感字段。"""
        config = self.get_config()
        return config.get("tasklist") or []

    def quark_cookie(self) -> str:
        """取夸克 cookie，用于只读探测分享体积。

        /data 里有账号凭证，这里只在内存缓存 10 分钟，绝不写日志或落盘。
        """
        now = time.time()
        cached = getattr(self, "_cookie_cache", None)
        if cached and now - cached[0] < 600:
            return cached[1]
        config = self.get_config()
        cookie = config.get("cookie") or ""
        if isinstance(cookie, list):
            cookie = "; ".join(str(item) for item in cookie)
        cookie = str(cookie).strip()
        self._cookie_cache = (now, cookie)
        return cookie

    def delete_task(self, taskname: str) -> bool:
        """按任务名删除。qas 没有专用删除接口，用整体写回 tasklist 实现。"""
        config = self.get_config()
        tasks = config.get("tasklist") or []
        kept = [t for t in tasks if (t.get("taskname") or "") != taskname]
        if len(kept) == len(tasks):
            return False
        payload = self._request("POST", "/update", json={"tasklist": kept})
        if not payload.get("success"):
            raise QasError(f"删除任务失败: {payload.get('message') or payload}")
        return True

    # ---------- 触发执行 ----------

    def run_now(self) -> dict:
        """立即触发一次任务执行，不必等 cron。

        请求体必须是 JSON（即使是空对象），否则 Flask 可能返回 415。
        qas 新版使用 SSE 流式响应，必须读完整个流，否则会中断子进程执行。
        """
        path = "/run_script_now"
        try:
            resp = self.session.request(
                "POST",
                f"{self.base_url}{path}",
                params={"token": self.token},
                json={},
                stream=True,
                timeout=(30, 300),
            )
        except requests.RequestException as exc:
            raise QasError(f"请求 {path} 失败: {exc}") from exc

        tail = b""
        try:
            if resp.status_code >= 400:
                body = resp.text
                raise QasError(f"qas 服务异常 {resp.status_code}: {body[:200]}")

            try:
                for chunk in resp.iter_content(chunk_size=1024):
                    if chunk:
                        if isinstance(chunk, str):
                            chunk = chunk.encode("utf-8")
                        tail = (tail + chunk)[-4096:]
            except Exception:
                # 由末尾标志判定流是否完整，并统一报告异常结束。
                pass

            body = tail.decode("utf-8", errors="replace")
            if "[DONE]" in body:
                return {"success": True}
            if "未登录" in body:
                raise QasError("qas 未登录或 token 失效")
            raise QasError("触发执行流异常结束，未收到 [DONE]")
        finally:
            close = getattr(resp, "close", None)
            if close:
                close()

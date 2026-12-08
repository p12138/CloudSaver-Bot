"""探测夸克分享链接：真实体积、文件数、视频集数，以及链接是否已失效。

qas 的搜索只返回标题和链接，没有体积；标题里偶尔写着的「107 GB」并不可靠。
这里用 qas 自己的夸克 cookie 调分享页接口，读到的才是真实文件列表。
只做只读查询，不会创建任务或转存。
"""

from __future__ import annotations

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import requests

logger = logging.getLogger(__name__)

_TOKEN_URL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
_DETAIL_URL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://pan.quark.cn/",
    "Accept": "application/json, text/plain, */*",
}

# 接口返回这些字眼说明链接已经不能转存了
_DEAD_HINTS = ("不存在", "失效", "封禁", "取消", "违规", "审核", "删除")

_VIDEO_EXT = (".mkv", ".mp4", ".ts", ".avi", ".rmvb", ".mov", ".flv", ".wmv", ".m2ts")

_PWD_RE = re.compile(r"pan\.quark\.cn/s/([A-Za-z0-9]+)")
_PASSCODE_RE = re.compile(r"[?&]pwd=([A-Za-z0-9]{4})")


@dataclass
class ShareInfo:
    """一条分享链接的探测结果。alive 为 None 表示没探出来（网络/接口异常）。"""

    size: int = 0
    files: int = 0
    videos: int = 0
    alive: bool | None = None
    note: str = ""
    truncated: bool = False
    names: list[str] | None = None

    def hint_text(self) -> str:
        """把文件名拼起来，用来看画质、集数——比标题靠谱。"""
        return " ".join(self.names or [])


def extract_pwd_id(url: str) -> str:
    match = _PWD_RE.search(url or "")
    return match.group(1) if match else ""


class QuarkShareProbe:
    """用夸克 cookie 只读探测分享内容。"""

    def __init__(self, cookie: str, timeout: int = 12) -> None:
        self.cookie = (cookie or "").strip()
        self.timeout = timeout
        self.headers = dict(_HEADERS)
        if self.cookie:
            self.headers["Cookie"] = self.cookie

    # ---------- 单链接 ----------

    def probe(self, url: str) -> ShareInfo:
        pwd_id = extract_pwd_id(url)
        if not pwd_id:
            return ShareInfo(alive=None, note="不是夸克分享链接")
        deadline = time.monotonic() + self.timeout
        try:
            token = self._share_token(pwd_id, url, deadline)
        except requests.RequestException as exc:
            logger.info("夸克分享 token 查询失败：%s", type(exc).__name__)
            return ShareInfo(alive=None, note="接口超时")
        if token.get("alive") is False:
            return ShareInfo(alive=False, note=token.get("note", ""))
        stoken = token.get("stoken")
        if not stoken:
            return ShareInfo(alive=None, note=token.get("note", "取不到 stoken"))
        try:
            return self._walk(pwd_id, stoken, deadline)
        except requests.RequestException as exc:
            logger.info("夸克分享列表查询失败：%s", type(exc).__name__)
            return ShareInfo(alive=None, note="接口超时")
        except Exception as exc:
            logger.info("夸克分享探测异常：%s", type(exc).__name__)
            return ShareInfo(alive=None, note="探测异常")

    def probe_many(self, urls: list[str], workers: int = 6) -> list[ShareInfo]:
        if not urls:
            return []
        if not self.cookie:
            return [ShareInfo(alive=None, note="未取到夸克 cookie") for _ in urls]
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(urls)))) as pool:
            return list(pool.map(self.probe, urls))

    # ---------- 内部 ----------

    def _share_token(self, pwd_id: str, url: str, deadline: float | None = None) -> dict:
        passcode = _PASSCODE_RE.search(url or "")
        try:
            resp = requests.post(
                _TOKEN_URL,
                params={"pr": "ucpro", "fr": "pc"},
                json={"pwd_id": pwd_id, "passcode": passcode.group(1) if passcode else ""},
                headers=self.headers,
                timeout=self._remaining_timeout(deadline),
            )
            payload = resp.json()
        except ValueError:
            return {"alive": None, "note": "接口返回非 JSON"}
        if payload.get("code") == 0:
            data = payload.get("data") or {}
            return {"stoken": data.get("stoken")}
        message = str(payload.get("message") or "")
        if any(hint in message for hint in _DEAD_HINTS):
            return {"alive": False, "note": message[:24]}
        return {"alive": None, "note": message[:24] or f"code {payload.get('code')}"}

    def _walk(self, pwd_id: str, stoken: str, deadline: float | None = None) -> ShareInfo:
        info = ShareInfo(alive=True, names=[])
        budget = 6  # 一条链接最多发几次列表请求，防止季包把接口打爆
        queue: list[tuple[str, int]] = [("0", 0)]
        seen = 0
        while queue and budget > 0:
            if deadline is not None and time.monotonic() >= deadline:
                info.alive = None
                info.note = "探测超时"
                break
            fid, depth = queue.pop(0)
            budget -= 1
            listing = self._list_dir(pwd_id, stoken, fid, deadline)
            files = listing.get("list") or []
            for entry in files:
                if entry.get("dir"):
                    if depth < 2 and seen < 400:
                        queue.append((str(entry.get("fid")), depth + 1))
                    continue
                seen += 1
                info.files += 1
                info.size += int(entry.get("size") or 0)
                name = str(entry.get("file_name") or "")
                if name.lower().endswith(_VIDEO_EXT):
                    info.videos += 1
                    if len(info.names) < 5:
                        info.names.append(name)
            total = int((listing.get("metadata") or {}).get("_total") or 0)
            if len(files) < total:
                info.truncated = True
        if info.alive is True and info.files == 0 and not info.truncated:
            # 链接还能打开，但里面什么都没有：分享方清空了，转存不了
            info.alive = False
            info.note = "分享里没有文件"
        return info

    def _list_dir(self, pwd_id: str, stoken: str, fid: str, deadline: float | None = None) -> dict:
        params = {
            "pr": "ucpro",
            "fr": "pc",
            "pwd_id": pwd_id,
            "stoken": stoken,
            "pdir_fid": fid,
            "force": "0",
            "_page": "1",
            "_size": "100",
            "_fetch_total": "1",
            "_sort": "file_type:asc,file_name:asc",
        }
        resp = requests.get(_DETAIL_URL, params=params, headers=self.headers, timeout=self._remaining_timeout(deadline))
        payload = resp.json()
        return payload.get("data") or {}

    def _remaining_timeout(self, deadline: float | None) -> float:
        if deadline is None:
            return self.timeout
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise requests.Timeout("单条分享探测超时")
        return min(self.timeout, remaining)

"""Synchronous client for Quark Drive's PC endpoints."""

from __future__ import annotations

import posixpath
import re
import time
from dataclasses import dataclass

import requests

BASE = "https://drive-pc.quark.cn/1/clouddrive"
BASE_PARAMS = {"pr": "ucpro", "fr": "pc"}
# 对齐 OpenList quark_uc：完整 Electron 客户端 UA（裸 quark-cloud-drive 会被 400 拒）
QUARK_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 "
    "Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch"
)
_PAGE_SIZE = 50


def _set_cookie_value(cookie_str: str, name: str, value: str) -> str:
    """更新 cookie 字符串里某个 key（不存在则追加），对齐 OpenList cookie.SetStr。"""
    pat = re.compile(r"(?:^|;\s*)" + re.escape(name) + r"=[^;]*")
    if pat.search(cookie_str):
        return pat.sub(lambda _m: name + "=" + value, cookie_str, count=1)
    return (cookie_str + "; " if cookie_str else "") + name + "=" + value


class DriveError(RuntimeError):
    def __init__(self, message: str, code: int = 0, not_found: bool = False):
        super().__init__(message)
        self.code = code
        self.not_found = not_found


@dataclass(frozen=True)
class DriveItem:
    fid: str
    name: str
    is_dir: bool
    size: int
    path: str = ""


@dataclass(frozen=True)
class ShareResult:
    share_id: str
    url: str
    passcode: str
    title: str


class QuarkDrive:
    def __init__(self, cookie: str, timeout: int = 25):
        self.timeout = timeout
        self.cookie = str(cookie or "")
        self.session = requests.Session()
        self.session.headers.update({
            "Cookie": self.cookie,
            "User-Agent": QUARK_UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://pan.quark.cn/",
            "Content-Type": "application/json",
        })

    def _request(self, method: str, endpoint: str, *, params=None, json=None):
        merged_params = dict(BASE_PARAMS)
        if params:
            merged_params.update(params)
        try:
            response = self.session.request(
                method, f"{BASE}{endpoint}", params=merged_params,
                json=json, timeout=self.timeout,
            )
            # 对齐 OpenList：每次响应后刷新 __puus，夸克风控强依赖动态 cookie
            try:
                _puus = response.cookies.get("__puus")
                if _puus:
                    self.cookie = _set_cookie_value(self.cookie, "__puus", str(_puus))
                    self.session.headers["Cookie"] = self.cookie
            except Exception:
                pass
            try:
                payload = response.json()
            except ValueError:
                raise DriveError(
                    f"夸克网盘返回了非 JSON 响应（HTTP {response.status_code}），登录可能已失效"
                )
            if response.status_code >= 400:
                detail = str(payload.get("message") or "") if isinstance(payload, dict) else ""
                _code = int(payload.get("code") or 0) if isinstance(payload, dict) else 0
                raise DriveError(f"夸克网盘请求失败（HTTP {response.status_code}）：{detail}", code=_code)
            response.raise_for_status()
        except DriveError:
            raise
        except requests.RequestException as exc:
            raise DriveError(f"夸克网盘请求失败：{exc}") from exc
        except TypeError as exc:
            raise DriveError("夸克网盘返回了无效响应") from exc
        code = int(payload.get("code") or 0)
        if code != 0 or payload.get("status") != 200:
            message = str(payload.get("message") or "夸克网盘操作失败")
            raise DriveError(message, code=code)
        return payload.get("data") or {}

    @staticmethod
    def _item(raw: dict) -> DriveItem:
        return DriveItem(
            fid=str(raw.get("fid") or ""),
            name=str(raw.get("file_name") or ""),
            is_dir=int(raw.get("dir") or 0) == 1,
            size=int(raw.get("size") or 0),
        )

    def list_dir(self, pdir_fid: str = "0") -> list[DriveItem]:
        items: list[DriveItem] = []
        page = 1
        while True:
            data = self._request("GET", "/file/sort", params={
                "pdir_fid": str(pdir_fid), "_page": page, "_size": _PAGE_SIZE,
                "_fetch_total": 1, "_sort": "file_type:asc,file_name:asc",
            })
            rows = data.get("list") or []
            items.extend(self._item(row) for row in rows)
            metadata = data.get("metadata") or {}
            total = metadata.get("_total")
            has_more = metadata.get("_has_more")
            if has_more is False:
                break
            if total is not None:
                if page * _PAGE_SIZE >= int(total):
                    break
            elif len(rows) < _PAGE_SIZE:
                break
            if not rows:
                break
            page += 1
        return items

    @staticmethod
    def _parts(path: str) -> list[str]:
        normalized = posixpath.normpath("/" + (path or "").lstrip("/"))
        if normalized == "/":
            return []
        return [part for part in normalized.split("/") if part]

    def resolve_path(self, path: str) -> str:
        parts = self._parts(path)
        fid = "0"
        for part in parts:
            child = next((item for item in self.list_dir(fid) if item.name == part), None)
            if child is None:
                raise DriveError(f"找不到夸克网盘路径：{path}", not_found=True)
            fid = child.fid
            if part != parts[-1] and not child.is_dir:
                raise DriveError(f"路径中间项不是目录：{part}")
        return fid

    def stat(self, path: str) -> DriveItem:
        parts = self._parts(path)
        if not parts:
            return DriveItem(fid="0", name="/", is_dir=True, size=0, path="/")
        parent_fid = self.resolve_path("/" + "/".join(parts[:-1])) if len(parts) > 1 else "0"
        target = next((item for item in self.list_dir(parent_fid) if item.name == parts[-1]), None)
        if target is None:
            raise DriveError(f"找不到夸克网盘路径：{path}")
        return DriveItem(target.fid, target.name, target.is_dir, target.size, "/" + "/".join(parts))

    def get_download_url(self, fid: str) -> str:
        """取文件播放/下载直链（夸克临时 CDN 地址，供 WebDAV 流式回源）。"""
        data = self._request("POST", "/file/download", json={"fids": [str(fid)]})
        rows = data if isinstance(data, list) else (data.get("list") or [])
        if not rows:
            raise DriveError("夸克网盘没有返回下载直链")
        row = rows[0] if isinstance(rows[0], dict) else {}
        url = str(row.get("download_url") or "")
        if not url:
            raise DriveError("夸克网盘返回的下载直链为空")
        return url

    def mkdir(self, pdir_fid: str, name: str) -> str:
        data = self._request("POST", "/file", json={
            "pdir_fid": str(pdir_fid), "file_name": name,
            "dir_path": "", "dir_init_lock": False,
        })
        fid = data.get("fid")
        if not fid:
            raise DriveError("创建目录成功，但响应中缺少 fid")
        return str(fid)

    def rename(self, fid: str, name: str) -> None:
        self._request("POST", "/file/rename", json={"fid": str(fid), "file_name": name})

    def move(self, fids: list[str], to_pdir_fid: str) -> str:
        return self._transfer("/file/move", 1, fids, to_pdir_fid)

    def copy(self, fids: list[str], to_pdir_fid: str) -> str:
        return self._transfer("/file/copy", 2, fids, to_pdir_fid)

    def delete(self, fids: list[str]) -> str:
        if not fids:
            raise DriveError("没有要删除的文件")
        data = self._request("POST", "/file/delete", json={
            "action_type": 1,
            "filelist": [str(fid) for fid in fids],
            "exclude_fids": [],
        })
        task_id = data.get("task_id")
        if not task_id:
            raise DriveError("删除已提交，但响应中缺少 task_id")
        return str(task_id)

    def delete_sync(self, fids: list[str], timeout: float = 30.0) -> None:
        task_id = self.delete(fids)
        if not self.wait_task(task_id, timeout):
            raise DriveError(f"删除任务超时，task_id={task_id}")

    def share(self, fids: list[str], title: str, expired_type: int = 1, passcode: str = "") -> ShareResult:
        if not fids:
            raise DriveError("没有要分享的文件")
        data = self._request("POST", "/share", json={
            "fid_list": [str(fid) for fid in fids],
            "title": title,
            "url_type": 1,
            "expired_type": expired_type,
            "passcode": passcode,
        })
        task_id = data.get("task_id")
        if not task_id:
            raise DriveError("分享已提交，但响应中缺少 task_id")
        task_data: dict = {}
        if not self.wait_task(task_id, 30, data_holder=task_data):
            raise DriveError(f"分享任务超时，task_id={task_id}")
        share_id = task_data.get("share_id")
        if not share_id:
            raise DriveError("分享任务已完成，但响应中缺少 share_id")
        detail = self._request("GET", "/share/mypage/detail", params={"share_id": str(share_id)})
        rows = detail.get("list") or []
        if not rows:
            raise DriveError("找不到刚创建的分享，分享可能还在审核")
        row = rows[0]
        if int(row.get("status") or 0) != 1:
            raise DriveError("分享状态异常，分享可能还在审核，请稍后重试")
        share_url = row.get("share_url")
        if not share_url:
            raise DriveError("分享已创建，但响应中缺少 share_url")
        return ShareResult(
            share_id=str(share_id),
            url=str(share_url),
            passcode=str(row.get("passcode") or ""),
            title=str(row.get("title") or title),
        )

    def _transfer(self, endpoint: str, action_type: int, fids: list[str], to_pdir_fid: str) -> str:
        # current_dir_fid must not be sent: Quark rejects it together with filelist.
        data = self._request("POST", endpoint, json={
            "action_type": action_type,
            "filelist": [str(fid) for fid in fids],
            "to_pdir_fid": str(to_pdir_fid),
            "exclude_fids": [],
        })
        task_id = data.get("task_id")
        if not task_id:
            raise DriveError("操作已提交，但响应中缺少 task_id")
        return str(task_id)

    def wait_task(self, task_id: str, timeout: float = 120.0, data_holder: dict | None = None) -> bool:
        deadline = time.monotonic() + timeout
        if data_holder is not None:
            data_holder.clear()
        while True:
            data = self._request("GET", "/task", params={"task_id": str(task_id), "retry_index": 0})
            if data_holder is not None:
                data_holder.clear()
                data_holder.update(data)
            status = int(data.get("status") or 0)
            if status == 2:
                return True
            if status in (3, 4, -1):
                raise DriveError(str(data.get("message") or f"夸克任务失败，状态 {status}"))
            if time.monotonic() >= deadline:
                return False
            time.sleep(min(1.0, max(0.0, deadline - time.monotonic())))

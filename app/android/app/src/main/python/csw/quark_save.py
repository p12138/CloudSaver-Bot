"""直连夸克转存分享链接，不再依赖 qas 的定时脚本。

一次 save() 的完整链路：
  解析分享 -> 拿 stoken -> 确保本地父目录存在 -> 建/复用同名任务目录
  -> 首次全量 或 已有目录做增量对比 -> 分批提交 /share/sharepage/save
  -> 等 task 完成 -> 回读文件清单

只做转存，不做搜索、不做定时；调用方负责线程（本模块是纯同步实现）。
"""

from __future__ import annotations

import logging
import posixpath
import time
from dataclasses import dataclass, field

import requests

from csw import quark_share
from csw.quark_drive import BASE, BASE_PARAMS, DriveError, QuarkDrive

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Referer": "https://pan.quark.cn/",
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
}

# 一条分享最多发多少次目录请求，防止包季几百集把接口打爆
_DETAIL_BUDGET = 40
# 单个分享目录最多翻几页（每页 100 条）
_MAX_PAGES = 3
# 回读文件清单最多递归几层
_MAX_LIST_DEPTH = 6


class SaveError(RuntimeError):
    """转存失败；消息可以直接回给用户看。"""


@dataclass
class SaveResult:
    folder: str = ""
    files: list[str] = field(default_factory=list)
    added: int = 0
    skipped: int = 0
    pending: int = 0
    task_ids: list[str] = field(default_factory=list)

    def summary(self) -> str:
        parts: list[str] = []
        if self.added:
            parts.append(f"新增 {self.added} 个文件")
        if self.skipped:
            parts.append(f"跳过已存在的 {self.skipped} 个")
        if self.pending:
            parts.append(f"{self.pending} 项还在夸克那边转存")
        if not parts:
            parts.append("没有需要转存的新内容")
        return f"目录 {self.folder}：{'，'.join(parts)}"


class QuarkSaver:
    def __init__(self, cookie: str, timeout: int = 25) -> None:
        self.cookie = (cookie or "").strip()
        self.timeout = timeout
        self.drive = QuarkDrive(self.cookie, timeout=timeout)
        self.probe = quark_share.QuarkShareProbe(self.cookie, timeout=min(timeout, 15))
        self.session = requests.Session()
        self.session.headers.update(_HEADERS)
        if self.cookie:
            self.session.headers["Cookie"] = self.cookie
        self._detail_budget = _DETAIL_BUDGET

    # ---------- 对外 ----------

    def save(self, url: str, parent_path: str, folder_name: str,
             max_wait: float = 90.0, batch_size: int = 50, max_depth: int = 3) -> SaveResult:
        if not self.cookie:
            raise SaveError("转存失败：没有夸克 cookie")
        url = (url or "").strip()
        pwd_id = quark_share.extract_pwd_id(url)
        if not pwd_id:
            raise SaveError("转存失败：不是夸克分享链接")
        folder_name = (folder_name or "").strip().strip("/") or pwd_id
        parent_path = self._norm(parent_path or "/")

        stoken = self._stoken(pwd_id, url)
        parent_fid = self._ensure_dir(parent_path)
        to_fid, first_time = self._ensure_target(parent_fid, folder_name)
        folder_path = posixpath.join(parent_path, folder_name) if parent_path != "/" else f"/{folder_name}"

        before = set() if first_time else self._collect_files(to_fid)
        self._detail_budget = _DETAIL_BUDGET
        pending: list[tuple[str, str]] = []
        skipped = 0
        if first_time:
            entries = self._list_share(pwd_id, stoken, "0")
            if not entries:
                # 分享方清空了内容，但 token 还能拿到；别在网盘里留一个空目录
                self._delete(to_fid)
                raise SaveError("转存失败：分享里没有可转存的内容，链接可能已被清空")
            for entry in entries:
                fid = str(entry.get("fid") or "")
                if fid:
                    pending.append((fid, str(entry.get("share_fid_token") or "")))
        else:
            skipped = self._diff(pwd_id, stoken, "0", to_fid, 0, max_depth, pending)

        result = SaveResult(folder=folder_path, skipped=skipped)
        if pending:
            result.task_ids, result.pending = self._submit_all(
                pwd_id, stoken, to_fid, pending, max_wait=max_wait, batch_size=batch_size
            )
        after = self._collect_files(to_fid)
        result.files = sorted(after)
        result.added = len(after - before) if not first_time else len(after)
        if result.pending:
            # 超时的那批可能已经落地一部分，把差集算进 added，不重复计 pending
            result.added = max(result.added, 0)
        return result

    # ---------- 分享侧 ----------

    def _stoken(self, pwd_id: str, url: str) -> str:
        try:
            token = self.probe._share_token(pwd_id, url)
        except requests.RequestException as exc:
            raise SaveError(f"转存失败：解析分享超时（{type(exc).__name__}）") from exc
        if token.get("alive") is False:
            raise SaveError(f"转存失败：{token.get('note') or '分享链接已失效'}")
        stoken = token.get("stoken")
        if not stoken:
            raise SaveError(f"转存失败：{token.get('note') or '取不到分享凭证'}")
        return str(stoken)

    def _list_share(self, pwd_id: str, stoken: str, pdir_fid: str) -> list[dict]:
        entries: list[dict] = []
        for page in range(1, _MAX_PAGES + 1):
            data = self._share_page(pwd_id, stoken, pdir_fid, page)
            rows = data.get("list") or []
            entries.extend(rows)
            total = int((data.get("metadata") or {}).get("_total") or 0)
            if len(rows) < 100 or (total and len(entries) >= total):
                break
        return entries

    def _share_page(self, pwd_id: str, stoken: str, pdir_fid: str, page: int) -> dict:
        if self._detail_budget <= 0:
            logger.info("分享目录请求超出预算，提前收手")
            return {}
        self._detail_budget -= 1
        params = {
            "pr": "ucpro", "fr": "pc",
            "pwd_id": pwd_id, "stoken": stoken, "pdir_fid": str(pdir_fid),
            "force": "0", "_page": str(page), "_size": "100",
            "_fetch_total": "1", "_sort": "file_type:asc,file_name:asc",
        }
        try:
            response = self.session.get(
                f"{BASE}/share/sharepage/detail", params=params, timeout=self.timeout
            )
            payload = response.json()
        except requests.RequestException as exc:
            raise SaveError(f"转存失败：读取分享目录异常（{type(exc).__name__}）") from exc
        except ValueError as exc:
            raise SaveError("转存失败：分享目录返回非 JSON，可能被限流") from exc
        if int(payload.get("code") or 0) != 0:
            message = str(payload.get("message") or "分享目录读取失败")
            raise SaveError(f"转存失败：{message[:40]}")
        return payload.get("data") or {}

    def _diff(self, pwd_id: str, stoken: str, share_fid: str, local_fid: str,
              depth: int, max_depth: int, pending: list[tuple[str, str]]) -> int:
        """返回「已存在、被跳过」的条目数；缺失的追加到 pending。"""
        share_entries = self._list_share(pwd_id, stoken, share_fid)
        if not share_entries:
            return 0
        try:
            local = {item.name: item for item in self.drive.list_dir(local_fid)}
        except DriveError as exc:
            raise SaveError(f"转存失败：读取网盘目录异常（{exc}）") from exc
        skipped = 0
        for entry in share_entries:
            name = str(entry.get("file_name") or "")
            fid = str(entry.get("fid") or "")
            if not name or not fid:
                continue
            hit = local.get(name)
            if int(entry.get("dir") or 0) == 1:
                if hit is not None and hit.is_dir and depth < max_depth:
                    skipped += self._diff(pwd_id, stoken, fid, hit.fid, depth + 1, max_depth, pending)
                elif hit is not None and hit.is_dir:
                    skipped += 1  # 到达递归上限，同名目录整棵跳过
                else:
                    pending.append((fid, str(entry.get("share_fid_token") or "")))
            else:
                if hit is not None and not hit.is_dir:
                    skipped += 1
                else:
                    pending.append((fid, str(entry.get("share_fid_token") or "")))
        return skipped

    # ---------- 提交与等待 ----------

    def _submit_all(self, pwd_id: str, stoken: str, to_fid: str,
                    pending: list[tuple[str, str]], *, max_wait: float,
                    batch_size: int) -> tuple[list[str], int]:
        batch_size = max(1, min(int(batch_size or 50), 100))
        deadline = time.monotonic() + max(10.0, float(max_wait or 90))
        task_ids: list[str] = []
        unfinished = 0
        for start in range(0, len(pending), batch_size):
            batch = pending[start:start + batch_size]
            task_id = self._submit(pwd_id, stoken, to_fid, batch)
            task_ids.append(task_id)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                unfinished += len(batch)
                continue
            try:
                done = self.drive.wait_task(task_id, timeout=remaining)
            except DriveError as exc:
                raise SaveError(f"转存失败：{exc}") from exc
            if not done:
                unfinished += len(batch)
        return task_ids, unfinished

    def _submit(self, pwd_id: str, stoken: str, to_fid: str,
                batch: list[tuple[str, str]]) -> str:
        body = {
            "fid_list": [fid for fid, _ in batch],
            "fid_token_list": [token for _, token in batch],
            "to_pdir_fid": str(to_fid),
            "pwd_id": pwd_id,
            "stoken": stoken,
            "scene": "link",
            "pdir_fid": "0",
        }
        try:
            response = self.session.post(
                f"{BASE}/share/sharepage/save", params=dict(BASE_PARAMS), json=body,
                timeout=self.timeout,
            )
            payload = response.json()
        except requests.RequestException as exc:
            raise SaveError(f"转存失败：提交转存请求异常（{type(exc).__name__}）") from exc
        except ValueError as exc:
            raise SaveError("转存失败：转存接口返回非 JSON") from exc
        if int(payload.get("code") or 0) != 0:
            message = str(payload.get("message") or "夸克拒绝转存")
            raise SaveError(f"转存失败：{message[:40]}")
        task_id = (payload.get("data") or {}).get("task_id")
        if not task_id:
            raise SaveError("转存失败：响应中缺少 task_id")
        return str(task_id)

    # ---------- 本地目录 ----------

    @staticmethod
    def _norm(path: str) -> str:
        cleaned = posixpath.normpath("/" + (path or "").lstrip("/"))
        return "/" if cleaned == "." else cleaned

    def _ensure_dir(self, path: str) -> str:
        try:
            return self.drive.resolve_path(path)
        except DriveError:
            pass
        fid = "0"
        for part in [p for p in path.split("/") if p]:
            try:
                child = next((item for item in self.drive.list_dir(fid) if item.name == part), None)
            except DriveError as exc:
                raise SaveError(f"转存失败：读取网盘目录异常（{exc}）") from exc
            if child is None:
                try:
                    fid = self.drive.mkdir(fid, part)
                except DriveError as exc:
                    raise SaveError(f"转存失败：创建目录 {part} 失败（{exc}）") from exc
            elif child.is_dir:
                fid = child.fid
            else:
                raise SaveError(f"转存失败：{part} 是文件，不能当作目录")
        return fid

    def _delete(self, fid: str) -> None:
        """删掉刚建的空目录；失败只记日志，不要盖住真正的错误。"""
        try:
            self.drive._request("POST", "/file/delete",
                                json={"action_type": 2, "filelist": [str(fid)], "exclude_fids": []})
        except DriveError as exc:
            logger.info("清理空目录失败：%s", exc)

    def _ensure_target(self, parent_fid: str, folder_name: str) -> tuple[str, bool]:
        try:
            hit = next((item for item in self.drive.list_dir(parent_fid) if item.name == folder_name), None)
        except DriveError as exc:
            raise SaveError(f"转存失败：读取网盘目录异常（{exc}）") from exc
        if hit is None:
            try:
                return self.drive.mkdir(parent_fid, folder_name), True
            except DriveError as exc:
                raise SaveError(f"转存失败：创建任务目录失败（{exc}）") from exc
        if not hit.is_dir:
            raise SaveError(f"转存失败：{folder_name} 已存在且是文件，先改名再保存")
        return hit.fid, False

    def _collect_files(self, fid: str, prefix: str = "", depth: int = 0) -> set[str]:
        if depth > _MAX_LIST_DEPTH:
            return set()
        try:
            items = self.drive.list_dir(fid)
        except DriveError as exc:
            logger.info("回读目录失败：%s", exc)
            return set()
        files: set[str] = set()
        for item in items:
            rel = f"{prefix}/{item.name}" if prefix else item.name
            if item.is_dir:
                files |= self._collect_files(item.fid, rel, depth + 1)
            else:
                files.add(rel)
        return files

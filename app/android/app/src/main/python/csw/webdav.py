"""轻量 WebDAV 服务：把夸克网盘映射为 WebDAV，供网易爆米花等播放器挂载。

设计要点：
- 只实现播放器需要的最小方法集：OPTIONS / PROPFIND / GET / HEAD。
- 账号密码复用 CloudSaver 登录态（Basic Auth -> AuthStore.verify），不单独存。
- host/端口由使用方配置，不硬编码任何地址；先局域网，架构预留公网 HTTPS。
- 视频流由本进程带 Cookie/UA/Referer 回源夸克直链，并透传 Range。
"""
from __future__ import annotations

import base64
import html
import io
import mimetypes
import posixpath
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlsplit

import requests
from requests.adapters import HTTPAdapter

from csw.quark_drive import DriveError, DriveItem, QuarkDrive
from csw.quark_tv import QuarkTV

DAV_PREFIX = "/dav"


def _is_lan_ip(ip: str) -> bool:
    """过滤链路本地(169.254)、Docker/虚拟网卡网段，只留可用局域网地址。"""
    try:
        import ipaddress
        addr = __import__("ipaddress").ip_address(ip)
        if addr.is_link_local or addr.is_loopback or not getattr(addr, "is_private", False):
            return False
        first, second = int(str(addr).split(".")[0]), int(str(addr).split(".")[1])
        # Docker 常见网桥段：172.16~172.31；Hyper-V 默认 192.168.137
        if first == 172 and 16 <= second <= 31:
            return False
        if first == 192 and second == 137:
            return False
        return True
    except (ValueError, IndexError):
        return False


def detect_hosts() -> list[str]:
    """探测本机局域网 IPv4（可能多个网卡），供前端选择；不硬编码。"""
    found: list[str] = []
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("223.5.5.5", 80))
        candidate = sock.getsockname()[0]
        sock.close()
        if _is_lan_ip(candidate) and candidate not in found:
            found.append(candidate)
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if _is_lan_ip(ip) and ip not in found:
                found.append(ip)
    except OSError:
        pass
    return found or ["127.0.0.1"]


def _strip_prefix(raw_path: str) -> str:
    path = unquote(urlsplit(raw_path).path)
    if path == DAV_PREFIX:
        return "/"
    if path.startswith(DAV_PREFIX + "/"):
        return path[len(DAV_PREFIX):] or "/"
    return path or "/"


def _xesc(text: str) -> str:
    return html.escape(str(text), quote=True)


def _guess_content_type(name: str) -> str:
    # 手机 App 内置 Python 的 mimetypes 缺 .mkv 等视频映射，会返回
    # application/octet-stream，导致分片路径与 CDN 透传路径 Content-Type 不一致。
    # 常见视频格式硬编码兜底，保证播放器按媒体流处理。
    _video_ct = {
        ".mkv": "video/x-matroska",
        ".mp4": "video/mp4",
        ".m4v": "video/mp4",
        ".ts": "video/mp2t",
        ".avi": "video/x-msvideo",
        ".mov": "video/quicktime",
        ".flv": "video/x-flv",
        ".wmv": "video/x-ms-wmv",
    }
    lower = name.lower()
    for ext, ct in _video_ct.items():
        if lower.endswith(ext):
            return ct
    return mimetypes.guess_type(name)[0] or "application/octet-stream"

def _file_disposition(name: str) -> str:
    q = quote(name)
    return 'attachment; filename="%s"; filename*=utf-8\'\'%s' % (q, q)


class _UrlRotator:
    """回源直链轮换器：夸克 CDN 直链需配合取链时刷新的 Cookie（否则 412），失败换新链并重算头。
    可选 cache/ttl/key：跨请求复用「直链+配套 headers」（二者必须一起缓存，分开会 412）。
    """

    def __init__(self, fetch, headers_fn=None, cache=None, ttl=0.0, key="", lock=None):
        self._fetch = fetch
        self._headers_fn = headers_fn
        self._cache = cache
        self._ttl = ttl
        self._key = key
        self._lock = lock or threading.RLock()
        self._value = ""
        self.headers = {}

    def _load(self, force=False) -> str:
        # 命中缓存（非强制）时连 headers 一起取，避免只缓存 URL 导致 Cookie 不匹配 412
        if not force and self._cache is not None and self._key:
            now = time.time()
            hit = self._cache.get(self._key)
            if hit and (now - hit[1]) < self._ttl:
                self._value, self.headers = hit[0]
                return self._value
        self._value = self._fetch()
        if self._headers_fn is not None:
            self.headers = self._headers_fn()
        if self._cache is not None and self._key:
            self._cache[self._key] = ((self._value, self.headers), time.time())
        return self._value

    def get(self) -> str:
        with self._lock:
            if not self._value:
                return self._load()
            return self._value

    def refresh(self, old=None) -> str:
        with self._lock:
            # 别的连接可能已换过新链：优先复用缓存里比 old 更新的那条，避免并发重复取链互踢
            if old and self._cache is not None and self._key:
                hit = self._cache.get(self._key)
                if hit and hit[0][0] and hit[0][0] != old and (time.time() - hit[1]) < max(self._ttl, 1.0):
                    self._value, self.headers = hit[0]
                    return self._value
            if old is None or not self._value or self._value == old:
                # 强制取新链并覆盖缓存，后续请求复用新链
                return self._load(force=True)
            return self._value


class WebDAVService:
    """在独立线程里跑一个 WebDAV HTTP 服务；鉴权复用 AuthStore。"""

    # 缓存 TTL（秒）
    _URL_CACHE_TTL = 300.0          # 下载直链缓存 300 秒（跨 Range 复用；失败自动 refresh 换链兜底）
    _TRANSCODE_CACHE_TTL = 1800.0   # 转码直链缓存 30 分钟
    _TV_CACHE_TTL = 600.0           # 夸克TV 转码流直链缓存 10 分钟
    _TV_FAIL_TTL = 60.0             # 302 失败负缓存 60 秒（上游不可用时不再每条 GET 白等重试）
    _STAT_CACHE_TTL = 1800.0        # 路径 stat 缓存 30 分钟（解析一次后续请求直返）
    _DIR_CACHE_TTL = 60.0           # 目录列表缓存 60 秒（保存/移动后另主动清缓存，避免爆米花刷新不到新片）
    # 服务端流式并发分片（对齐 OpenList native_proxy Downloader）
    _PART_CONCURRENCY = 3           # 小 Range 并发片数（保守防争抢、利起播）
    _LARGE_SPAN_CONCURRENCY = 12    # 大跨度(>=8MB)并发片数：实测 12 路可达 ~3.7MB/s（4K 回源提速）
    _PART_MIN_BYTES = 1024 * 1024   # 小于 1MB 不分片（moov 等小请求）
    _PART_SIZE = 2 * 1024 * 1024    # 单片上限 2MB（小分片让输出更平滑，避免 10MB 分片 5~13s 空洞）
    _FALLBACK_MTIME = 1735689600.0  # 缺失 mtime 时 PROPFIND 的稳定回退时间（2025-01-01Z）
    _PART_RETRIES = 3               # 每片失败重试次数
    _DL_GLOBAL_CONCURRENCY = 16     # 全服务回源总并发上限（实测 16 路 ~3.87MB/s；仍限总量防风暴）
    _DL_POOL_WORKERS = 20           # 共享回源线程池大小（>= 并发上限，避免排队死锁）
    # P2 连续流水线（小块 + 独立 feeder 固定节拍 + 深前瞻窗口，吸收单块长尾抖动）
    _TV_CHUNK_SIZE = 512 * 1024     # 流水线小块 512KB（小块让输出平滑、失败重试代价低）
    _TV_CHUNK_WINDOW = 20           # 前瞻窗口块数（20×512KB=10MB，覆盖 ~2s 长尾抖动）
    _TV_CHUNK_PACE = 0.09           # feeder 发起间隔 90ms（≠块耗时；窗口×pace=1.8s 覆盖长尾）

    def __init__(self, runtime, auth):
        self.runtime = runtime
        self.auth = auth
        self._httpd = None
        self._thread = None
        # 各类 TTL 缓存（直链/转码/stat/目录/fid 前缀）：爆米花每条 Range 连接复用，避免重复打夸克 API
        self._url_cache: dict = {}
        self._transcode_cache: dict = {}
        self._stat_cache: dict = {}
        self._dir_cache: dict = {}
        self._fid_cache: dict = {}
        self._cache_lock = threading.Lock()
        # 全服务回源并发上限 + 共享线程池 + 取链锁（多连接并发时不再 N×3 线程/回源风暴）
        self._dl_sem = threading.BoundedSemaphore(self._DL_GLOBAL_CONCURRENCY)
        self._dl_pool = ThreadPoolExecutor(max_workers=self._DL_POOL_WORKERS,
                                           thread_name_prefix="csw-dl")
        self._url_locks = {}
        self._url_locks_guard = threading.Lock()
        # 回源连接池：分片下载复用 keep-alive，省掉每条分片的 DNS/TCP/TLS 握手
        self._dl_session = requests.Session()
        adapter = HTTPAdapter(pool_connections=24, pool_maxsize=24)
        self._dl_session.mount("https://", adapter)
        self._dl_session.mount("http://", adapter)
        # 复用夸克 drive 单例：冷启动/每次请求不再新建 Session（省 DNS/TCP/TLS 握手）
        self._drive = None
        self._drive_cookie = ""
        # 302 状态：失败负缓存截止时间 + 最近一次失败原因（供本机服务页展示真实原因）
        self._tv_fail_until = 0.0
        self._tv_last_error = ""
        self._tv_last_error_at = 0.0

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @staticmethod
    def detected_hosts() -> list[str]:
        return detect_hosts()

    def _cookie(self) -> str:
        return str(getattr(getattr(self.runtime, "config", None).search, "quark_cookie", "") or "")

    def _make_drive(self) -> QuarkDrive:
        cookie = self._cookie()
        if not cookie:
            raise RuntimeError("还没有配置夸克 Cookie，请先在网盘管理里登录")
        with self._cache_lock:
            if self._drive is None or self._drive_cookie != cookie:
                self._drive = QuarkDrive(cookie)
                self._drive_cookie = cookie
            return self._drive

    def _url_lock(self, key: str):
        """按 key 复用可重入锁：同一 fid 取链全局串行（单飞），避免多连接各自 refresh 互踢旧链。"""
        with self._url_locks_guard:
            lk = self._url_locks.get(key)
            if lk is None:
                lk = threading.RLock()
                self._url_locks[key] = lk
            return lk

    def _part_concurrency(self, span: int) -> int:
        """Range 跨度自适应并发：大文件长播放吃满带宽（PC），小 Range 保守防争抢（手机起播）。"""
        if span >= 8 * 1024 * 1024:
            return self._LARGE_SPAN_CONCURRENCY
        return self._PART_CONCURRENCY

    def _cached(self, cache: dict, key: str, ttl: float, producer):
        """带 TTL 的线程安全缓存：命中直接返回，未命中才调用 producer()；顺带清理过期键。"""
        now = time.time()
        with self._cache_lock:
            hit = cache.get(key)
            if hit and (now - hit[1]) < ttl:
                return hit[0]
            for k, v in list(cache.items()):
                if (now - v[1]) >= ttl:
                    cache.pop(k, None)
        value = producer()
        with self._cache_lock:
            cache[key] = (value, time.time())
        return value

    def _list_dir_cached(self, drive: QuarkDrive, fid: str):
        return self._cached(self._dir_cache, str(fid), self._DIR_CACHE_TTL,
                            lambda: drive.list_dir(fid))

    def invalidate_paths(self, *rels: str) -> None:
        '''保存/移动后清掉受影响的路径缓存，让下一次 PROPFIND 立即看到新文件。

        目录列表按 fid 缓存，无法按路径精确删除；直接清空目录列表缓存（TTL 已缩短）。
        下载直链缓存按 fid 缓存，与目录结构无关，不清。
        '''
        with self._cache_lock:
            for rel in rels:
                norm = "/" + str(rel or "").strip("/")
                parent = posixpath.dirname(norm) or "/"
                for key in (norm, parent):
                    self._stat_cache.pop(key, None)
                    self._fid_cache.pop(key, None)
            self._dir_cache.clear()

    def _stat_cached(self, drive: QuarkDrive, rel: str) -> DriveItem:
        """带缓存的 stat：目录前缀 fid + 目录列表都缓存，避免每条 Range 请求逐级翻页解析路径（1~2s）。"""
        now = time.time()
        with self._cache_lock:
            hit = self._stat_cache.get(rel)
            if hit and (now - hit[1]) < self._STAT_CACHE_TTL:
                return hit[0]
        parts = [p for p in str(rel or "").strip("/").split("/") if p]
        if not parts:
            item = DriveItem(fid="0", name="/", is_dir=True, size=0, path="/")
        else:
            fid = "0"
            for i, part in enumerate(parts[:-1]):
                key = "/" + "/".join(parts[:i + 1])
                cached = self._fid_cache.get(key)
                if cached and (now - cached[1]) < self._STAT_CACHE_TTL:
                    fid = cached[0]
                    continue
                child = next((it for it in self._list_dir_cached(drive, fid) if it.name == part), None)
                if child is None:
                    raise DriveError("找不到夸克网盘路径：%s" % rel)
                if not child.is_dir:
                    raise DriveError("路径中间项不是目录：%s" % part)
                fid = child.fid
                self._fid_cache[key] = (fid, now)
            target = next((it for it in self._list_dir_cached(drive, fid) if it.name == parts[-1]), None)
            if target is None:
                raise DriveError("找不到夸克网盘路径：%s" % rel)
            if target.is_dir:
                self._fid_cache["/" + "/".join(parts)] = (target.fid, now)
            item = DriveItem(target.fid, target.name, target.is_dir, target.size,
                             "/" + "/".join(parts))
        with self._cache_lock:
            self._stat_cache[rel] = (item, time.time())
        return item

    def _tv_streaming_url(self, fid: str) -> str:
        """用夸克TV扫码授权换免 Cookie 转码流直链（302 目标）。"""
        cfg = getattr(getattr(self.runtime, "config", None), "webdav", None)
        refresh = str(getattr(cfg, "tv_refresh_token", "") or "")
        device = str(getattr(cfg, "tv_device_id", "") or "")
        if not refresh:
            raise RuntimeError("还没有授权夸克TV，请先扫码授权")
        tv = QuarkTV(refresh_token=refresh, device_id=device)
        # ① device_id 固定化：空值时立即生成并持久化（无论本次取流成败），
        # 避免失败重试时每次 md5(time.time()) 换新设备 ID 继续占用 TV 设备名额。
        new_device = tv._ensure_device()
        if cfg is not None and new_device and new_device != device:
            try:
                cfg.tv_device_id = new_device
                if hasattr(self.runtime.config, "atomic_save"):
                    self.runtime.config.atomic_save()
            except Exception:
                pass
        try:
            url = tv.get_streaming_url(fid)
        finally:
            # refresh_token / device_id 可能轮换，成功或失败都写回配置
            try:
                changed = False
                if cfg is not None:
                    if tv.refresh_token and tv.refresh_token != refresh:
                        cfg.tv_refresh_token, changed = tv.refresh_token, True
                    if tv.device_id and tv.device_id != device:
                        cfg.tv_device_id, changed = tv.device_id, True
                if changed and hasattr(self.runtime.config, "atomic_save"):
                    self.runtime.config.atomic_save()
            except Exception:
                pass
        return url

    def clear_tv_state(self) -> None:
        """重新扫码授权/重新开启 302 后清空失败状态，让下一次 GET 立即重新尝试 302。"""
        self._tv_fail_until = 0.0
        self._tv_last_error = ""
        self._tv_last_error_at = 0.0

    def tv_status_dict(self) -> dict:
        """302 状态摘要（供 /api/webdav/status 展示真实失败原因与负缓存剩余秒数）。"""
        now = time.time()
        return {
            "tv_last_error": str(self._tv_last_error or ""),
            "tv_last_error_at": int(self._tv_last_error_at or 0),
            "tv_retry_after": max(0, int(self._tv_fail_until - now)),
        }

    # 方案 B：服务端流式并发分片（动态分片 clamp [1MB,10MB]，内存恒为 并发数×10MB）
    @staticmethod
    def _parse_range(value: str, total: int):
        """解析 bytes=start-end / bytes=start- / bytes=-suffix，返回 (start,end) 或 None。"""
        if not value:
            return None
        m = re.match(r"bytes\s*=\s*(\d*)\s*-\s*(\d*)", value.strip(), re.I)
        if not m:
            return None
        s, e = m.group(1), m.group(2)
        try:
            if not s and not e:
                return None
            if not s:
                n = int(e)
                if n <= 0 or total <= 0:
                    return None
                return (max(0, total - n), total - 1)
            start = int(s)
            end = int(e) if e else (total - 1 if total > 0 else start + WebDAVService._PART_SIZE - 1)
            if start < 0 or end < start:
                return None
            if total > 0:
                end = min(end, total - 1)
            return (start, end)
        except ValueError:
            return None

    def _fetch_one_part(self, rotator, start, end, sink=None):
        """拉取单个分片 [start,end]，失败重试 N 次；sink 存在时下载完成后写 socket（首片 ≤1MB 缓冲），
        否则返回 bytes。直链失效自动换新链。信号量只包回源下载段、不包写客户端 socket：
        慢客户端/不读数据的探测连接不会占着并发额度饿死正在播放的连接。"""
        expect = end - start + 1
        last_exc = None
        for attempt in range(self._PART_RETRIES):
            url = ""
            written = 0
            buf = io.BytesIO()
            retry_refresh = False
            try:
                url = rotator.get()
                h = dict(rotator.headers)
                h["Range"] = "bytes=%d-%d" % (start, end)
                with self._dl_sem:
                    r = self._dl_session.get(url, headers=h, stream=True, timeout=(10, 60))
                    try:
                        status = r.status_code
                        if status not in (200, 206):
                            last_exc = RuntimeError("part status=%s" % status)
                            retry_refresh = True
                        else:
                            try:
                                clen = int(r.headers.get("Content-Length", "0"))
                            except (TypeError, ValueError):
                                clen = 0
                            if clen and clen != expect:
                                last_exc = RuntimeError("part Content-Length=%d != expect %d" % (clen, expect))
                                retry_refresh = True
                            else:
                                for chunk in r.iter_content(chunk_size=512 * 1024):
                                    if not chunk:
                                        continue
                                    buf.write(chunk)
                                    written += len(chunk)
                    finally:
                        r.close()
                if retry_refresh:
                    rotator.refresh(url)
                    continue
                if written == expect:
                    if sink is not None:
                        try:
                            sink.write(buf.getvalue())
                        except (BrokenPipeError, ConnectionResetError):
                            pass
                        return True
                    return buf.getvalue()
                last_exc = RuntimeError("part length=%d != expect %d" % (written, expect))
                rotator.refresh(url)
            except (BrokenPipeError, ConnectionResetError):
                return True if sink is not None else None
            except Exception as exc:
                last_exc = exc
                if url:
                    try:
                        rotator.refresh(url)
                    except Exception:
                        pass
            if attempt + 1 < self._PART_RETRIES:
                time.sleep(0.2 * (attempt + 1))
        try:
            print("[CSW-WebDAV] part %d-%d failed after %d retries: %s" % (
                start, end, self._PART_RETRIES, last_exc), flush=True)
        except Exception:
            pass
        return False if sink is not None else None

    def _stream_parts_ranges(self, wfile, rotator, start, end):
        """P2 连续流水线分片：512KB 小块 + 独立 feeder 固定 90ms 节拍 + 20 块窗口 + 按序即写。

        旧实现 12×2MB 波次导致 2~3s 零输出；自适应错峰按均值 EMA 仍被单块长尾拖出空洞。
        新实现独立 feeder 线程按固定 pace 发起块（不占共享线程池），窗口 20 块=10MB 前瞻
        吸收长尾；writer 按序写出并在写完后唤醒 feeder 补位。返回 True 正常/客户端断开，False 某块失败。"""
        span = end - start + 1
        if span <= 0:
            return True
        chunk = int(self._TV_CHUNK_SIZE)
        total = (span + chunk - 1) // chunk
        window = max(1, min(int(self._TV_CHUNK_WINDOW), total))
        pace = float(self._TV_CHUNK_PACE)
        ex = self._dl_pool
        cancel = threading.Event()
        cond = threading.Condition(threading.Lock())
        state = {"next": 0, "written": 0, "stopped": False}
        pending = {}          # idx -> future（尚未被 writer 取走的块）

        def feeder():
            while True:
                with cond:
                    while True:
                        if state["stopped"] or state["next"] >= total:
                            return
                        if state["next"] - state["written"] < window:
                            i = state["next"]
                            state["next"] = i + 1
                            break
                        cond.wait(0.05)
                bs = start + i * chunk
                be = min(bs + chunk - 1, end)
                try:
                    fut = ex.submit(self._fetch_one_part, rotator, bs, be)
                except Exception:
                    with cond:
                        state["stopped"] = True
                        cond.notify_all()
                    return
                with cond:
                    pending[i] = fut
                    cond.notify_all()
                    if state["stopped"]:
                        try:
                            fut.cancel()
                        except Exception:
                            pass
                        return
                if cancel.wait(pace):
                    return

        def drop():
            cancel.set()
            with cond:
                state["stopped"] = True
                futures = list(pending.values())
                pending.clear()
                cond.notify_all()
            for f in futures:
                try:
                    f.cancel()
                except Exception:
                    pass

        th = threading.Thread(target=feeder, name="csw-feeder", daemon=True)
        th.start()
        try:
            for idx in range(total):
                missing = False
                with cond:
                    while idx not in pending and not state["stopped"]:
                        cond.wait(0.05)
                    fut = pending.pop(idx, None)
                    if fut is None:
                        missing = True
                if missing:
                    drop()
                    return False
                try:
                    data = fut.result()
                except Exception:
                    data = None
                if data is None:
                    drop()
                    return False
                try:
                    wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    drop()
                    return True
                with cond:
                    state["written"] = idx + 1
                    cond.notify_all()
        except (BrokenPipeError, ConnectionResetError):
            drop()
            return True
        except Exception:
            drop()
            return False
        return True

    def start(self, port: int = 5246, host: str = "") -> None:
        if self.running:
            return
        service = self
        bind = (host or "").strip() or "0.0.0.0"

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "CloudSaver-WebDAV/1.0"

            def log_message(self, fmt, *args):
                pass

            def send_response(self, code, message=None):
                t0 = getattr(self, "_t0", None)
                if t0 is not None:
                    try:
                        print("[CSW-WebDAV] %s %s -> %s %.0fms" % (
                            self.command, unquote(self.path)[:160], code,
                            (time.time() - t0) * 1000), flush=True)
                    except Exception:
                        pass
                super().send_response(code, message)
                # 与 OpenList(Go) 对齐：客户端请求 Connection: close 时必须在响应里回
                # Connection: close；否则 PC 爆米花 WebDAV 取流会退化成整文件顺序下载、不起播。
                conn_tokens = [part.strip().lower() for part in (self.headers.get("Connection") or "").split(",")]
                if "close" in conn_tokens or self.request_version == "HTTP/1.0":
                    self.close_connection = True
                    self.send_header("Connection", "close")

            def _authorized(self) -> bool:
                header = self.headers.get("Authorization", "")
                if not header.lower().startswith("basic "):
                    return False
                try:
                    raw = base64.b64decode(header.split(None, 1)[1]).decode("utf-8")
                    user, _, password = raw.partition(":")
                except Exception:
                    return False
                try:
                    return bool(service.auth.verify(user, password))
                except Exception:
                    return False

            def _deny(self):
                body = b"Unauthorized"
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="CloudSaver", charset="UTF-8"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _send(self, status: int, body: bytes, content_type: str = "application/octet-stream", extra=None):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                if extra:
                    for key, value in extra.items():
                        if value:
                            self.send_header(key, value)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def _fail(self, exc):
                try:
                    self._send(500, str(exc).encode("utf-8", "replace"), "text/plain; charset=utf-8")
                except Exception:
                    pass

            def _drain_body(self):
                """读掉请求体，避免 keep-alive 残留 body 污染下一次请求（Filmly PROPFIND 带 XML body → 400）。"""
                try:
                    if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                        while True:
                            line = self.rfile.readline(65536)
                            if not line:
                                break
                            size = int(line.split(b";")[0].strip() or b"0", 16)
                            if size == 0:
                                self.rfile.readline(65536)
                                break
                            self.rfile.read(size)
                            self.rfile.readline(65536)
                        return
                    n = int(self.headers.get("Content-Length") or 0)
                except Exception:
                    self.close_connection = True
                    return
                if n > 0:
                    try:
                        self.rfile.read(n)
                    except Exception:
                        self.close_connection = True

            def do_OPTIONS(self):
                self._t0 = time.time()
                self._drain_body()
                if not self._authorized():
                    return self._deny()
                self.send_response(200)
                self.send_header("DAV", "1,2")
                self.send_header("Allow", "OPTIONS, PROPFIND, GET, HEAD")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_PROPFIND(self):
                self._t0 = time.time()
                self._drain_body()
                if not self._authorized():
                    return self._deny()
                rel = _strip_prefix(self.path)
                depth = (self.headers.get("Depth") or "1").strip().lower()
                try:
                    drive = service._make_drive()
                    try:
                        item = service._stat_cached(drive, rel)
                    except Exception:
                        item = None
                    entries = []
                    children = []
                    if item is None:
                        # 根或不存在的路径：当作目录列（夸克根目录 fid=0）
                        if rel == "/":
                            children = service._list_dir_cached(drive, "0")
                            entries.append(("/", None, True))
                        else:
                            self._send(404, b"Not Found", "text/plain")
                            return
                    else:
                        entries.append((rel, item, item.is_dir))
                        if item.is_dir and depth != "0":
                            children = service._list_dir_cached(drive, item.fid)
                    base = "/" if (item is None and rel == "/") else rel
                    pending = []
                    if children:
                        for child in children:
                            cp = posixpath.join(base, child.name)
                            entries.append((cp, child, child.is_dir))
                            if child.is_dir and depth == "infinity":
                                pending.append((cp, child))
                    # Depth: infinity：广度优先递归展开子目录（带上限，防超大目录树拖垮扫描）
                    while pending and len(entries) < 4000:
                        dp, di = pending.pop(0)
                        try:
                            kids = service._list_dir_cached(drive, di.fid)
                        except Exception:
                            continue
                        for child in kids:
                            cp = posixpath.join(dp, child.name)
                            entries.append((cp, child, child.is_dir))
                            if child.is_dir and len(entries) < 4000:
                                pending.append((cp, child))
                    body = service._multistatus(entries)
                    self._send(207, body, "application/xml; charset=utf-8")
                except Exception as exc:
                    self._fail(exc)

            def do_HEAD(self):
                self._serve(head_only=True)

            def do_GET(self):
                self._serve(head_only=False)

            def _serve(self, head_only: bool):
                self._t0 = time.time()
                self._drain_body()
                if not self._authorized():
                    return self._deny()
                rel = _strip_prefix(self.path)
                try:
                    drive = service._make_drive()
                    item = service._stat_cached(drive, rel)
                    if item.is_dir:
                        if head_only:
                            # 对齐 OpenList：目录 HEAD 回 200，供播放器/爆米花探测源可用性；否则资源库页误判"已断开"
                            self._send(200, b"", "httpd/unix-directory")
                            return
                        self._send(405, b"Is a directory", "text/plain")
                        return
                    # 文件 HEAD 快速返回元数据：不回源、不取下载直链，避免爆米花导入探测时超时判"网络异常/已断开"
                    if head_only:
                        self.send_response(200)
                        self.send_header("Content-Type", _guess_content_type(str(getattr(item, "name", "") or "")))
                        self.send_header("Content-Length", str(int(getattr(item, "size", 0) or 0)))
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("ETag", service._etag_for(item))
                        self.send_header("Content-Disposition", _file_disposition(item.name))
                        self.end_headers()
                        return
                    # 302 转码加速开关（卡顿视频用）：开则 302 到夸克TV转码流（免 Cookie 直连 CDN）；
                    # 失败/未授权自动降级回下面的并发分片代理；关则完全走并发分片（原画质）。
                    _wd_cfg = getattr(getattr(service.runtime, "config", None), "webdav", None)
                    _tc302 = bool(getattr(_wd_cfg, "transcode_302", False))
                    if _tc302:
                        _fail_wait = float(getattr(service, "_tv_fail_until", 0.0) or 0.0) - time.time()
                        if _fail_wait > 0:
                            # ③ 负缓存期内直接走并发分片，不重复等上游失败（避免每条 GET 多 1.5~3s）
                            pass
                        else:
                            try:
                                _tc_url = service._cached(
                                    service._transcode_cache, item.fid, service._TV_CACHE_TTL,
                                    lambda: service._tv_streaming_url(item.fid),
                                )
                                if _tc_url:
                                    service._tv_fail_until = 0.0
                                    service._tv_last_error = ""
                                    service._tv_last_error_at = 0.0
                                    self.send_response(302)
                                    self.send_header("Location", _tc_url)
                                    self.send_header("Cache-Control", "no-store")
                                    self.end_headers()
                                    return
                            except Exception as _tc_exc:
                                _tv_msg = str(_tc_exc)
                                service._tv_last_error = _tv_msg
                                service._tv_last_error_at = time.time()
                                service._tv_fail_until = service._tv_last_error_at + float(
                                    getattr(service, "_TV_FAIL_TTL", 60.0))
                                try:
                                    print("[CSW-WebDAV] transcode 302 unavailable, fallback proxy: %s "
                                          "(negative cache %ds)" % (_tv_msg, int(service._TV_FAIL_TTL)), flush=True)
                                except Exception:
                                    pass

                    # 夸克 CDN 直链基本一次性：每次请求取新链，分片失败时 rotator 自动换链重试
                    # 对齐 OpenList quark_uc：回源 CDN 直链带 Cookie + UA + Referer；
                    # Cookie 必须取链后现算（get_download_url 响应会刷新 __puus，否则 CDN 412）
                    def _dl_headers():
                        return {"User-Agent": drive.session.headers.get("User-Agent", ""),
                                "Referer": "https://pan.quark.cn/",
                                "Cookie": getattr(drive, "cookie", "")}
                    rotator = _UrlRotator(
                        lambda: drive.get_download_url(item.fid), _dl_headers,
                        cache=service._url_cache, ttl=service._URL_CACHE_TTL,
                        key="dl:%s" % item.fid,
                        lock=service._url_lock("dl:%s" % item.fid))
                    range_header = self.headers.get("Range", "")
                    total = int(getattr(item, "size", 0) or 0)

                    # 方案 B：Range 请求走服务端流式并发分片（对齐 OpenList native_proxy Downloader）
                    # 先发 206 头让播放器立即收到首字节，再边下边写，内存恒为 并发数×10MB
                    _rng = service._parse_range(range_header, total) if range_header else None
                    if _rng and not head_only and (_rng[1] - _rng[0] + 1) >= service._PART_MIN_BYTES:
                        self.send_response(206)
                        self.send_header("Content-Type", _guess_content_type(str(getattr(item, "name", "") or "")))
                        self.send_header("Content-Length", str(_rng[1] - _rng[0] + 1))
                        self.send_header("Content-Range", "bytes %d-%d/%d" % (
                            _rng[0], _rng[1], total if total > 0 else _rng[1] + 1))
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("ETag", service._etag_for(item))
                        self.send_header("Last-Modified", service._http_date_for(item))
                        self.send_header("Content-Disposition", _file_disposition(item.name))
                        self.end_headers()
                        service._stream_parts_ranges(self.wfile, rotator, _rng[0], _rng[1])
                        return

                    # 降级：原单连接透传（HEAD / 无 Range / 分片失败）
                    upstream = None
                    status = 0
                    for _try in range(2):
                        _u = rotator.get() if _try == 0 else rotator.refresh()
                        headers = dict(rotator.headers)
                        if range_header:
                            headers["Range"] = range_header
                        upstream = service._dl_session.get(_u, headers=headers, stream=True, timeout=(10, 60))
                        status = upstream.status_code
                        if status < 400:
                            break
                        upstream.close()
                    self.send_response(status)
                    _ct_fb = _guess_content_type(str(getattr(item, "name", "") or ""))
                    for key in ("Content-Type", "Content-Length", "Content-Range",
                                "Accept-Ranges", "ETag", "Last-Modified"):
                        if key == "Content-Type":
                            value = _ct_fb
                        elif key == "ETag":
                            value = service._etag_for(item)
                        elif key == "Last-Modified":
                            value = service._http_date_for(item)
                        else:
                            value = upstream.headers.get(key)
                        if value:
                            self.send_header(key, value)
                    self.send_header("Content-Disposition", _file_disposition(item.name))
                    self.end_headers()
                    if not head_only and status < 400:
                        try:
                            for chunk in upstream.iter_content(chunk_size=512 * 1024):
                                if not chunk:
                                    continue
                                self.wfile.write(chunk)
                        except (BrokenPipeError, ConnectionResetError):
                            pass
                    upstream.close()
                except (BrokenPipeError, ConnectionResetError):
                    return
                except Exception as exc:
                    self._fail(exc)

        httpd = ThreadingHTTPServer((bind, int(port)), Handler)
        httpd.daemon_threads = True
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, daemon=True, name="csw-webdav")
        self._thread.start()

    def stop(self) -> None:
        httpd = self._httpd
        self._httpd = None
        self._thread = None
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:
                pass
            try:
                httpd.server_close()
            except Exception:
                pass

    @staticmethod
    def _etag_for(item) -> str:
        fid = str(getattr(item, "fid", "") or "")
        size = int(getattr(item, "size", 0) or 0)
        return '"%s-%x"' % (fid, size)

    @classmethod
    def _http_date_for(cls, item) -> str:
        ts = float(getattr(item, "mtime", 0) or 0) or cls._FALLBACK_MTIME
        return time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(ts))

    @staticmethod
    def _multistatus(entries) -> bytes:
        lines = ['<?xml version="1.0" encoding="utf-8"?>', '<d:multistatus xmlns:d="DAV:">']
        fallback = WebDAVService._FALLBACK_MTIME
        for path, item, is_dir in entries:
            raw = DAV_PREFIX + ("/" if path == "/" else path)
            if is_dir and not raw.endswith("/"):
                raw += "/"
            href = quote(raw, safe="/")
            lines.append("<d:response>")
            lines.append("<d:href>" + _xesc(href) + "</d:href>")
            lines.append("<d:propstat><d:prop>")
            if is_dir:
                lines.append("<d:resourcetype><d:collection/></d:resourcetype>")
                lines.append("<d:getcontenttype>httpd/unix-directory</d:getcontenttype>")
            else:
                lines.append("<d:resourcetype/>")
                size = int(getattr(item, "size", 0) or 0)
                lines.append("<d:getcontentlength>" + str(size) + "</d:getcontentlength>")
                ctype = _guess_content_type(str(getattr(item, "name", "") or ""))
                lines.append("<d:getcontenttype>" + _xesc(ctype) + "</d:getcontenttype>")
                fid = str(getattr(item, "fid", "") or "")
                lines.append("<d:getetag>" + _xesc(WebDAVService._etag_for(item)) + "</d:getetag>")
            ts = float(getattr(item, "mtime", 0) or 0) or fallback
            lines.append("<d:getlastmodified>" + time.strftime(
                "%a, %d %b %Y %H:%M:%S GMT", time.gmtime(ts)) + "</d:getlastmodified>")
            lines.append("<d:creationdate>" + time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts)) + "</d:creationdate>")
            lines.append("<d:displayname>" + _xesc(posixpath.basename(path) or "/") + "</d:displayname>")
            lines.append("</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat>")
            lines.append("</d:response>")
        lines.append("</d:multistatus>")
        return "".join(lines).encode("utf-8")


__all__ = ["WebDAVService", "detect_hosts"]

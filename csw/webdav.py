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

from csw.quark_drive import QuarkDrive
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
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


def _file_disposition(name: str) -> str:
    return "inline; filename*=UTF-8''" + quote(name)


class WebDAVService:
    """在独立线程里跑一个 WebDAV HTTP 服务；鉴权复用 AuthStore。"""

    # 缓存 TTL（秒）
    _URL_CACHE_TTL = 300.0          # 下载直链缓存 5 分钟
    _TRANSCODE_CACHE_TTL = 1800.0   # 转码直链缓存 30 分钟
    _TV_CACHE_TTL = 600.0           # 夸克TV 转码流直链缓存 10 分钟
    # 服务端流式并发分片（对齐 OpenList native_proxy Downloader）
    _PART_CONCURRENCY = 3           # 并发片数（实测并发5过度争抢，3更优）
    _PART_MIN_BYTES = 1024 * 1024   # 小于 1MB 不分片（moov 等小请求）
    _PART_SIZE = 10 * 1024 * 1024   # 单片上限 10MB
    _PART_RETRIES = 3               # 每片失败重试次数

    def __init__(self, runtime, auth):
        self.runtime = runtime
        self.auth = auth
        self._httpd = None
        self._thread = None
        # 直链缓存：爆米花每条 Range 连接复用，避免重复打夸克 API（A）
        self._url_cache: dict = {}
        self._transcode_cache: dict = {}
        self._cache_lock = threading.Lock()
        # 回源连接池：分片下载复用 keep-alive，省掉每条分片的 DNS/TCP/TLS 握手
        self._dl_session = requests.Session()
        adapter = HTTPAdapter(pool_connections=8, pool_maxsize=8)
        self._dl_session.mount("https://", adapter)
        self._dl_session.mount("http://", adapter)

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
        return QuarkDrive(cookie)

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

    def _tv_streaming_url(self, fid: str) -> str:
        """用夸克TV扫码授权换免 Cookie 转码流直链（302 目标）。"""
        cfg = getattr(getattr(self.runtime, "config", None), "webdav", None)
        refresh = str(getattr(cfg, "tv_refresh_token", "") or "")
        device = str(getattr(cfg, "tv_device_id", "") or "")
        if not refresh:
            raise RuntimeError("还没有授权夸克TV，请先扫码授权")
        tv = QuarkTV(refresh_token=refresh, device_id=device)
        url = tv.get_streaming_url(fid)
        # refresh_token / device_id 可能轮换，写回配置
        try:
            changed = False
            if tv.refresh_token and tv.refresh_token != refresh:
                cfg.tv_refresh_token, changed = tv.refresh_token, True
            if tv.device_id and tv.device_id != device:
                cfg.tv_device_id, changed = tv.device_id, True
            if changed and hasattr(self.runtime.config, "atomic_save"):
                self.runtime.config.atomic_save()
        except Exception:
            pass
        return url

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

    def _fetch_one_part(self, url, headers, start, end):
        """拉取单个分片 [start,end]，失败重试 N 次；返回 bytes 或 None。"""
        expect = end - start + 1
        last_exc = None
        for attempt in range(self._PART_RETRIES):
            try:
                h = dict(headers)
                h["Range"] = "bytes=%d-%d" % (start, end)
                r = self._dl_session.get(url, headers=h, stream=True, timeout=(10, 60))
                buf = io.BytesIO()
                try:
                    for chunk in r.iter_content(chunk_size=256 * 1024):
                        if chunk:
                            buf.write(chunk)
                finally:
                    r.close()
                data = buf.getvalue()
                if len(data) == expect:
                    return data
                last_exc = RuntimeError("part length %d != expect %d" % (len(data), expect))
            except Exception as exc:
                last_exc = exc
            if attempt + 1 < self._PART_RETRIES:
                time.sleep(0.2 * (attempt + 1))
        try:
            print("[CSW-WebDAV] part %d-%d failed after %d retries: %s" % (
                start, end, self._PART_RETRIES, last_exc), flush=True)
        except Exception:
            pass
        return None

    def _stream_parts_ranges(self, wfile, url, headers, start, end):
        """流式并发分片：滑动窗口并发下载、按序写 socket；内存恒为 并发数×PartSize。
        返回 True 正常写完（或播放器主动断开），False 表示某片失败（头已发，只能断连）。"""
        span = end - start + 1
        # 动态分片：span÷并发 均分后 clamp 到 [1MB, 10MB]，小 Range 也能吃满并发窗口，单片不超 10MB
        part = max(self._PART_MIN_BYTES, min(self._PART_SIZE, span // self._PART_CONCURRENCY))
        bounds = []
        s = start
        first = True
        while s <= end:
            cur = self._PART_MIN_BYTES if first else part  # 首片切 1MB 加速首字节
            e = min(s + cur - 1, end)
            bounds.append((s, e))
            s = e + 1
            first = False
        n = len(bounds)
        conc = min(self._PART_CONCURRENCY, n)
        with ThreadPoolExecutor(max_workers=conc) as ex:
            inflight = []
            nxt = 0

            def pump():
                nonlocal nxt
                while nxt < n and len(inflight) < conc:
                    bs, be = bounds[nxt]
                    inflight.append((nxt, ex.submit(self._fetch_one_part, url, headers, bs, be)))
                    nxt += 1

            pump()
            while inflight:
                idx, fut = inflight.pop(0)
                data = fut.result()
                pump()
                if data is None:
                    return False
                try:
                    wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    return True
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

            def do_OPTIONS(self):
                if not self._authorized():
                    return self._deny()
                self.send_response(200)
                self.send_header("DAV", "1,2")
                self.send_header("Allow", "OPTIONS, PROPFIND, GET, HEAD")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_PROPFIND(self):
                if not self._authorized():
                    return self._deny()
                rel = _strip_prefix(self.path)
                depth = self.headers.get("Depth", "1")
                try:
                    drive = service._make_drive()
                    try:
                        item = drive.stat(rel)
                    except Exception:
                        item = None
                    entries = []
                    if item is None:
                        # 根或不存在的路径：当作目录列（夸克根目录 fid=0）
                        if rel == "/":
                            children = drive.list_dir("0")
                            entries.append(("/", None, True))
                        else:
                            self._send(404, b"Not Found", "text/plain")
                            return
                    else:
                        entries.append((rel, item, item.is_dir))
                        if item.is_dir and depth != "0":
                            children = drive.list_dir(item.fid)
                    if item is None and rel == "/":
                        for child in children:
                            entries.append(("/" + child.name, child, child.is_dir))
                    elif item is not None and item.is_dir and depth != "0":
                        for child in children:
                            entries.append((posixpath.join(rel, child.name), child, child.is_dir))
                    body = service._multistatus(entries)
                    self._send(207, body, "application/xml; charset=utf-8")
                except Exception as exc:
                    self._fail(exc)

            def do_HEAD(self):
                self._serve(head_only=True)

            def do_GET(self):
                self._serve(head_only=False)

            def _serve(self, head_only: bool):
                if not self._authorized():
                    return self._deny()
                rel = _strip_prefix(self.path)
                try:
                    drive = service._make_drive()
                    item = drive.stat(rel)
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
                        self.send_header("Content-Type", _guess_content_type(item.name))
                        self.send_header("Content-Length", str(int(getattr(item, "size", 0) or 0)))
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("Content-Disposition", _file_disposition(item.name))
                        self.end_headers()
                        return
                    # 302 转码加速开关（卡顿视频用）：开则 302 到夸克TV转码流（免 Cookie 直连 CDN）；
                    # 失败/未授权自动降级回下面的并发分片代理；关则完全走并发分片（原画质）。
                    _wd_cfg = getattr(getattr(service.runtime, "config", None), "webdav", None)
                    _tc302 = bool(getattr(_wd_cfg, "transcode_302", False))
                    if _tc302:
                        try:
                            _tc_url = service._cached(
                                service._transcode_cache, item.fid, service._TV_CACHE_TTL,
                                lambda: service._tv_streaming_url(item.fid),
                            )
                            if _tc_url:
                                self.send_response(302)
                                self.send_header("Location", _tc_url)
                                self.send_header("Cache-Control", "no-store")
                                self.end_headers()
                                return
                        except Exception as _tc_exc:
                            try:
                                print("[CSW-WebDAV] transcode 302 unavailable, fallback proxy: %s" % _tc_exc, flush=True)
                            except Exception:
                                pass

                    url = service._cached(
                        service._url_cache, item.fid, service._URL_CACHE_TTL,
                        lambda: drive.get_download_url(item.fid),
                    )
                    # 对齐 OpenList quark_uc：回源 CDN 直链带 Cookie + UA + Referer
                    headers = {"User-Agent": drive.session.headers.get("User-Agent", ""),
                               "Referer": "https://pan.quark.cn/",
                               "Cookie": getattr(drive, "cookie", "")}
                    range_header = self.headers.get("Range", "")
                    total = int(getattr(item, "size", 0) or 0)

                    # 方案 B：Range 请求走服务端流式并发分片（对齐 OpenList native_proxy Downloader）
                    # 先发 206 头让播放器立即收到首字节，再边下边写，内存恒为 并发数×10MB
                    _rng = service._parse_range(range_header, total) if range_header else None
                    if _rng and not head_only and (_rng[1] - _rng[0] + 1) >= service._PART_MIN_BYTES:
                        self.send_response(206)
                        self.send_header("Content-Type", _guess_content_type(item.name))
                        self.send_header("Content-Length", str(_rng[1] - _rng[0] + 1))
                        self.send_header("Content-Range", "bytes %d-%d/%d" % (
                            _rng[0], _rng[1], total if total > 0 else _rng[1] + 1))
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("Content-Disposition", _file_disposition(item.name))
                        self.end_headers()
                        service._stream_parts_ranges(self.wfile, url, headers, _rng[0], _rng[1])
                        return

                    # 降级：原单连接透传（HEAD / 无 Range / 分片失败）
                    if range_header:
                        headers["Range"] = range_header
                    upstream = service._dl_session.get(url, headers=headers, stream=True, timeout=(10, 60))
                    status = upstream.status_code
                    self.send_response(status)
                    for key in ("Content-Type", "Content-Length", "Content-Range",
                                "Accept-Ranges", "ETag", "Last-Modified"):
                        value = upstream.headers.get(key)
                        if value:
                            self.send_header(key, value)
                    self.send_header("Content-Disposition", _file_disposition(item.name))
                    self.end_headers()
                    if not head_only and status < 400:
                        try:
                            for chunk in upstream.iter_content(chunk_size=256 * 1024):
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
    def _multistatus(entries) -> bytes:
        lines = ['<?xml version="1.0" encoding="utf-8"?>', '<d:multistatus xmlns:d="DAV:">']
        for path, item, is_dir in entries:
            href = DAV_PREFIX + ("/" if path == "/" else path)
            lines.append("<d:response>")
            lines.append("<d:href>" + _xesc(href) + "</d:href>")
            lines.append("<d:propstat><d:prop>")
            if is_dir:
                lines.append("<d:resourcetype><d:collection/></d:resourcetype>")
            else:
                lines.append("<d:resourcetype/>")
                size = int(getattr(item, "size", 0) or 0)
                lines.append("<d:getcontentlength>" + str(size) + "</d:getcontentlength>")
            lines.append("<d:displayname>" + _xesc(posixpath.basename(path) or "/") + "</d:displayname>")
            lines.append("</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat>")
            lines.append("</d:response>")
        lines.append("</d:multistatus>")
        return "".join(lines).encode("utf-8")


__all__ = ["WebDAVService", "detect_hosts"]

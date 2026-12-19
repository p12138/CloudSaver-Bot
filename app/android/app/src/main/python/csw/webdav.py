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
import posixpath
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlsplit

import requests

from csw.quark_drive import QuarkDrive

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


class WebDAVService:
    """在独立线程里跑一个 WebDAV HTTP 服务；鉴权复用 AuthStore。"""

    def __init__(self, runtime, auth):
        self.runtime = runtime
        self.auth = auth
        self._httpd = None
        self._thread = None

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
                        self._send(405, b"Is a directory", "text/plain")
                        return
                    url = drive.get_download_url(item.fid)
                    headers = {"User-Agent": drive.session.headers.get("User-Agent", ""),
                               "Referer": "https://pan.quark.cn/"}
                    range_header = self.headers.get("Range", "")
                    if range_header:
                        headers["Range"] = range_header
                    upstream = requests.get(url, headers=headers, stream=True, timeout=(10, 60))
                    status = upstream.status_code
                    self.send_response(status)
                    for key in ("Content-Type", "Content-Length", "Content-Range",
                                "Accept-Ranges", "ETag", "Last-Modified"):
                        value = upstream.headers.get(key)
                        if value:
                            self.send_header(key, value)
                    self.send_header("Content-Disposition",
                                     "inline; filename*=UTF-8''" + quote(item.name))
                    self.end_headers()
                    if not head_only and status < 400:
                        try:
                            for chunk in upstream.iter_content(chunk_size=64 * 1024):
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

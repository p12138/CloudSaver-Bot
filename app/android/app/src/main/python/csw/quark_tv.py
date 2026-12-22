# -*- coding: utf-8 -*-
"""夸克 TV 端客户端：扫码授权 + 转码流直链（供 WebDAV 302 加速）。

对齐 OpenList drivers/quark_uc_tv：
- 登录：GET /oauth/authorize 出二维码 + query_token -> 轮询 GET /oauth/code 拿 code
  -> POST api.extscreen.com/quarkdrive/token 换 refresh_token / access_token
- 请求签名：x-pan-tm(13位毫秒时间戳) + x-pan-token(sha256(method&path&tm&signKey)) + x-pan-client-id
- 转码流：GET /file?method=streaming&group_by=source&fid=... 返回 data.video_info[].url（免 Cookie 签名直链）
"""
from __future__ import annotations

import hashlib
import time

import requests

API = "https://open-api-drive.quark.cn"
CLIENT_ID = "d3194e61504e493eb6222857bccfed94"
SIGN_KEY = "kw2dvtd7p4t3pjl2d9ed9yc8yej8kw2d"
APP_VER = "1.8.2.2"
CHANNEL = "GENERAL"
CODE_API = "http://api.extscreen.com/quarkdrive"
TV_UA = (
    "Mozilla/5.0 (Linux; U; Android 13; zh-cn; M2004J7AC Build/UKQ1.231108.001) "
    "AppleWebKit/533.1 (KHTML, like Gecko) Mobile Safari/533.1"
)
DEVICE_BRAND = "Xiaomi"
PLATFORM = "tv"
DEVICE_NAME = "M2004J7AC"
DEVICE_MODEL = "M2004J7AC"
BUILD_DEVICE = "M2004J7AC"
BUILD_PRODUCT = "M2004J7AC"
DEVICE_GPU = "Adreno (TM) 550"
ACTIVITY_RECT = "{}"
# 设备/客户端信息（_base_query 与 exchange 共用）
DEVICE_FIELDS = {
    "app_ver": APP_VER,
    "device_brand": DEVICE_BRAND,
    "platform": PLATFORM,
    "device_name": DEVICE_NAME,
    "device_model": DEVICE_MODEL,
    "build_device": BUILD_DEVICE,
    "build_product": BUILD_PRODUCT,
    "device_gpu": DEVICE_GPU,
    "activity_rect": ACTIVITY_RECT,
    "channel": CHANNEL,
}


class QuarkTVError(RuntimeError):
    pass


def _diag_fields(data: dict) -> str:
    """提取错误响应里可用于定位的字段（只取诊断字段，不把 token 等敏感内容写进日志）。"""
    node = data.get("data") if isinstance(data.get("data"), dict) else {}
    parts = []
    for key in ("code", "status", "errno", "error_code", "error_info", "message",
                "device_limit", "max_devices", "limit"):
        val = data.get(key)
        if (val is None or val == "") and key in node:
            val = node.get(key)
        if val is None or val == "" or val == 0 or val == "0":
            continue
        parts.append("%s=%s" % (key, val))
    return ", ".join(parts)


class QuarkTV:
    def __init__(self, refresh_token: str = "", device_id: str = "", access_token: str = ""):
        self.refresh_token = str(refresh_token or "")
        self.device_id = str(device_id or "")
        self.access_token = str(access_token or "")
        self.session = requests.Session()

    def _ensure_device(self) -> str:
        if not self.device_id:
            self.device_id = hashlib.md5(str(time.time()).encode()).hexdigest()
        return self.device_id

    def _sign(self, method: str, pathname: str):
        ts = str(int(time.time() * 1000))
        device_id = self._ensure_device()
        req_id = hashlib.md5((device_id + ts).encode()).hexdigest()
        token_data = "%s&%s&%s&%s" % (method, pathname, ts, SIGN_KEY)
        x_pan_token = hashlib.sha256(token_data.encode()).hexdigest()
        return ts, x_pan_token, req_id

    def _base_query(self, req_id: str) -> dict:
        return {
            "req_id": req_id,
            "access_token": self.access_token,
            "device_id": self._ensure_device(),
            **DEVICE_FIELDS,
        }

    def _request(self, pathname: str, method: str = "GET", params=None):
        ts, x_pan_token, req_id = self._sign(method, pathname)
        headers = {
            "Accept": "application/json, text/plain, */*",
            "User-Agent": TV_UA,
            "x-pan-tm": ts,
            "x-pan-token": x_pan_token,
            "x-pan-client-id": CLIENT_ID,
        }
        query = self._base_query(req_id)
        if params:
            query.update(params)
        try:
            resp = self.session.request(
                method, API + pathname, params=query, headers=headers, timeout=20
            )
        except requests.RequestException as exc:
            raise QuarkTVError("夸克TV 请求失败：%s" % exc) from exc
        try:
            data = resp.json()
        except ValueError:
            raise QuarkTVError("夸克TV 返回了非 JSON 响应（HTTP %s）" % resp.status_code)
        status = int(data.get("status") or 0)
        errno = int(data.get("errno") or 0)
        error_info = str(data.get("error_info") or "")
        low = error_info.lower()
        token_invalid = (
            (status == -1 and errno in (10001, 11001))
            or "access token" in low
            or "access_token" in low
            or "token无效" in low
            or "token 无效" in low
        )
        if token_invalid and self.refresh_token:
            self.refresh()
            return self._request(pathname, method, params)
        if status >= 400 or errno != 0:
            diag = _diag_fields(data)
            detail = error_info or ("夸克TV 请求失败 status=%s errno=%s" % (status, errno))
            try:
                print("[CSW-TV] %s %s error: %s" % (method, pathname, diag or detail), flush=True)
            except Exception:
                pass
            raise QuarkTVError("%s（接口 %s %s%s）" % (
                detail, method, pathname, ("，" + diag) if diag else ""))
        return data

    def get_login_code(self):
        """获取 TV 端扫码登录二维码（base64 图片）与 query_token。"""
        data = self._request("/oauth/authorize", "GET", params={
            "auth_type": "code",
            "client_id": CLIENT_ID,
            "scope": "netdisk",
            "qrcode": "1",
            "qr_width": "460",
            "qr_height": "460",
        })
        qr_data = str(data.get("qr_data") or "")
        query_token = str(data.get("query_token") or "")
        if not qr_data or not query_token:
            raise QuarkTVError("夸克TV 登录二维码获取失败")
        return qr_data, query_token

    def get_code(self, query_token: str) -> str:
        data = self._request("/oauth/code", "GET", params={
            "client_id": CLIENT_ID,
            "scope": "netdisk",
            "query_token": query_token,
        })
        code = str(data.get("code") or "")
        if not code:
            raise QuarkTVError("尚未在夸克 App 内确认授权")
        return code

    def exchange(self, code=None):
        """用 code 或 refresh_token 换 access_token / refresh_token。"""
        _tm, _token, req_id = self._sign("POST", "/token")
        body = {
            "req_id": req_id,
            "device_id": self._ensure_device(),
            **DEVICE_FIELDS,
        }
        body["code" if code else "refresh_token"] = code or self.refresh_token
        try:
            resp = self.session.post(
                CODE_API + "/token", json=body,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/plain, */*",
                    # api.extscreen.com 有 WAF：python-requests 默认 UA 会被 403 HTML 拦截，必须带浏览器/TV UA
                    "User-Agent": TV_UA,
                },
                timeout=20,
            )
        except requests.RequestException as exc:
            raise QuarkTVError("夸克TV 令牌交换失败：%s" % exc) from exc
        try:
            data = resp.json()
        except ValueError:
            raise QuarkTVError("夸克TV 令牌接口返回了非 JSON 响应")
        node = data.get("data") or {}
        refresh = str(node.get("refresh_token") or "")
        access = str(node.get("access_token") or "")
        if int(data.get("code") or 0) != 200 or not (refresh or access):
            detail = (str(node.get("error_info") or node.get("message") or "")
                      or str(data.get("message") or "") or "夸克TV 令牌交换失败")
            body_diag = _diag_fields(data)
            try:
                print("[CSW-TV] POST /token error: %s" % (body_diag or detail), flush=True)
            except Exception:
                pass
            raise QuarkTVError("%s（接口 POST /token%s）" % (
                detail, ("，" + body_diag) if body_diag else ""))
        self.refresh_token = refresh or self.refresh_token
        self.access_token = access
        return self.refresh_token, access

    def refresh(self):
        return self.exchange(code=None)

    def get_streaming_url(self, fid: str) -> str:
        """取视频转码流直链（免 Cookie 签名 URL，可直接 302）。"""
        data = self._request("/file", "GET", params={
            "method": "streaming",
            "group_by": "source",
            "fid": str(fid),
            "resolution": "low,normal,high,super,2k,4k",
            "support": "dolby_vision",
        })
        node = data.get("data") or {}
        for info in (node.get("video_info") or []):
            url = str((info or {}).get("url") or "")
            if url:
                return url
        raise QuarkTVError("夸克TV 没有返回可用的转码流地址")


__all__ = ["QuarkTV", "QuarkTVError"]

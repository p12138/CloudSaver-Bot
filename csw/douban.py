"""豆瓣电影搜索与详情查询。"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import tempfile
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Referer": "https://movie.douban.com/",
}

# 豆瓣图片有防盗链，平台直接抓会返回 418，必须先由本进程带 Referer 取回本地
_DEFAULT_POSTER_DIR = Path(tempfile.gettempdir()) / "csb_posters"

# 豆瓣标题常带 LTR 标记等零宽字符，并在结尾附「 (年份)」，与详情里的年份重复
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u200e\u200f\ufeff"), None)
_TRAILING_YEAR = re.compile(r"\s*[(（]\d{4}[)）]\s*$")
_POSTER_HOST_RE = re.compile(r"//img\d+\.doubanio\.com/")
_SIZE_RE = re.compile(r"/(?:s|m|l)_ratio_poster/")


def poster_candidates(url: str) -> list[str]:
    """返回同一个海报的可尝试地址，img1/2/3 优先，原始地址兜底。"""
    if not _POSTER_HOST_RE.search(url):
        return [url]
    candidates = [
        _POSTER_HOST_RE.sub(f"//img{number}.doubanio.com/", url)
        for number in (1, 2, 3)
    ]
    candidates.append(url)
    return list(dict.fromkeys(candidates))


def poster_variants(url: str) -> list[str]:
    """返回豆瓣海报的高清优先候选地址，失败时逐级降级。"""
    if not _SIZE_RE.search(url):
        return poster_candidates(url)

    candidates: list[str] = []
    for size in ("l", "m", "s"):
        sized_url = _SIZE_RE.sub(f"/{size}_ratio_poster/", url)
        candidates.extend(poster_candidates(sized_url))
    candidates.extend(poster_candidates(url))
    return list(dict.fromkeys(candidates))


def clean_title(raw: str) -> str:
    """去掉净宽字符与结尾年份后缀，得到干净的片名。"""
    text = (raw or "").translate(_INVISIBLE).strip()
    while True:
        stripped = _TRAILING_YEAR.sub("", text).strip()
        if stripped == text:
            return text
        text = stripped


class DoubanClient:
    def __init__(self, timeout: int = 15, cookie: str = "") -> None:
        self.timeout = timeout
        self.cookie = (cookie or "").strip()

    def _headers(self) -> dict[str, str]:
        headers = dict(_HEADERS)
        if self.cookie:
            headers["Cookie"] = self.cookie
        return headers

    def login(self, username: str, password: str) -> dict:
        """账号密码换 Cookie。豆瓣风控严格，多数情况要验证码，由上层切粘贴引导。"""
        try:
            session = requests.Session()
            payload = {
                "name": username, "password": password,
                "remember": "true", "ticket": "", "random": "",
            }
            response = session.post(
                "https://accounts.douban.com/j/mobile/login/basic",
                data=payload, headers=_HEADERS, timeout=self.timeout, allow_redirects=True,
            )
            data = response.json()
            if data.get("status") == "success":
                cookie = "; ".join(f"{k}={v}" for k, v in session.cookies.items())
                return {"ok": True, "cookie": cookie, "message": "登录成功"}
            msg = str(data.get("description") or data.get("message") or "登录失败")
            need_captcha = "captcha" in msg.lower() or "验证" in msg
            return {"ok": False, "need_captcha": need_captcha, "message": msg}
        except (requests.RequestException, ValueError, TypeError) as exc:
            return {"ok": False, "message": f"登录失败：{exc}"}

    def search(self, keyword: str, limit: int = 5) -> list[dict]:
        try:
            response = requests.get(
                "https://movie.douban.com/j/subject_suggest",
                params={"q": keyword},
                headers=self._headers(),
                timeout=self.timeout,
            )
            if response.status_code != 200:
                logger.warning("豆瓣搜索返回 HTTP %s", response.status_code)
                return []
            payload = response.json()
            if not isinstance(payload, list):
                logger.warning("豆瓣搜索返回非数组 JSON")
                return []
            return [
                {
                    "title": clean_title(item.get("title", "")),
                    "img": item.get("img", ""),
                    "year": item.get("year", ""),
                    "id": str(item.get("id", "")),
                    "type": item.get("type", ""),
                    "sub_title": item.get("sub_title", ""),
                }
                for item in payload[:max(0, limit)]
                if isinstance(item, dict)
            ]
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("豆瓣搜索失败：%s", exc)
            return []

    def download_poster(self, url: str, cache_dir: str | Path | None = None) -> str | None:
        """把海报下载到本地并返回路径；平台直接抓豆瓣图会被 418 拒绝。"""
        if not url:
            return None
        root = Path(cache_dir) if cache_dir else _DEFAULT_POSTER_DIR
        try:
            root.mkdir(parents=True, exist_ok=True)
            if not cache_dir:
                try:  # 同一目录可能被别的用户先建过，插件写不进去
                    root.chmod(0o777)
                except OSError:
                    pass
            name = hashlib.md5(("v2:" + url).encode("utf-8")).hexdigest()[:16] + ".jpg"
            target = root / name
            if target.is_file() and target.stat().st_size > 1024:
                return str(target)

            candidates = poster_variants(url)
            for candidate in candidates:
                try:
                    response = requests.get(candidate, headers=self._headers(), timeout=self.timeout)
                    content_type = response.headers.get("Content-Type", "")
                    data = response.content
                    if (response.status_code == 200 and content_type.startswith("image/")
                            and len(data) >= 512):
                        return _write_cached(target, data)
                    logger.debug("豆瓣海报候选失败：%s", candidate)
                except requests.RequestException:
                    logger.debug("豆瓣海报候选请求失败：%s", candidate, exc_info=True)
            logger.warning("豆瓣海报下载失败（已尝试 %d 个地址）", len(candidates))
            return None
        except (requests.RequestException, OSError, ValueError) as exc:
            logger.warning("豆瓣海报下载失败：%s", exc)
            return None

    def wish_list(self, user_id: str, limit: int = 30) -> list[dict]:
        """抓公开「想看」清单，返回片名+海报+条目ID。免登录，用户ID为纯数字。"""
        uid = str(user_id or "").strip()
        if not uid.isdigit():
            return []
        try:
            response = requests.get(
                f"https://movie.douban.com/people/{uid}/wish",
                params={"start": 0, "count": max(limit, 30)},
                headers=self._headers(),
                timeout=self.timeout,
            )
            if response.status_code != 200:
                logger.warning("豆瓣想看页返回 HTTP %s (uid=%s)", response.status_code, uid)
                return []
            html = response.text
        except (requests.RequestException, ValueError) as exc:
            logger.warning("豆瓣想看页抓取失败 (uid=%s)：%s", uid, exc)
            return []

        # 每条：<div class="item comment-item" ...> 里的 <a title="片名" href=".../subject/ID/">
        #       和 <img ... src="海报">
        blocks = re.split(r'<div class="item comment-item"', html)[1:]
        out: list[dict] = []
        for block in blocks:
            title_m = re.search(r'<a[^>]*title="([^"]+)"[^>]*class="nbg"', block)
            img_m = re.search(r'<img[^>]+src="([^"]+)"', block)
            href_m = re.search(r'href="https://movie\.douban\.com/subject/(\d+)/"', block)
            if not (title_m and img_m):
                continue
            out.append({
                "title": clean_title(title_m.group(1)),
                "img": img_m.group(1),
                "id": href_m.group(1) if href_m else "",
            })
            if len(out) >= limit:
                break
        return out

    def verify_cookie(self) -> tuple[bool, str]:
        """用豆瓣账号页实测 Cookie 是否有效。返回 (是否有效, 提示)。"""
        cookie = (self.cookie or "").strip()
        if not cookie:
            return False, "Cookie 为空"
        try:
            response = requests.get(
                "https://www.douban.com/accounts/",
                headers=self._headers(), timeout=self.timeout, allow_redirects=True,
            )
            text = response.text or ""
            # 已登录时账号页含用户昵称/登出入口；未登录会跳转到登录页
            ok = ("登录豆瓣" not in text and ("我的豆瓣" in text or "账号" in text
                  or "logout" in text.lower() or "dbcl2" in cookie))
            if not ok:
                return False, "Cookie 可能已失效（豆瓣返回登录页）"
            return True, "Cookie 有效"
        except (requests.RequestException, ValueError) as exc:
            return False, "验证失败：%s" % exc

    def recommendations(self, limit: int = 30) -> list[dict]:
        """基于已登录 Cookie 的个性化推荐，失败回退到公开热门榜单。"""
        if not (self.cookie or "").strip():
            return self.daily_recommend("热门", limit)
        try:
            response = requests.get(
                "https://movie.douban.com/j/search_subjects",
                params={"type": "movie", "tag": "热门", "sort": "recommend",
                        "page_limit": max(limit, 30), "page_start": 0},
                headers=self._headers(), timeout=self.timeout,
            )
            if response.status_code == 200:
                subjects = (response.json() or {}).get("subjects") or []
                out = []
                for row in subjects:
                    img = str(row.get("cover") or "")
                    if not img:
                        continue
                    out.append({
                        "title": clean_title(str(row.get("title") or "")),
                        "img": img, "id": str(row.get("id") or ""),
                        "rate": str(row.get("rate") or ""), "year": "",
                    })
                    if len(out) >= limit:
                        break
                if out:
                    return out
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("个性化推荐失败，回退热门：%s", exc)
        return self.daily_recommend("热门", limit)

    def daily_recommend(self, tag: str = "热门", limit: int = 30) -> list[dict]:
        """抓公开榜单（每日推荐），免登录。支持 11 分类（电影/剧集/综艺/纪录片）。"""
        CATALOG = {
            "热门电影": ("movie", "热门"), "最新电影": ("movie", "最新"),
            "冷门佳片": ("movie", "冷门佳片"), "经典": ("movie", "经典"),
            "热门电视剧": ("tv", "热门"), "国产剧": ("tv", "国产剧"),
            "欧美剧": ("tv", "欧美剧"), "韩剧": ("tv", "韩剧"),
            "日剧": ("tv", "日剧"), "热门动画": ("tv", "动画"),
            "热门综艺": ("tv", "综艺"), "纪录片": ("tv", "纪录片"),
        }
        mtype, real_tag = CATALOG.get(tag, (None, tag))
        if mtype is None:
            # 兼容旧的短 tag（热门/最新/经典/冷门佳片）按电影处理
            mtype, real_tag = "movie", tag
        try:
            response = requests.get(
                "https://movie.douban.com/j/search_subjects",
                params={"type": mtype, "tag": real_tag, "sort": "recommend",
                        "page_limit": max(limit, 30), "page_start": 0},
                headers=self._headers(), timeout=self.timeout,
            )
            if response.status_code != 200:
                logger.warning("豆瓣榜单返回 HTTP %s", response.status_code)
                return []
            subjects = (response.json() or {}).get("subjects") or []
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("豆瓣榜单抓取失败：%s", exc)
            return []
        out: list[dict] = []
        for row in subjects:
            img = str(row.get("cover") or "")
            if not img:
                continue
            out.append({
                "title": clean_title(str(row.get("title") or "")),
                "img": img, "id": str(row.get("id") or ""),
                "rate": str(row.get("rate") or ""), "year": "",
            })
            if len(out) >= limit:
                break
        return out

    def detail(self, subject_id: str) -> dict | None:
        try:
            response = requests.get(
                "https://movie.douban.com/j/subject_abstract",
                params={"subject_id": subject_id},
                headers=self._headers(),
                timeout=self.timeout,
            )
            if response.status_code != 200:
                logger.warning("豆瓣详情返回 HTTP %s", response.status_code)
                return None
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("r") != 0:
                logger.warning("豆瓣详情响应结构无效")
                return None
            subject = payload.get("subject") or {}
            if not isinstance(subject, dict):
                logger.warning("豆瓣详情缺少 subject 对象")
                return None
            return {
                "rate": subject.get("rate", ""),
                "types": subject.get("types") or [],
                "duration": subject.get("duration", ""),
                "year": subject.get("release_year", ""),
                "title": clean_title(subject.get("title", "")),
                "region": subject.get("region", ""),
                "actors": subject.get("actors") or [],
                "directors": subject.get("directors") or [],
            }
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("豆瓣详情查询失败：%s", exc)
            return None


def _write_cached(target: Path, data: bytes) -> str:
    """写海报缓存；同名文件属于别的用户时，先删或换名，避免整个搜索因权限失败。"""
    try:
        target.write_bytes(data)
        return str(target)
    except PermissionError:
        try:
            target.unlink(missing_ok=True)
            target.write_bytes(data)
            return str(target)
        except OSError:
            unique = target.with_name(f"{target.stem}-{os.getpid()}{target.suffix}")
            unique.write_bytes(data)
            return str(unique)

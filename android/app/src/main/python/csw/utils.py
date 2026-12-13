"""零碎工具：分享码提取、文件名清洗、时间戳。"""

from __future__ import annotations

import re
from datetime import datetime

# 夸克分享链接形如 https://pan.quark.cn/s/1cdfe8f3d6a3 或带 ?pwd=xxxx
_QUARK_SHARE_RE = re.compile(r"pan\.quark\.cn/s/([A-Za-z0-9]+)")
# 115 分享形如 https://115.com/s/xxxx?password=yyyy
_115_SHARE_RE = re.compile(r"(?:115|anxia|115cdn)\.com/s/([A-Za-z0-9]+)")

# 任务名/文件夹名里不能出现的字符
_ILLEGAL_NAME_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')


def extract_uid(url: str) -> str:
    """从分享链接里提取稳定的去重主键。

    优先用分享码；识别不出来就退回完整 URL（去掉 query 和 fragment），
    至少能保证同一链接不会因参数变化被当成两条。
    """
    if not url:
        return ""

    m = _QUARK_SHARE_RE.search(url)
    if m:
        return f"quark:{m.group(1)}"

    m = _115_SHARE_RE.search(url)
    if m:
        return f"115:{m.group(1)}"

    return "raw:" + url.split("?", 1)[0].split("#", 1)[0].strip().rstrip("/")


def sanitize_name(name: str, max_length: int = 40) -> str:
    """把资源标题变成可用的任务名/文件夹名。"""
    text = _ILLEGAL_NAME_CHARS.sub(" ", name or "").strip()
    text = re.sub(r"\s{2,}", " ", text)
    if not text:
        text = "未命名资源"
    if len(text) > max_length:
        text = text[:max_length].rstrip()
    return text


_URL_RE = re.compile(r"https?://\S+")
# 资源站标题常在结尾挂发布者标记，如「繁花 33集全|11壹肆|」
_TRAILING_TAG_RE = re.compile(r"\s*\|[^|]{0,12}\|?\s*$")

# 资源站爱在标题前加 🗄 🎬 之类的图标，卡片字体没这些字形会变成方块
_EMOJI_RE = re.compile(
    "[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff\u2190-\u21ff\ufe0f\u20e3]"
)


def display_title(name: str) -> str:
    """清洗资源标题用于聊天展示：去链接、去图标、去结尾发布者标记、压缩空白。"""
    text = _URL_RE.sub(" ", name or "")
    text = _EMOJI_RE.sub("", text)
    for _ in range(3):
        stripped = _TRAILING_TAG_RE.sub("", text)
        if stripped == text:
            break
        text = stripped
    text = re.sub(r"[\t\r\n]+", " ", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip(" |")


def short_title(name: str, max_length: int = 44) -> str:
    """展示用的定长标题，超长补省略号。"""
    text = display_title(name)
    return text if len(text) <= max_length else text[:max_length].rstrip() + "…"


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")

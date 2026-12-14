"""CloudSaver-Bot：把「搜索资源」和「quark-auto-save 追更」缝在一起的最小胶水层。"""

__version__ = "0.3.12"

# Windows 低权限环境（受限令牌 / 沙箱）下 tempfile 的 chmod 会抛 WinError 5，
# 详见 csw/_wincompat.py。非 Windows 上这个 import 没有任何副作用。
from . import _wincompat  # noqa: E402,F401

"""Windows 受限环境下的 stdlib 兼容垫片。

背景
----
在 Windows 受限令牌 / 沙箱里（Codex 的 ``unelevated`` sandbox 是典型场景），
清理临时目录时会抛 ``PermissionError: [WinError 5]``：

- ``tempfile._resetperms`` 对临时目录做 ``chmod 0o700``，被拒；
- ``shutil.rmtree`` 内部 ``os.walk`` 遍历到子目录时被拒。

后果是几十个用例在 tearDown 阶段集体报错 —— 看起来像"测试全红"，
实际业务逻辑一行没坏。注意 ``ignore_cleanup_errors=True`` 也拦不住：
异常直接从 ``shutil.rmtree`` 的 walk 里抛出，不经过 ``onexc`` 回调。

处理（两层，都只在 Windows 生效，都只吞 ``OSError``）
--------------------------------------------------
1. ``patch_tempfile_perms``：chmod 失败不致命。
2. ``relax_tempdir_rmtree``：删除失败也不致命（临时目录残留即可）。

被测逻辑不受影响；普通（非受限）环境下行为完全不变。

注意：这里**故意不**改 ``tempfile.tempdir``，也不改测试的写入目标。
实测把临时根挪到仓库所在盘，写入 PNG 同样会被沙箱拒绝，还慢 10 倍
（28s vs 2.4s）。沙箱下仍会有一批 ``PermissionError``，属环境限制，
不是业务代码的问题，详见 AGENTS.md §4。
"""

import os
import tempfile

_MARK = "_safe_resetperms"
_RMTREE_MARK = "_safe_rmtree"


def patch_tempfile_perms() -> bool:
    """把 tempfile._resetperms 换成容错版本。返回是否发生了替换。"""
    if os.name != "nt":
        return False

    orig = getattr(tempfile, "_resetperms", None)
    if orig is None or getattr(orig, "__name__", "") == _MARK:
        return False

    def _safe_resetperms(path):
        try:
            orig(path)
        except OSError:
            pass

    _safe_resetperms.__name__ = _MARK
    tempfile._resetperms = _safe_resetperms
    return True


def relax_tempdir_rmtree() -> bool:
    """让 TemporaryDirectory 的删除失败不致命。返回是否发生了替换。

    hook 点必须是 ``_rmtree``：``cleanup()``（实例方法）和 ``_cleanup()``
    （finalizer）最终都走 ``cls._rmtree(name, ...)``，只包其中一个会漏掉
    另一条路径。
    """
    if os.name != "nt":
        return False

    td = tempfile.TemporaryDirectory
    orig = td.__dict__["_rmtree"].__func__
    if getattr(orig, "__name__", "") == _RMTREE_MARK:
        return False

    def _safe_rmtree(cls, name, ignore_errors=False, repeated=False):
        try:
            orig(cls, name, ignore_errors, repeated)
        except OSError:
            # 受限环境删不掉：留着即可，不能让它把测试结果染红。
            pass

    _safe_rmtree.__name__ = _RMTREE_MARK
    td._rmtree = classmethod(_safe_rmtree)
    return True


if os.name == "nt":  # pragma: no cover - 仅 Windows 生效
    patch_tempfile_perms()
    relax_tempdir_rmtree()

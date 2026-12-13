"""Windows 受限环境下的 stdlib 兼容垫片。

背景
----
Codex 的 Windows 沙箱用「受限令牌 + 本地组 ``CodexSandboxUsers`` 授权」实现：
命令进程的令牌里带 restricted SID，只有该组在 DACL 里出现的对象才可写。

问题在于 Python 建临时目录时会**改写 DACL**：

- ``tempfile.mkdtemp`` 调用 ``os.mkdir(path, 0o700)``。Windows 上 ``os.mkdir``
  的 mode 不是默认 0o777 时会额外调一次 ``chmod``，而 ``chmod`` 会把目录的
  DACL 替换成「仅属主完全控制」，继承来的 ``CodexSandboxUsers`` 授权被抹掉。
  结果是**目录建得出来，但往里写文件一律 PermissionError**。
- ``tempfile._resetperms`` 在清理阶段也会 ``chmod 0o700``，同样被拒。

实测证据（2026-12-08，Codex ``windows.sandbox = "unelevated"``）：

===============================  ==========================
操作                             结果
===============================  ==========================
PowerShell 写入已有目录            OK
``os.mkdir(d, 0o777)`` + 写文件    OK
``os.mkdir(d, 0o700)`` + 写文件    PermissionError
``tempfile.mkdtemp()`` + 写文件    PermissionError
===============================  ==========================

处理（三层，都只在 Windows 生效）
----------------------------------
1. ``patch_mkdtemp_mode``：``mkdtemp`` 改成用默认 mode 建目录，不再触发 chmod，
   继承 ACL 得以保留。这是关键补丁。
2. ``patch_tempfile_perms``：``_resetperms`` 的 chmod 失败不再致命。
3. ``relax_tempdir_rmtree``：清理阶段删不掉也不致命（临时目录残留即可）。

普通（非受限）环境下行为完全不变，只是少了「临时目录仅属主可访问」这一层
保护；在 Windows 上本来也依赖父目录 ACL，实际影响可忽略。
"""

import errno
import os
import sys
import tempfile

_MKDTEMP_MARK = "_acl_safe_mkdtemp"
_MARK = "_safe_resetperms"
_RMTREE_MARK = "_safe_rmtree"


def patch_mkdtemp_mode() -> bool:
    """让 mkdtemp 用默认 mode 建目录，避免 chmod 重写 DACL。返回是否替换。"""
    if os.name != "nt":
        return False

    orig = tempfile.mkdtemp
    if getattr(orig, "__name__", "") == _MKDTEMP_MARK:
        return False

    def _acl_safe_mkdtemp(suffix=None, prefix=None, dir=None):
        prefix, suffix, dir, output_type = tempfile._sanitize_params(
            prefix, suffix, dir
        )
        names = tempfile._get_candidate_names()
        if output_type is bytes:
            names = map(os.fsencode, names)

        for seq in range(tempfile.TMP_MAX):
            name = next(names)
            path = os.path.join(dir, prefix + name + suffix)
            sys.audit("tempfile.mkdtemp", path)
            try:
                os.mkdir(path)  # 默认 mode=0o777：不调 chmod，保留继承 ACL
            except FileExistsError:
                continue
            except PermissionError:
                # 与 stdlib 一致：Windows 上「同名目录已存在」也报这个
                if os.name == "nt" and os.path.isdir(dir) and seq < tempfile.TMP_MAX - 1:
                    continue
                raise
            return os.path.abspath(path)

        raise FileExistsError(errno.EEXIST, "No usable temporary directory name found")

    tempfile.mkdtemp = _acl_safe_mkdtemp
    return True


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
            # 受限令牌改不了 DACL：跳过即可，别让它把清理流程打断。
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
    patch_mkdtemp_mode()
    patch_tempfile_perms()
    relax_tempdir_rmtree()

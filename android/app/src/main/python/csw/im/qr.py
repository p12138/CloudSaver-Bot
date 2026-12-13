"""把二维码内容渲染成终端可扫的字符画，或存成 PNG。

`qrcode` 是可选依赖：没装时两个函数都返回 None，调用方（`serve.py bind`）会退回
只打印原始 URL，不影响服务启动。这也是为什么这里只在 import 期 try/except，不抛。
"""

from __future__ import annotations

from pathlib import Path

try:  # 可选依赖，缺了不该炸整个 serve
    import qrcode
except ImportError:  # pragma: no cover - 取决于部署环境
    qrcode = None


def _matrix(text: str, border: int) -> list[list[bool]] | None:
    """算出二维码模块矩阵；库缺失或内容为空时返回 None。"""
    if qrcode is None:
        return None
    text = (text or "").strip()
    if not text:
        return None
    code = qrcode.QRCode(border=border, box_size=1)
    code.add_data(text)
    code.make(fit=True)
    return code.get_matrix()


def ascii_qr(text: str, *, border: int = 2) -> str | None:
    """终端里可扫的二维码：每个模块两字符宽；左右静区一起保留（少了会影响识别）。"""
    matrix = _matrix(text, border)
    if not matrix:
        return None
    return "\n".join("".join("██" if cell else "  " for cell in row) for row in matrix)


def qr_png_bytes(text: str, *, box_size: int = 8, border: int = 2) -> bytes | None:
    """Render a QR PNG in memory; return None when qrcode/Pillow is unavailable."""
    if qrcode is None or not (text or "").strip():
        return None
    try:
        import io
        image = qrcode.make((text or "").strip(), box_size=box_size, border=2 if border is None else border)
        stream = io.BytesIO()
        image.save(stream, format="PNG")
        return stream.getvalue()
    except (ImportError, OSError):
        return None


def save_png(text: str, path: Path, *, box_size: int = 8, border: int = 2) -> Path | None:
    """存成 PNG；缺 Pillow 或写盘失败时返回 None，交给调用方降级。"""
    if qrcode is None or not (text or "").strip():
        return None
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        qrcode.make((text or "").strip(), box_size=box_size, border=border).save(str(target))
        return target
    except (ImportError, OSError):
        return None

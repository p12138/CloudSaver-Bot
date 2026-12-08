import tempfile
import unittest
from pathlib import Path

from csw.im import qr

HAS_QRCODE = qr.qrcode is not None


def _has_pil() -> bool:
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False
    return True


@unittest.skipUnless(HAS_QRCODE, "未安装 qrcode，跳过二维码渲染测试")
class AsciiQrTest(unittest.TestCase):
    def test_renders_square_matrix(self):
        art = qr.ascii_qr("https://liteapp.weixin.qq.com/q/7GiQu1?qrcode=abc&bot_type=3")
        self.assertIsNotNone(art)
        rows = art.split("\n")
        self.assertGreater(len(rows), 10)
        widths = {len(row.rstrip()) for row in rows}
        self.assertEqual(len(widths), 1, f"每行宽度应一致，实际 {sorted(widths)}")

    def test_blank_text_returns_none(self):
        self.assertIsNone(qr.ascii_qr("   "))
        self.assertIsNone(qr.ascii_qr(""))


@unittest.skipUnless(HAS_QRCODE and _has_pil(), "需要 qrcode + Pillow，跳过 PNG 测试")
class SavePngTest(unittest.TestCase):
    def test_writes_png_and_creates_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sub" / "bind-qr.png"
            result = qr.save_png("https://example.com/x", target)
            self.assertEqual(result, target)
            self.assertTrue(target.is_file())
            self.assertGreater(target.stat().st_size, 500)

    def test_blank_text_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(qr.save_png("  ", Path(tmp) / "x.png"))


if __name__ == "__main__":
    unittest.main()

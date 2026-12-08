import asyncio
import base64
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from csw.im import ilink as ilink_module
from csw.im.ilink import CDN_BASE, ILinkClient, ILinkError, aes_padded_size, pkcs7_pad


class FakeAsyncClient:
    def __init__(self, *args, **kwargs):
        self.post = AsyncMock()

    async def aclose(self):
        pass


class FakeHttpx:
    AsyncClient = FakeAsyncClient


class FakeResponse:
    def __init__(self, status_code=200, headers=None, text=""):
        self.status_code = status_code
        self.headers = headers or {}
        self.text = text


class ImageProtocolTests(unittest.TestCase):
    def test_padding_helpers_boundaries(self):
        for size in (0, 1, 15, 16, 17, 31, 32, 33):
            self.assertEqual(len(pkcs7_pad(b"x" * size)), aes_padded_size(size))
        self.assertEqual(aes_padded_size(0), 16)
        self.assertEqual(aes_padded_size(15), 16)
        self.assertEqual(aes_padded_size(16), 32)
        self.assertEqual(aes_padded_size(17), 32)
        self.assertEqual(aes_padded_size(32), 48)
        self.assertEqual(pkcs7_pad(b""), b"\x10" * 16)
        self.assertEqual(pkcs7_pad(b"x" * 16), b"x" * 16 + b"\x10" * 16)
        self.assertEqual(pkcs7_pad(b"x" * 17), b"x" * 17 + b"\x0f" * 15)
        self.assertEqual(len(pkcs7_pad(b"x" * 17)), aes_padded_size(17))


class SendImageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        patcher = patch.object(ilink_module, "httpx", FakeHttpx)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = ILinkClient("https://example", "secret")
        self.addAsyncCleanup(self.client.aclose)
        self.client._client.post = AsyncMock()

    async def test_send_image_full_flow(self):
        raw = b"jpeg-bytes-16!" + b"!"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "poster.jpg"
            path.write_bytes(raw)
            self.client._post = AsyncMock(side_effect=[
                {"upload_param": "p", "upload_full_url": ""},
                {},
            ])
            self.client._client.post.return_value = FakeResponse(
                headers={"x-encrypted-param": "encrypted"}, text="ok"
            )
            await self.client.send_image("user", path, "ctx")

        upload_body, send_body = [call.args[1] for call in self.client._post.await_args_list]
        self.assertEqual(upload_body["media_type"], 1)
        self.assertEqual(upload_body["filesize"], aes_padded_size(len(raw)))
        self.assertEqual(upload_body["rawsize"], len(raw))
        self.assertEqual(upload_body["rawfilemd5"], hashlib.md5(raw).hexdigest())
        self.assertEqual(len(upload_body["aeskey"]), 32)
        self.assertTrue(upload_body["no_need_thumb"])

        cdn_call = self.client._client.post.await_args
        self.assertTrue(cdn_call.args[0].startswith(CDN_BASE + "/upload?"))
        self.assertIn("encrypted_query_param=p", cdn_call.args[0])
        self.assertIn("filekey=" + upload_body["filekey"], cdn_call.args[0])
        self.assertEqual(cdn_call.kwargs["headers"], {"Content-Type": "application/octet-stream"})
        self.assertEqual(len(cdn_call.kwargs["content"]), upload_body["filesize"])

        msg = send_body["msg"]
        item = msg["item_list"][0]
        self.assertEqual(item["type"], 2)
        self.assertEqual(item["image_item"]["media"]["encrypt_query_param"], "encrypted")
        self.assertEqual(item["image_item"]["media"]["encrypt_type"], 1)
        self.assertEqual(
            item["image_item"]["media"]["aes_key"],
            base64.b64encode(upload_body["aeskey"].encode("ascii")).decode("ascii"),
        )
        self.assertEqual(item["image_item"]["mid_size"], upload_body["filesize"])
        self.assertEqual(msg["message_type"], 2)
        self.assertEqual(msg["message_state"], 2)
        self.assertEqual(msg["context_token"], "ctx")
        self.assertEqual(msg["from_user_id"], "")

    async def test_missing_upload_address_raises_before_upload(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "poster.jpg"
            path.write_bytes(b"jpeg")
            self.client._post = AsyncMock(return_value={
                "upload_param": "", "upload_full_url": "",
            })
            with patch("Crypto.Cipher.AES") as aes_mock:
                with self.assertRaises(ILinkError) as caught:
                    await self.client.send_image("user", path)
        self.assertEqual(str(caught.exception), "\u7f3a\u5c11\u4e0a\u4f20\u5730\u5740")
        aes_mock.new.assert_not_called()
        self.client._client.post.assert_not_awaited()

    async def test_missing_encrypted_param_raises(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "poster.jpg"
            path.write_bytes(b"jpeg")
            self.client._post = AsyncMock(return_value={
                "upload_param": "p", "upload_full_url": "https://cdn/upload",
            })
            self.client._client.post.return_value = FakeResponse(status_code=500, text="bad gateway")
            with self.assertRaises(ILinkError) as caught:
                await self.client.send_image("user", path)
        self.assertIn("HTTP 500", str(caught.exception))
        self.assertIn("bad gateway", str(caught.exception))

    async def test_missing_file_raises(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "missing.jpg"
            with self.assertRaises(ILinkError) as caught:
                await self.client.send_image("user", path)
        self.assertIn("图片文件不存在", str(caught.exception))

    async def test_missing_crypto_dependency_raises_ilink_error(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "poster.jpg"
            path.write_bytes(b"jpeg")
            with patch.dict("sys.modules", {"Crypto": None, "Crypto.Cipher": None}):
                with self.assertRaises(ILinkError) as caught:
                    await self.client.send_image("user", path)
        self.assertEqual(
            str(caught.exception), "缺少依赖 pycryptodome，请安装 requirements.txt 中的依赖"
        )


if __name__ == "__main__":
    unittest.main()
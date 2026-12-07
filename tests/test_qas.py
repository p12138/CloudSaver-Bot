import json
import unittest

import requests

from csw.qas import QasClient, QasError


class FakeResponse:
    def __init__(self, chunks=(), status_code=200, text="", json_body=None):
        self.chunks = list(chunks)
        self.status_code = status_code
        self.text = text
        self.json_body = json_body
        self.closed = False

    def iter_content(self, chunk_size=1):
        yield from self.chunks

    def json(self):
        if self.json_body is not None:
            return self.json_body
        return json.loads(self.text)

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, *responses):
        self.prepared = None
        self.responses = list(responses)
        self.calls = []
        self.returned = []
        self.kwargs = None

    def request(self, method, url, **kwargs):
        self.kwargs = kwargs
        request = requests.Request(
            method,
            url,
            params=kwargs.get("params"),
            json=kwargs.get("json"),
            headers=kwargs.get("headers"),
        )
        self.prepared = request.prepare()
        self.calls.append((method, url, kwargs, self.prepared))
        response = self.responses.pop(0)
        self.returned.append(response)
        return response


class QasClientTests(unittest.TestCase):
    def test_run_now_sends_empty_tasklist_and_reads_full_sse_stream(self):
        client = QasClient("https://qas.example", "token")
        session = FakeSession(FakeResponse([
            "data: ===============程序开始===============\n\n".encode("utf-8"),
            "data: 任务执行中\n\n".encode("utf-8"),
            b"data: [DONE]\n\n",
        ]))
        client.session = session

        self.assertEqual(client.run_now().lines, [])

        method, url, kwargs, prepared = session.calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(prepared.url.split("?")[0], "https://qas.example/run_script_now")
        self.assertIn("token=token", prepared.url)
        self.assertEqual(json.loads(prepared.body), {"tasklist": []})
        self.assertEqual(prepared.headers["Content-Type"], "application/json")
        self.assertTrue(kwargs["stream"])
        self.assertEqual(kwargs["timeout"], (30, 300))
        self.assertTrue(session.returned[0].closed)

    def test_run_now_reports_not_logged_in(self):
        client = QasClient("https://qas.example", "token")
        client.session = FakeSession(FakeResponse([
            'data: {"success": false, "message": "未登录"}\n\n'.encode("utf-8"),
        ]))

        with self.assertRaisesRegex(QasError, "qas 未登录或 token 失效"):
            client.run_now()

    def test_run_now_scopes_task_and_returns_receipt_file_tree(self):
        task = {
            "taskname": "【港剧】痞子无间道.全集",
            "shareurl": "https://pan.quark.cn/s/example",
            "savepath": "/来自：分享/影视",
            "enddate": "2027-01-01",
            "addition": True,
            "pattern": "",
        }
        config_response = FakeResponse(json_body={"success": True, "data": {"tasklist": [task]}})
        # Chunk boundary splits a receipt line; SSE frame separators must not end the tree block.
        sse = (
            "data: ===============程序开始===============\n\n"
            "data: 🧩 载入插件\n\n"
            f"data: 📢 ✅《{task['taskname']}》添加追更：\n\n"
            "data: /来自：分享/影视\n\n"
            "data: ├── 🎞️01国语.mp4\n\n"
            "data: ├── 🎞️02国语.mp4\n\n"
            "data: └── 🎞️粤语\n\n"
            "data:     ├── 🎞️粤语01.mp4\n\n"
            "data:     └── 🎞️粤语02.mp4\n\n"
            "data: ===============程序结束===============\n\n"
            "data: [DONE]\n\n"
        )
        cut = sse.index("添加追更") + 2
        stream = FakeResponse([sse[:cut].encode("utf-8"), sse[cut:].encode("utf-8")])
        session = FakeSession(config_response, stream)
        client = QasClient("https://qas.example", "token")
        client.session = session

        receipt = client.run_now(task["taskname"])

        self.assertEqual(session.calls[1][2]["json"], {"tasklist": [task]})
        self.assertEqual(receipt.lines, [
            "✅ 转存完成 → /来自：分享/影视",
            "├── 🎞️01国语.mp4",
            "├── 🎞️02国语.mp4",
            "└── 🎞️粤语",
            "├── 🎞️粤语01.mp4",
            "└── 🎞️粤语02.mp4",
        ])
        self.assertEqual(receipt.files, [
            "/来自：分享/影视/01国语.mp4",
            "/来自：分享/影视/02国语.mp4",
            "/来自：分享/影视/粤语/粤语01.mp4",
            "/来自：分享/影视/粤语/粤语02.mp4",
        ])
        self.assertTrue(stream.closed)

    def test_receipt_with_unparseable_nonempty_block_returns_no_files(self):
        client = QasClient("https://qas.example", "token")
        sse = (
            "data: ✅《x》添加追更：\n\n"
            "data: /来自：分享/影视\n\n"
            "data: 不是文件树行\n\n"
            "data: ===============程序结束===============\n\n"
            "data: [DONE]\n\n"
        )
        client.session = FakeSession(FakeResponse([sse.encode("utf-8")]))

        receipt = client.run_now()

        self.assertEqual(receipt.files, [])
        self.assertEqual(receipt.lines, ["✅ 转存完成 → /来自：分享/影视", "不是文件树行"])

    def test_run_now_returns_no_new_files_message(self):
        client = QasClient("https://qas.example", "token")
        client.session = FakeSession(FakeResponse([
            "data: 任务结束：没有新的转存任务\n\n".encode("utf-8"),
            b"data: [DONE]\n\n",
        ]))

        self.assertEqual(client.run_now().lines, ["📭 网盘里已是最新，没有新文件需要转存"])

    def test_run_now_raises_matching_task_failure(self):
        task = {"taskname": "x", "shareurl": "https://pan.quark.cn/s/x", "savepath": "/影视", "enddate": ""}
        session = FakeSession(
            FakeResponse(json_body={"success": True, "data": {"tasklist": [task]}}),
            FakeResponse(["data: ❌《x》转存失败：目录不存在\n\n".encode("utf-8"), b"data: [DONE]\n\n"]),
        )
        client = QasClient("https://qas.example", "token")
        client.session = session

        with self.assertRaisesRegex(QasError, "❌《x》转存失败：目录不存在"):
            client.run_now("x")

    def test_run_now_rejects_unknown_task(self):
        client = QasClient("https://qas.example", "token")
        client.session = FakeSession(FakeResponse(json_body={"success": True, "data": {"tasklist": []}}))

        with self.assertRaisesRegex(QasError, "不存在任务"):
            client.run_now("missing")

        self.assertEqual(len(client.session.calls), 1)
        self.assertTrue(client.session.responses == [])


if __name__ == "__main__":
    unittest.main()

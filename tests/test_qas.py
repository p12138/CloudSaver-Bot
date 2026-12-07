import json
import unittest

import requests

from csw.qas import QasClient, QasError


class FakeResponse:
    def __init__(self, chunks, status_code=200, text=""):
        self.chunks = chunks
        self.status_code = status_code
        self.text = text
        self.closed = False

    def iter_content(self, chunk_size=1):
        yield from self.chunks

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, response):
        self.prepared = None
        self.response = response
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
        return self.response


class QasClientTests(unittest.TestCase):
    def test_run_now_sends_json_body(self):
        client = QasClient("https://qas.example", "token")
        session = FakeSession(FakeResponse([
            "data: ===============程序开始===============\n\n".encode("utf-8"),
            "data: 任务执行中\n\n".encode("utf-8"),
            b"data: [DONE]\n\n",
        ]))
        client.session = session

        self.assertTrue(client.run_now()["success"])

        prepared = session.prepared
        self.assertEqual(prepared.method, "POST")
        self.assertEqual(prepared.url.split("?")[0], "https://qas.example/run_script_now")
        self.assertIn("token=token", prepared.url)
        self.assertEqual(json.loads(prepared.body), {})
        self.assertEqual(prepared.headers["Content-Type"], "application/json")
        self.assertTrue(session.kwargs["stream"])
        self.assertEqual(session.kwargs["timeout"], (30, 300))
        self.assertTrue(session.response.closed)

    def test_run_now_reports_not_logged_in(self):
        client = QasClient("https://qas.example", "token")
        client.session = FakeSession(FakeResponse([
            '{"success": false, "message": "未登录"}'.encode("utf-8"),
        ]))

        with self.assertRaisesRegex(QasError, "qas 未登录或 token 失效"):
            client.run_now()


if __name__ == "__main__":
    unittest.main()

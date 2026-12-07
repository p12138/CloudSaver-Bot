import json
import unittest

import requests

from csw.qas import QasClient


class FakeResponse:
    status_code = 200
    text = ""

    def json(self):
        return {"success": True}


class FakeSession:
    def __init__(self):
        self.prepared = None

    def request(self, method, url, **kwargs):
        request = requests.Request(
            method,
            url,
            params=kwargs.get("params"),
            json=kwargs.get("json"),
            headers=kwargs.get("headers"),
        )
        self.prepared = request.prepare()
        return FakeResponse()


class QasClientTests(unittest.TestCase):
    def test_run_now_sends_json_body(self):
        client = QasClient("https://qas.example", "token")
        session = FakeSession()
        client.session = session

        self.assertTrue(client.run_now()["success"])

        prepared = session.prepared
        self.assertEqual(prepared.method, "POST")
        self.assertEqual(prepared.url.split("?")[0], "https://qas.example/run_script_now")
        self.assertEqual(json.loads(prepared.body), {})
        self.assertEqual(prepared.headers["Content-Type"], "application/json")


if __name__ == "__main__":
    unittest.main()

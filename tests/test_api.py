from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from artifact_bench.store import Shelf
from artifact_bench.web import BenchServer

class ApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.shelf = Shelf(Path(self.tmp.name) / "test.sqlite3")
        self.token = "test-local-only-token-for-artifact-bench"
        self.server = BenchServer(0, self.shelf, api_token=self.token)
        t = Thread(target=self.server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(t.join, 2)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, payload=None, token=None, extra=None):
        headers = dict(extra or {})
        if token:
            headers["Authorization"] = "Bearer " + token
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            connection.request(method, path, body=data, headers=headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_publish_then_read_and_list(self):
        path = "/api/v1/artifacts"
        payload = {"title":"Chat output", "kind":"html", "content":"<h1>First</h1>"}
        status, first = self.request("POST", path, payload, token=self.token)
        self.assertEqual(status, 201)
        self.assertTrue(first["url"].endswith("/a/chat-output/1"))
        payload.update(slug=first["slug"], content="<h1>Second</h1>")
        self.assertEqual(self.request("POST", path, payload, token=self.token)[1]["version"], 2)
        self.assertEqual(self.request("GET", path, token=self.token)[1]["artifacts"][0]["active"], 2)
        self.assertEqual(self.request("GET", path + "/chat-output/versions/1", token=self.token)[1]["version"]["content"],
                         "<h1>First</h1>")

    def test_token_and_browser_boundary(self):
        path = "/api/v1/artifacts"
        self.assertEqual(self.request("GET", path)[0], 401)
        self.assertEqual(self.request("GET", path, token="wrong")[0], 401)
        self.assertEqual(self.request("GET", path, token=self.token, extra={"Origin":"https://example.test"})[0], 403)
        self.assertEqual(self.request("GET", path, token=self.token, extra={"Sec-Fetch-Site":"same-origin"})[0], 403)
        self.assertEqual(self.request("GET", path, token=self.token, extra={"Host":"wrong.example"})[0], 403)
        self.server.api_token = None
        self.assertEqual(self.request("GET", path, token=self.token)[0], 503)

    def test_openapi_and_invalid_payload(self):
        self.assertIn("publishArtifact", str(self.request("GET", "/api/v1/openapi.json")[1]))
        for payload in ([], {"kind":[]}, {"title":"Demo","kind":"text","content":"x","invented":1}):
            self.assertEqual(self.request("POST", "/api/v1/artifacts", payload, token=self.token)[0], 400)

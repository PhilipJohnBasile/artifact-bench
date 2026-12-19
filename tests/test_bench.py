from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode
import unittest

from artifact_bench.store import Shelf, Invalid, Missing
from artifact_bench.web import BenchServer

class StoreTest(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.shelf = Shelf(Path(d.name) / "test.sqlite3")

    def test_version_review_and_rollback(self):
        a = self.shelf.publish("Rink notes", "markdown", "# Hello")
        n = self.shelf.note(a["slug"], 1, "Introduction", "Expand the setup")
        b = self.shelf.publish("Rink notes", "text", "New version", a["slug"])
        self.assertEqual(b["version"], 2)
        self.shelf.activate(a["slug"], 1)
        self.assertEqual(self.shelf.get(a["slug"])["version"]["content"], "# Hello")
        self.assertEqual([x["number"] for x in self.shelf.get(a["slug"])["history"]], [2, 1])
        self.assertEqual(self.shelf.notes(a["slug"], 2), [])
        self.shelf.resolve(a["slug"], n)
        self.assertEqual(self.shelf.list()[0]["open_notes"], 0)

    def test_concurrent_versions(self):
        with ThreadPoolExecutor(5) as workers:
            results = list(workers.map(lambda i: self.shelf.publish("Concurrent", "text", str(i)), range(8)))
        self.assertEqual({r["version"] for r in results}, set(range(1, 9)))

    def test_validation(self):
        with self.assertRaises(Invalid):
            self.shelf.publish("Rink notes", "text", "Hello", "invalid slug")
        with self.assertRaises(Invalid):
            self.shelf.publish("Rink notes", "text", "")
        with self.assertRaises(Missing):
            self.shelf.activate("does-not-exist", 1)

class WebTest(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.s = BenchServer(0, Shelf(Path(d.name) / "test.sqlite3"))
        t = Thread(target=self.s.serve_forever, daemon=True)
        t.start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(t.join, 2)
        self.addCleanup(self.s.shutdown)

    def call(self, method, path, fields=None, headers=None):
        c = HTTPConnection("127.0.0.1", self.s.server_port, timeout=3)
        hdrs = {} if headers is None else dict(headers)
        if fields is not None:
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            c.request(method, path, urlencode(fields) if fields is not None else None, headers=hdrs)
            r = c.getresponse()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read().decode()
        finally:
            c.close()

    def test_create_and_review_through_http(self):
        origin = {"Origin": self.s.origin}
        fields = {"title":"Dashboard & notes", "slug":"rink", "kind":"html", "content":"<h1>Dashboard</h1>"}
        status, hdr, _ = self.call("POST", "/publish", fields, origin)
        self.assertEqual(status, 303)
        path = hdr["location"]
        _, _, view = self.call("GET", path)
        self.assertIn("Dashboard &amp; notes", view)
        self.assertNotIn("<iframe", view)
        _, _, view = self.call("GET", path + "?run=1")
        self.assertIn('sandbox="allow-scripts"', view)
        _, hdr, body = self.call("GET", "/preview/rink/1")
        self.assertEqual(body, "<h1>Dashboard</h1>")
        self.assertIn("connect-src 'none'", hdr["content-security-policy"])
        _, hdr, _ = self.call("GET", "/download/rink/1")
        self.assertIn('attachment; filename="rink-v1.html"', hdr["content-disposition"])
        status, _, _ = self.call("POST", "/note/rink/1", {"anchor":"Dashboard", "body":"<em>Plain text</em>"}, origin)
        self.assertEqual(status, 303)
        self.assertIn("&lt;em&gt;Plain text", self.call("GET", path)[2])
        self.assertEqual(self.call("POST", "/resolve/rink/1/1", {"resolved": "1"}, origin)[0], 303)
        self.assertIn("Resolved", self.call("GET", path)[2])

    def test_request_boundaries(self):
        self.assertEqual(self.call("GET", "/", headers={"Host": "unexpected.example"})[0], 403)
        self.assertEqual(self.call("POST", "/publish", {"title": "No origin"})[0], 403)
        self.assertEqual(self.call("POST", "/publish", {"title": "Wrong origin"},
                                   {"Origin": "https://unexpected.example"})[0], 403)
        self.assertEqual(self.call("GET", "/preview/missing/1")[0], 404)

if __name__ == "__main__":
    unittest.main()

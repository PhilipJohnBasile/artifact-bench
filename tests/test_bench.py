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

    def test_migrate_existing_notes_and_track_state_changes(self):
        self.shelf.publish("First", "text", "first")
        self.shelf.publish("Second", "text", "second")
        first = self.shelf.note("first", 1, "intro", "first note")
        self.shelf.note("second", 1, "body", "second note")
        self.shelf.resolve("first", first)
        # Recreate the database state of an installation with the old schema.
        with self.shelf.db() as db:
            db.execute("DROP INDEX notes_open_by_artifact")
        updated = Shelf(self.shelf.path)
        self.assertEqual({r["slug"]: r["open_notes"] for r in updated.list()}, {"first": 0, "second": 1})
        self.assertEqual(updated.notes("first", 1)[0]["body"], "first note")
        with updated.db() as db:
            plan = db.execute("EXPLAIN QUERY PLAN SELECT COUNT(*) FROM notes WHERE slug=? AND resolved=0",
                              ("first",)).fetchall()
            self.assertTrue(any("notes_open_by_artifact" in row[-1] for row in plan))
        updated.resolve("first", first, resolved=False)
        self.assertEqual({r["slug"]: r["open_notes"] for r in updated.list()}, {"first": 1, "second": 1})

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

    def test_sample_search_and_pagination(self):
        self.assertIn("Try the sample", self.call("GET", "/")[2])
        self.assertIn("Launch readiness", self.call("GET", "/new?sample=1")[2])
        self.assertEqual(self.s.shelf.list(), [])
        for n in range(26):
            self.s.shelf.publish(f"Artifact {n:02}", "markdown" if n % 2 else "text", "Hello")
        result = self.call("GET", "/")[2]
        self.assertEqual(result.count('class="card"'), 24)
        self.assertIn("Page 1 of 2", result)
        result = self.call("GET", "/?page=2")[2]
        self.assertEqual(result.count('class="card"'), 2)
        result = self.call("GET", "/?q=Artifact+01&kind=markdown")[2]
        self.assertEqual(result.count('class="card"'), 1)
        self.assertIn("Artifact 01", result)
        self.assertIn("No matching artifacts", self.call("GET", "/?q=%25%5F")[2])

    def test_markdown_and_collision_leave_existing_artifact_intact(self):
        origin = {"Origin": self.s.origin}
        fields = {"title":"Draft", "slug":"draft", "kind":"markdown", "content":"# Heading\n\n<b>Raw is text</b>"}
        status, hdr, _ = self.call("POST", "/publish", fields, origin)
        self.assertEqual(status, 303)
        output = self.call("GET", hdr["location"])[2]
        self.assertIn("<h1>Heading</h1>", output)
        self.assertIn("&lt;b&gt;Raw is text&lt;/b&gt;", output)
        fields["content"] = "# Preserve this draft"
        status, _, output = self.call("POST", "/publish", fields, origin)
        self.assertEqual(status, 400)
        self.assertIn("already in use", output)
        self.assertIn("# Preserve this draft", output)
        self.assertEqual(self.s.shelf.get("draft")["active"], 1)
        self.assertEqual(self.call("POST", "/revise/draft", fields, origin)[0], 303)
        self.assertEqual(self.s.shelf.get("draft")["active"], 2)

    def test_quick_capture_never_saves_or_runs_on_ingest(self):
        origin = {"Origin": self.s.origin}
        source = "Example reply:\n```html\n<title>Demo</title><script>console.log(42)</script>\n```"
        status, _, body = self.call("POST", "/capture", {"content": source}, origin)
        self.assertEqual(status, 200)
        self.assertIn("Unsaved preview", body)
        self.assertIn('value="Demo"', body)
        self.assertNotIn("<script>console.log", body)
        self.assertEqual(self.s.shelf.list(), [])
        status, headers, body = self.call("POST", "/draft-preview",
            {"kind": "html", "content": "<p>Unsaved</p>"}, origin)
        self.assertEqual(status, 200)
        self.assertEqual(body, "<p>Unsaved</p>")
        self.assertIn("sandbox allow-scripts", headers["content-security-policy"])
        self.assertEqual(self.s.shelf.list(), [])
        self.assertEqual(self.call("POST", "/draft-preview", {"kind": "html", "content": "Demo"})[0], 403)
        fields = {"quick": "1", "title": "落書き", "kind": "html", "content": "<p>Unsaved</p>"}
        first = self.call("POST", "/publish", fields, origin)
        second = self.call("POST", "/publish", fields, origin)
        self.assertEqual((first[0], second[0]), (303, 303))
        self.assertNotEqual(first[1]["location"], second[1]["location"])
        self.assertEqual([x["active"] for x in self.s.shelf.list()], [1, 1])

    def test_request_boundaries(self):
        self.assertEqual(self.call("GET", "/", headers={"Host": "unexpected.example"})[0], 403)
        self.assertEqual(self.call("POST", "/publish", {"title": "No origin"})[0], 403)
        self.assertEqual(self.call("POST", "/publish", {"title": "Wrong origin"},
                                   {"Origin": "https://unexpected.example"})[0], 403)
        self.assertEqual(self.call("GET", "/preview/missing/1")[0], 404)

if __name__ == "__main__":
    unittest.main()

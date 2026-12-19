from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from zipfile import ZipFile

from docx import Document

from artifact_bench.exports import build_export
from artifact_bench.store import Invalid, Shelf
from artifact_bench.web import BenchServer


class ExportTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.shelf = Shelf(self.root / "bench.db")

    def test_archive_is_self_contained_and_excludes_other_versions_and_notes(self):
        source = '<!doctype html><title>Café</title><button onclick="this.textContent=42">Go</button>'
        self.shelf.publish("Café", "html", source, "cafe")
        self.shelf.note("cafe", 1, "Private", "Do not export")
        self.shelf.publish("Café", "html", "<h1>Newest revision</h1>", "cafe")
        item = self.shelf.get("cafe", 1)
        name, mime, binary = build_export(item, "web-zip")
        self.assertEqual((name, mime), ("cafe-v1-site.zip", "application/zip"))
        with ZipFile(BytesIO(binary)) as archive:
            self.assertEqual(set(archive.namelist()), {"index.html", ".nojekyll"})
            self.assertEqual(archive.read("index.html"), source.encode())
        self.assertEqual(build_export(item, "source")[2], source.encode())
        with self.assertRaises(Invalid):
            build_export(item, "docx")

    def test_editable_docx_and_safe_html_for_markdown(self):
        markdown = ("# Sprint\n\n**Bold** and *italic*.\n\n1. First\n2. Second\n\n"
                    "| Item | Status |\n| --- | --- |\n| Dock | Ready |\n\n"
                    "```sh\necho ready\n```\n\n<script>demo</script>")
        self.shelf.publish("Sprint", "markdown", markdown, "sprint")
        item = self.shelf.get("sprint")
        _, _, output = build_export(item, "docx")
        doc = Document(BytesIO(output))
        self.assertEqual(doc.paragraphs[0].style.name, "Heading 1")
        self.assertEqual(doc.paragraphs[0].text, "Sprint")
        self.assertTrue(doc.paragraphs[1].runs[0].bold)
        self.assertIn("2. Second", [p.text for p in doc.paragraphs])
        self.assertEqual(doc.tables[0].cell(1, 0).text, "Dock")
        self.assertIn("echo ready", [p.text for p in doc.paragraphs])
        out = build_export(item, "html")[2].decode()
        self.assertIn("<strong>Bold</strong>", out)
        self.assertIn("&lt;script&gt;demo&lt;/script&gt;", out)
        self.assertNotIn("<script>", out)

    def test_http_attachment_for_current_selected_revision(self):
        self.shelf.publish("Plan", "text", "First", "plan")
        self.shelf.publish("Plan", "text", "Second", "plan")
        with BenchServer(0, self.shelf) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with_http = HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                try:
                    with_http.request("GET", "/export/plan/1?format=docx")
                    response = with_http.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.getheader("Content-Disposition"), 'attachment; filename="plan-v1.docx"')
                    doc = Document(BytesIO(response.read()))
                    self.assertEqual(doc.paragraphs[0].text, "First")
                    with_http.request("GET", "/export/plan/1?format=unknown")
                    response = with_http.getresponse()
                    self.assertEqual(response.status, 400)
                    response.read()
                finally:
                    with_http.close()
            finally:
                server.shutdown()
                thread.join()

    def test_cli_exports_without_overwriting(self):
        self.shelf.publish("Plan", "text", "First", "plan")
        output = self.root / "plan.txt"
        command = [sys.executable, "-m", "artifact_bench.cli", "--db", str(self.shelf.path),
                   "export", "plan", "--output", str(output)]
        self.assertEqual(subprocess.run(command, capture_output=True).returncode, 0)
        self.assertEqual(output.read_text(), "First")
        output.write_text("Do not overwrite")
        self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
        self.assertEqual(output.read_text(), "Do not overwrite")

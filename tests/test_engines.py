from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from artifact_bench.engines import generate, make_request, result_text
from artifact_bench.store import Invalid, Shelf

SOURCE = "<!doctype html><html><h1>Generated fixture</h1></html>"
FIXTURES = {
    "openai-chat": ("/v1/chat/completions", {"choices":[{"message":{"content":"```html\n" + SOURCE + "\n```","reasoning":"not source"},"finish_reason":"stop"}]}),
    "openai-responses": ("/v1/responses", {"status":"completed","output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":SOURCE}]}]}),
    "anthropic": ("/v1/messages", {"stop_reason":"end_turn","content":[{"type":"thinking","thinking":"excluded"},{"type":"text","text":SOURCE}]}),
    "gemini": ("/v1beta/models/fixture:generateContent", {"candidates":[{"finishReason":"STOP","content":{"parts":[{"thought":True,"text":"excluded"},{"text":SOURCE}]}}]}),
    "ollama": ("/api/chat", {"done":True,"done_reason":"stop","message":{"content":SOURCE}})
}

class WireTest(unittest.TestCase):
    def setUp(self):
        requests = []
        fixtures = {path: data for path, data in FIXTURES.values()}
        class Fixture(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                requests.append((self.path, dict(self.headers.items()), json.loads(raw)))
                if self.path == "/redirect/chat/completions":
                    self.send_response(307)
                    self.send_header("Location", "/v1/chat/completions")
                    self.end_headers()
                    return
                body = json.dumps(fixtures.get(self.path, {})).encode()
                self.send_response(200 if self.path in fixtures else 404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        self.origin = f"http://127.0.0.1:{self.http.server_port}"
        self.requests = requests
        t = Thread(target=self.http.serve_forever, daemon=True)
        t.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(t.join, 2)
        self.addCleanup(self.http.shutdown)

    def test_five_renderer_protocols_over_http(self):
        for name, (path, _) in FIXTURES.items():
            with self.subTest(engine=name), patch.dict(os.environ, BENCH_TEST_API_KEY="synthetic-fixture"):
                base = "/v1beta" if name == "gemini" else "" if name == "ollama" else "/v1"
                actual = generate(name, self.origin + base, "fixture", "html", "Build a dashboard", 100, 5, "BENCH_TEST_API_KEY")
                self.assertEqual(actual, SOURCE)
                actual_path, headers, body = self.requests[-1]
                headers = {k.lower(): v for k,v in headers.items()}
                self.assertEqual(actual_path, path)
                self.assertIn("Build a dashboard", json.dumps(body))
                self.assertNotIn("synthetic-fixture", json.dumps(body))
                if name == "anthropic":
                    self.assertEqual(headers["x-api-key"], "synthetic-fixture")
                    self.assertIn("anthropic-version", headers)
                elif name == "gemini":
                    self.assertEqual(headers["x-goog-api-key"], "synthetic-fixture")
                else:
                    self.assertEqual(headers["authorization"], "Bearer synthetic-fixture")
                if name == "openai-responses":
                    self.assertIs(body["store"], False)

    def test_provider_fallback_does_not_follow_redirects_or_run_tools(self):
        with self.assertRaisesRegex(Invalid, "redirect"):
            generate("openai-chat", self.origin + "/redirect", "fixture", "html", "Build a dashboard", 100, 5)
        self.assertEqual([r[0] for r in self.requests], ["/redirect/chat/completions"])
        with self.assertRaises(Invalid):
            result_text("openai-chat", {"choices":[{"finish_reason":"tool_calls","message":{"content":"tool"}}]}, "html")
        with self.assertRaises(Invalid):
            result_text("openai-chat", {"choices":[{"finish_reason":"length","message":{"content":SOURCE}}]}, "html")
        with self.assertRaises(Invalid):
            make_request("openai-chat", "http://remote.example/v1", "fixture", "html", "Build a dashboard", 100)
        with self.assertRaises(Invalid):
            make_request("openai-chat", "https://user:private@remote.example/v1", "fixture", "html", "Build a dashboard", 100)

    def test_cli_generates_and_accepts_unknown_engine_output(self):
        with TemporaryDirectory() as folder:
            db = Path(folder) / "fixture.sqlite3"
            cmd = [sys.executable, "-m", "artifact_bench.cli", "--db", str(db)]
            result = subprocess.run(cmd + ["generate","--engine","openai-chat","--base-url",self.origin + "/v1",
                       "--model","fixture","--title","New artifact","--prompt","Build a sample dashboard",
                       "--chat-token-field","max_completion_tokens"], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout)["version"], 1)
            self.assertIn("max_completion_tokens", self.requests[-1][2])
            result = subprocess.run(cmd + ["publish","-","--kind","html","--title","New artifact"],
                       input=("```html\n"+SOURCE+"\n```").encode(), capture_output=True, check=True)
            self.assertEqual(json.loads(result.stdout)["version"], 2)
            self.assertEqual(Shelf(db).get("new-artifact")["version"]["content"], SOURCE)

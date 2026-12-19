"""Publish one local file using the opt-in loopback API."""
import json
import os
from pathlib import Path
import sys
from urllib.request import Request, urlopen

if len(sys.argv) not in {3, 4}:
    raise SystemExit("Usage: python examples/publish-via-api.py FILE TITLE [SLUG]")
token = os.environ.get("ARTIFACT_BENCH_TOKEN")
if not token:
    raise SystemExit("Set ARTIFACT_BENCH_TOKEN in this local shell first.")
path = Path(sys.argv[1])
if path.stat().st_size > 1_000_000:
    raise SystemExit("The source must be at most 1 MB.")
kind = {".htm": "html", ".html": "html", ".md": "markdown", ".markdown":"markdown"}.get(path.suffix.lower(), "text")
payload = {"title": sys.argv[2], "kind": kind, "content": path.read_text(encoding="utf-8")}
if len(sys.argv) == 4:
    payload["slug"] = sys.argv[3]
request = Request("http://127.0.0.1:8765/api/v1/artifacts", method="POST",
                  headers={"Content-Type": "application/json", "Authorization": "Bearer " + token},
                  data=json.dumps(payload).encode("utf-8"))
with urlopen(request, timeout=10) as response:
    print(json.dumps(json.load(response), indent=2))

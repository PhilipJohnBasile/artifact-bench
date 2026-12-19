from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import re
from urllib.parse import parse_qs, urlsplit
from .store import Invalid, Missing, MAX_CONTENT

BASE_CSP = "default-src 'none'; style-src 'self'; frame-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
PREVIEW_CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
               "style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; "
               "worker-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
KINDS = {"html": "Interactive HTML", "markdown": "Markdown", "text": "Plain text"}
EXT = {"html": "html", "markdown": "md", "text": "txt"}

def h(value):
    return escape(str(value), quote=True)

def page(title, body):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{h(title)} · Artifact Bench</title><link rel="stylesheet" href="/style.css"></head>
    <body><header class="top"><a class="brand" href="/"><span aria-hidden="true">▤</span> Artifact Bench</a>
    <a href="/new" class="button accent">New artifact</a></header><main>{body}</main>
    <footer>ARTIFACT BENCH <span>Local workspace · SQLite</span></footer></body></html>"""

def gallery(items):
    cards = "".join(f"""<a class="card" href="/a/{r['slug']}"><small>{h(KINDS[r['kind']])}</small>
       <h2>{h(r['title'])}</h2><span class="slug">/{r['slug']}</span>
       <div class="meta"><span>Version {r['active']}</span><span>{r['open_notes']} open notes</span></div></a>""" for r in items)
    if not cards:
        cards = '<section class="empty"><h2>Your bench is empty</h2><p>Paste a page or use the CLI to publish the included interactive example.</p><a class="button accent" href="/new">Create an artifact</a></section>'
    return page("Library", f"""<section class="hero"><p class="eyebrow">LOCAL WORKSPACE / LIBRARY</p>
        <h1>A place for what your agents make.</h1><p>Preview interactive work, review changes, and keep every version close.</p>
        </section><div class="section-title"><h2>Your artifacts</h2><span>{len(items)} on the bench</span></div>
        <section class="grid">{cards}</section>""")

def editor(item=None):
    is_new = item is None
    title = "" if is_new else item["title"]
    slug = "" if is_new else item["slug"]
    kind = "html" if is_new else item["version"]["kind"]
    source = "" if is_new else item["version"]["content"]
    slug_attrs = '' if is_new else ' readonly'
    options = "".join(f'<option value="{k}"{" selected" if k == kind else ""}>{label}</option>' for k, label in KINDS.items())
    heading = "New artifact" if is_new else "Publish a revision"
    return page(heading, f"""<p class="eyebrow">WORKBENCH / PUBLISH</p><h1>{heading}</h1>
      <form class="panel editor" action="/publish" method="post">
      <label>Title<input name="title" value="{h(title)}" required maxlength="120"></label>
      <label>Artifact ID <small>(optional for a new artifact)</small><input name="slug" value="{h(slug)}" maxlength="60"{slug_attrs}
      pattern="[a-z0-9]+(?:-[a-z0-9]+)*" placeholder="project-dashboard"></label>
      <label>Format<select name="kind">{options}</select></label>
      <label>Source<textarea name="content" required rows="16" spellcheck="false" placeholder="Paste self-contained HTML, Markdown, or text.">{h(source)}</textarea></label>
      <button class="accent">Publish version</button></form>""")

def document(data, notes, run):
    slug, v = data["slug"], data["version"]
    n = v["number"]; current = n == data["active"]
    back = f"/a/{slug}/{n}"
    versions = "".join(f'<a href="/a/{slug}/{x["number"]}"' +
                       (' aria-current="page"' if x["number"] == n else '') +
                       f'>v{x["number"]}{" · active" if x["number"] == data["active"] else ""}</a>'
                       for x in data["history"])
    if v["kind"] == "html" and run:
        view = f'<iframe title="Interactive artifact preview" sandbox="allow-scripts" referrerpolicy="no-referrer" src="/preview/{slug}/{n}"></iframe>'
    elif v["kind"] == "html":
        view = f"""<div class="empty"><h2>Interactive preview is paused</h2><p>Run this page only if you trust its source. The preview is isolated from the workbench.</p>
                    <a class="button accent" href="{back}?run=1">Run preview</a></div>"""
    else:
        view = f'<pre class="source">{h(v["content"])}</pre>'
    restore = "" if current else f'<form action="/activate/{slug}/{n}" method="post"><button>Make active</button></form>'
    review = "".join(f"""<article class="note"><small>{h(x['anchor'])} · {"Resolved" if x['resolved'] else "Open"}</small>
        <p>{h(x['body'])}</p><form action="/resolve/{slug}/{n}/{x['id']}" method="post">
        <input name="resolved" type="hidden" value="{0 if x['resolved'] else 1}"><button>{"Reopen" if x['resolved'] else "Resolve"}</button></form></article>"""
        for x in notes) or '<p class="hint">No notes on this version yet.</p>'
    return page(data["title"], f"""<p class="eyebrow"><a href="/">LIBRARY</a> / {h(slug)} / V{n}</p>
      <h1>{h(data['title'])}</h1><div class="controls"><a class="button" href="/edit/{slug}/{n}">Revise source</a>
      <a class="button" href="/download/{slug}/{n}">Download</a>{restore}</div>
      <div class="workspace"><section class="panel preview"><div class="panel-head"><h2>Preview</h2>
      <small>{h(KINDS[v['kind']])}{' · source view' if v['kind'] == 'markdown' else ''}</small></div>{view}</section>
      <aside><section class="panel history"><h2>Versions</h2><nav aria-label="Versions">{versions}</nav></section>
      <section class="panel feedback"><h2>Review notes</h2>{review}
      <form action="/note/{slug}/{n}" method="post"><label>Section or element<input name="anchor" required maxlength="160"
      placeholder="e.g. Revenue chart"></label><label>Feedback<textarea name="body" required maxlength="4000" rows="3"></textarea></label>
      <button class="accent">Add note</button></form></section></aside></div>""")

class BenchServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, port, shelf):
        super().__init__(("127.0.0.1", port), BenchHandler)
        self.shelf = shelf
        self.host_header = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host_header}"

class BenchHandler(BaseHTTPRequestHandler):
    def send(self, text, status=200, kind="text/html; charset=utf-8", csp=BASE_CSP, filename=None):
        data = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Security-Policy", csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), usb=(), payment=()")
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, path):
        self.send_response(303)
        self.send_header("Location", path)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def guard(self, write=False):
        if self.headers.get("Host") != self.server.host_header:
            raise PermissionError("Use the exact loopback address shown by the server.")
        origin = self.headers.get("Origin")
        fetch_site = self.headers.get("Sec-Fetch-Site")
        if write and (origin != self.server.origin or (fetch_site and fetch_site != "same-origin")):
            raise PermissionError("Only the local workbench can submit changes.")

    def error(self, err):
        status = 403 if isinstance(err, PermissionError) else 404 if isinstance(err, Missing) else 400
        self.send(page("Request not completed", f'<h1>Request not completed</h1><p>{h(err)}</p><a href="/">Back to the bench</a>'), status)

    def do_GET(self):
        try:
            self.guard()
            url = urlsplit(self.path)
            path = url.path
            shelf = self.server.shelf
            if path == "/style.css":
                return self.send(files("artifact_bench").joinpath("assets", "bench.css").read_text(encoding="utf-8"),
                                 kind="text/css; charset=utf-8")
            if path == "/":
                return self.send(gallery(shelf.list()))
            if path == "/new":
                return self.send(editor())
            m = re.fullmatch(r"/(a|edit|preview|download)/([a-z0-9-]{1,60})(?:/([0-9]{1,9}))?", path)
            if not m:
                raise Missing("Page not found.")
            action, slug, number = m.groups()
            data = shelf.get(slug, int(number) if number else None)
            v = data["version"]
            if action == "edit":
                return self.send(editor(data))
            if action == "preview":
                if v["kind"] != "html":
                    raise Missing("Interactive preview is only available for HTML.")
                return self.send(v["content"], csp=PREVIEW_CSP)
            if action == "download":
                return self.send(v["content"], kind="application/octet-stream",
                                 filename=f"{slug}-v{v['number']}.{EXT[v['kind']]}")
            return self.send(document(data, shelf.notes(slug, v["number"]), url.query == "run=1"))
        except (Missing, Invalid, ValueError, PermissionError) as exc:
            self.error(exc)

    def do_POST(self):
        try:
            self.guard(write=True)
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise Invalid("Use the workbench form to submit changes.")
            if self.headers.get("Transfer-Encoding") is not None:
                raise Invalid("Transfer encoding is unsupported.")
            lengths = self.headers.get_all("Content-Length") or []
            if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0]) > 8:
                raise Invalid("Invalid form length.")
            length = int(lengths[0])
            if not 0 < length <= MAX_CONTENT * 3 + 4096:
                raise Invalid("Form exceeds the content limit.")
            raw = self.rfile.read(length)
            fields = parse_qs(raw.decode("ascii"), encoding="utf-8", errors="strict", max_num_fields=8)
            def get(name):
                return fields.get(name, [""])[0]
            shelf = self.server.shelf
            if self.path == "/publish":
                rec = shelf.publish(get("title"), get("kind"), get("content"), get("slug") or None)
                return self.redirect(f"/a/{rec['slug']}/{rec['version']}")
            m = re.fullmatch(r"/(note|activate|resolve)/([a-z0-9-]{1,60})/([0-9]{1,9})(?:/([0-9]{1,9}))?", self.path)
            if not m:
                raise Missing("Page not found.")
            action, slug, n, note_id = m.groups()
            if action == "activate" and note_id is None:
                shelf.activate(slug, int(n))
            elif action == "note" and note_id is None:
                shelf.note(slug, int(n), get("anchor"), get("body"))
            elif action == "resolve" and note_id and get("resolved") in {"0", "1"}:
                shelf.resolve(slug, int(note_id), get("resolved") == "1")
            else:
                raise Invalid("Invalid review action.")
            self.redirect(f"/a/{slug}/{n}")
        except (Missing, Invalid, ValueError, PermissionError) as exc:
            self.error(exc)

def run(shelf, port):
    with BenchServer(port, shelf) as server:
        print(f"Artifact Bench: {server.origin}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

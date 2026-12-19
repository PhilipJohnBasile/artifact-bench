from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import hmac
import json
import os
import re
from urllib.parse import parse_qs, urlencode, urlsplit
from .store import Invalid, Missing, MAX_CONTENT
from .capture import capture
from .exports import EXT, MARKDOWN, build_export

BASE_CSP = "default-src 'none'; style-src 'self'; script-src 'self'; frame-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
PREVIEW_CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
               "style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; "
               "worker-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
KINDS = {"html": "Interactive HTML", "markdown": "Markdown", "text": "Plain text"}
def sample_source():
    return files("artifact_bench").joinpath("assets", "sample.html").read_text(encoding="utf-8")

def h(value):
    return escape(str(value), quote=True)

def page(title, body):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{h(title)} · Artifact Bench</title><link rel="stylesheet" href="/style.css"><script defer src="/import.js"></script></head>
    <body><header class="top"><a class="brand" href="/"><span aria-hidden="true">▤</span> Artifact Bench</a>
    <a href="/new" class="button accent">New artifact</a></header><main>{body}</main>
    <footer>ARTIFACT BENCH <span>Local workspace · SQLite</span></footer></body></html>"""

def gallery(result, *, capture_source="", capture_error=""):
    items, total = result["items"], result["total"]
    query, kind, current, pages = (result[k] for k in ("query","kind","page","pages"))
    cards = "".join(f"""<a class="card" href="/a/{r['slug']}"><small>{h(KINDS[r['kind']])}</small>
       <h2>{h(r['title'])}</h2><span class="slug">{r['slug']}</span>
       <div class="meta"><span>Version {r['active']}</span><span>{r['open_notes']} open notes</span></div></a>""" for r in items)
    if not cards and (query or kind):
        cards = '<section class="empty"><h2>No matching artifacts</h2><p>Try another title or format.</p><a class="button" href="/">Clear filters</a></section>'
    elif not cards:
        cards = """<section class="empty first-run"><h2>Start with a sample or bring your own</h2>
        <p>Try a working checklist before adding anything to your library.</p>
        <div class="controls"><a class="button accent" href="/new?sample=1">Try the sample</a>
        </div></section>"""
    options = "".join(f'<option value="{k}"{" selected" if k == kind else ""}>{label}</option>' for k,label in KINDS.items())
    filters = "" if not (total or query or kind) else f"""<form class="filters" role="search" method="get" action="/">
    <label>Search artifacts<input name="q" type="search" maxlength="120" value="{h(query)}" placeholder="Search by title or ID"></label>
    <div><label for="gallery-format">Format</label><select id="gallery-format" name="kind"><option value="">All formats</option>{options}</select></div>
    <button>Search</button></form>"""
    def link(label, number):
        target=h("/?" + urlencode({"q":query,"kind":kind,"page":number}))
        return f'<a class="button" href="{target}">{label}</a>'
    pagination = "" if pages <= 1 else ('<nav class="controls pager" aria-label="Artifact pages">' +
        (link("Previous",current-1) if current > 1 else "") + f'<span>Page {current} of {pages}</span>' +
        (link("Next",current+1) if current < pages else "") + "</nav>")
    notice = f'<p class="form-error" role="alert">{h(capture_error)}</p>' if capture_error else ""
    quick = f"""<form id="quick-capture" action="/capture" method="post">{notice}
        <label for="quick-source">Paste from any AI chat</label>
        <textarea id="quick-source" name="content" rows="2" spellcheck="false" required
        placeholder="Paste an AI reply or HTML source here.">\n{h(capture_source)}</textarea>
        <input type="hidden" name="filename">
        <div id="quick-file-tools" hidden><label for="quick-file">Or drop a file here / choose a file</label>
        <input type="file" id="quick-file" accept=".html,.htm,.md,.markdown,.txt"></div>
        <p id="quick-status" role="status">Opens an unsaved draft. HTML never runs on paste.</p>
        <button type="submit" class="accent">Open draft</button></form>"""
    count = "1 artifact" if total == 1 else f"{total} artifacts"
    return page("Library", f"""<section class="hero"><p class="eyebrow">PRIVATE WORKSPACE</p>
        <h1>A place for what your agents make.</h1><p>Bring in AI-generated pages and documents, try them out, and keep their versions and notes together.</p>
        {quick}</section><div class="section-title"><h2>Your artifacts</h2><span>{count}</span></div>{filters}
        <section class="grid">{cards}</section>{pagination}""")

def editor(item=None, *, draft=None, error=None, sample=False, revise_slug=None, quick=False):
    revise_slug = revise_slug or (item["slug"] if item else None)
    title = item["title"] if item else "Launch readiness" if sample else ""
    slug = item["slug"] if item else ""
    kind = item["version"]["kind"] if item else "html"
    source = item["version"]["content"] if item else sample_source() if sample else ""
    if draft is not None:
        title, slug, kind, source = (draft[k] for k in ("title","slug","kind","content"))
    if kind not in KINDS:
        kind = "markdown"
    options = "".join(f'<option value="{k}"{" selected" if k == kind else ""}>{label}</option>' for k,label in KINDS.items())
    heading = "Publish a revision" if revise_slug else "Review draft" if quick else "New artifact"
    button = "Publish version" if revise_slug else "Save artifact"
    action = "/revise/" + revise_slug if revise_slug else "/publish"
    issue = f'<div class="form-error" role="alert"><strong>Couldn’t save yet.</strong> {h(error)}</div>' if error else ""
    notice = '<p class="hint">Sample loaded. Try the preview first; save only if you want to keep it.</p>' if sample else ""
    id_field = "" if revise_slug else f"""<details{' open' if error else ''}><summary>Choose an artifact ID (optional)</summary>
      <label>Artifact ID<input name="slug" value="{h(slug)}" maxlength="60"
      pattern="[a-z0-9]+(?:-[a-z0-9]+)*" placeholder="project-dashboard"></label>
      <p class="hint">Leave blank to use your title.</p></details>"""
    preview = ""
    quick_save = '<div class="controls"><button class="accent" form="artifact-editor">Save artifact</button></div>' if quick else ""
    if quick:
        if kind == "html":
            view = """<p class="hint" id="draft-trust">Only run code from a source you trust. Nothing is saved automatically.</p>
              <button id="run-draft" form="artifact-editor" formnovalidate
                formaction="/draft-preview" formtarget="draft-preview">Run draft preview</button>
              <iframe id="draft-frame" hidden name="draft-preview" title="Unsaved HTML preview"
                sandbox="allow-scripts" referrerpolicy="no-referrer"></iframe>"""
        elif kind == "markdown":
            view = f'<article class="markdown">{MARKDOWN.render(source)}</article>'
        else:
            view = f'<pre class="source">{h(source)}</pre>'
        preview = f'<section class="panel preview draft-preview"><div class="panel-head"><h2>Unsaved preview</h2><small>{h(KINDS[kind])}</small></div>{view}</section>'
    return page(heading, f"""<p class="eyebrow"><a href="/">LIBRARY</a> / PUBLISH</p><h1>{heading}</h1>
      <p>Bring a file from any AI app, or paste the source. It stays in this workspace.</p>{notice}
      {quick_save}{preview}
      <form id="artifact-editor" class="panel editor" action="{h(action)}" method="post">{issue}
      {'<input type="hidden" name="quick" value="1">' if quick else ''}
      <section class="import-tools" aria-label="Import from any AI app"{" hidden" if quick else ""}>
      <div id="import-drop" class="drop-zone"><strong>Drop a file here</strong><p>HTML, Markdown, or plain text up to 1 MB.</p>
      <label>Import a file<input id="artifact-file" type="file" accept=".html,.htm,.md,.markdown,.txt"></label></div>
      <details><summary>Prompt for any AI app</summary><p>Copy this into your AI app, then import its file or paste the source below.</p>
      <textarea id="artifact-prompt" rows="4" readonly aria-label="Universal artifact prompt">Create the artifact I describe as a single self-contained HTML file. Include any CSS and JavaScript inline. Use no external scripts, network requests, API keys, or fonts. Return the file or just its HTML source. My artifact: [describe what you want]</textarea>
      <button id="copy-prompt" type="button">Copy prompt</button></details>
      <p id="import-status" role="status" aria-live="polite"></p></section>
      <div class="form-fields"><label>Title<input name="title" value="{h(title)}" required maxlength="120"></label>
      <div><label for="artifact-kind">Format</label><select id="artifact-kind" name="kind">{options}</select></div></div>
      {id_field}<label>Source<textarea name="content" required rows="14" spellcheck="false" placeholder="Paste your source here.">\n{h(source)}</textarea></label>
      <div class="controls"{" hidden" if quick else ""}><button class="accent"{" hidden" if quick else ""}>{button}</button><button id="unwrap-source" type="button"{" hidden" if quick else ""}>Remove outer code fence</button></div>
      </form>""")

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
    elif v["kind"] == "markdown":
        view = f'<article class="markdown">{MARKDOWN.render(v["content"])}</article>'
    else:
        view = f'<pre class="source">{h(v["content"])}</pre>'
    formats = [("source", f"Original (.{EXT[v['kind']]})"),
               ("web-zip", "Website ZIP")]
    if v["kind"] != "html":
        formats.extend([("html", "Standalone HTML"), ("docx", "Editable Word (.docx)")])
    links = "".join(f'<a href="/export/{slug}/{n}?format={kind}">{h(label)}</a>'
                    for kind,label in formats)
    warning = ("Exported HTML runs outside the Bench sandbox. Share only trusted content."
               if v["kind"] == "html" else "Choose HTML for the web or Word for editable documents.")
    export_menu = f"""<details class="export-menu"><summary class="button">Export</summary>
        <div class="panel"><p>Version {n} only. Notes and history stay here.</p>{links}
        <small>{warning} Exporting never publishes anything.</small></div></details>"""
    restore = "" if current else f'<form action="/activate/{slug}/{n}" method="post"><button name="confirm" value="activate">Make active</button></form>'
    review = "".join(f"""<article class="note"><small>{h(x['anchor'])} · {"Resolved" if x['resolved'] else "Open"}</small>
        <p>{h(x['body'])}</p><form action="/resolve/{slug}/{n}/{x['id']}" method="post">
        <input name="resolved" type="hidden" value="{0 if x['resolved'] else 1}"><button>{"Reopen" if x['resolved'] else "Resolve"}</button></form></article>"""
        for x in notes) or '<p class="hint">No notes on this version yet.</p>'
    return page(data["title"], f"""<p class="eyebrow"><a href="/">LIBRARY</a> / {h(slug)} / V{n}</p>
      <h1>{h(data['title'])}</h1><div class="controls"><a class="button" href="/edit/{slug}/{n}">Revise source</a>
      {export_menu}{restore}</div>
      <div class="workspace"><section class="panel preview"><div class="panel-head"><h2>Preview</h2>
      <small>{h(KINDS[v['kind']])}</small></div>{view}</section>
      <aside><section class="panel history"><h2>Versions</h2><nav aria-label="Versions">{versions}</nav></section>
      <section class="panel feedback"><h2>Review notes</h2>{review}
      <form action="/note/{slug}/{n}" method="post"><label>Section or element<input name="anchor" required maxlength="160"
      placeholder="e.g. Revenue chart"></label><label>Feedback<textarea name="body" required maxlength="4000" rows="3"></textarea></label>
      <button class="accent">Add note</button></form></section></aside></div>""")

class BenchServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, port, shelf, api_token=None):
        if api_token is not None and not valid_token(api_token):
            raise Invalid("ARTIFACT_BENCH_TOKEN must be 32 to 256 URL-safe characters.")
        self.api_token = api_token
        super().__init__(("127.0.0.1", port), BenchHandler)
        self.shelf = shelf
        self.host_header = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host_header}"

class BenchHandler(BaseHTTPRequestHandler):
    def send(self, text, status=200, kind="text/html; charset=utf-8", csp=BASE_CSP, filename=None):
        data = text if isinstance(text, bytes) else text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Security-Policy", csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer" if csp == PREVIEW_CSP else "same-origin")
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

    def api_response(self, value, status=200):
        self.send(json.dumps(value, ensure_ascii=False), status, "application/json; charset=utf-8")

    def api(self, method):
        try:
            self.guard()
            if self.headers.get("Origin") is not None or self.headers.get("Sec-Fetch-Site") is not None:
                return self.api_response({"error": "Use the API from a local tool, not a browser page."}, 403)
            path = urlsplit(self.path).path
            if path == "/api/v1/openapi.json" and method == "GET":
                spec = json.loads(files("artifact_bench").joinpath("assets", "openapi.json").read_text())
                spec["servers"] = [{"url": self.server.origin}]
                return self.api_response(spec)
            if self.server.api_token is None:
                return self.api_response({"error": "REST publishing is disabled. Set ARTIFACT_BENCH_TOKEN."}, 503)
            supplied = self.headers.get_all("Authorization") or []
            expected = f"Bearer {self.server.api_token}"
            if len(supplied) != 1 or not supplied[0].isascii() or not hmac.compare_digest(supplied[0], expected):
                return self.api_response({"error": "A valid API token is required."}, 401)
            shelf = self.server.shelf
            if path == "/api/v1/artifacts" and method == "GET":
                return self.api_response({"artifacts": shelf.list()})
            if path == "/api/v1/artifacts" and method == "POST":
                if self.headers.get_content_type() != "application/json":
                    return self.api_response({"error": "Send application/json."}, 415)
                raw = self.read_body(max_size=MAX_CONTENT * 6 + 4096)
                data = json.loads(raw.decode("utf-8"))
                if not isinstance(data, dict) or set(data) - {"title", "kind", "content", "slug"}:
                    raise Invalid("Send title, kind, content, and optionally slug.")
                if not isinstance(data.get("kind"), str):
                    raise Invalid("Choose HTML, Markdown, or text.")
                result = shelf.publish(data.get("title"), data["kind"], data.get("content"), data.get("slug"))
                result["url"] = f"{self.server.origin}/a/{result['slug']}/{result['version']}"
                return self.api_response(result, 201)
            m = re.fullmatch(r"/api/v1/artifacts/([a-z0-9-]{1,60})(?:/versions/([0-9]{1,9}))?", path)
            if m and method == "GET":
                slug, number = m.groups()
                return self.api_response(shelf.get(slug, int(number) if number else None))
            return self.api_response({"error": "Endpoint not found."}, 404)
        except PermissionError as exc:
            return self.api_response({"error": str(exc)}, 403)
        except Missing as exc:
            return self.api_response({"error": str(exc)}, 404)
        except (Invalid, ValueError, RecursionError) as exc:
            return self.api_response({"error": str(exc)}, 400)

    def read_body(self, max_size):
        if self.headers.get("Transfer-Encoding") is not None:
            raise Invalid("Transfer encoding is unsupported.")
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0]) > 8:
            raise Invalid("Invalid request length.")
        length = int(lengths[0])
        if not 0 < length <= max_size:
            raise Invalid("Request exceeds the content limit.")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise Invalid("Incomplete request body.")
        return raw

    def do_GET(self):
        if self.path.startswith("/api/v1/"):
            return self.api("GET")
        try:
            self.guard()
            url = urlsplit(self.path)
            path = url.path
            shelf = self.server.shelf
            if path == "/style.css":
                return self.send(files("artifact_bench").joinpath("assets", "bench.css").read_text(encoding="utf-8"),
                                 kind="text/css; charset=utf-8")
            if path == "/import.js":
                return self.send(files("artifact_bench").joinpath("assets", "import.js").read_text(encoding="utf-8"),
                                 kind="text/javascript; charset=utf-8")
            if path in {"/","/new"}:
                fields = parse_qs(url.query, max_num_fields=12)
                if path == "/new":
                    is_sample = fields.get("sample") == ["1"]
                    return self.send(editor(sample=is_sample, quick=is_sample))
                raw_page = fields.get("page", ["1"])[0]
                current = int(raw_page) if re.fullmatch(r"[0-9]{1,6}", raw_page) else 1
                return self.send(gallery(shelf.browse(query=fields.get("q",[""])[0],
                                                      kind=fields.get("kind",[""])[0], page=current)))
            m = re.fullmatch(r"/(a|edit|preview|download|export)/([a-z0-9-]{1,60})(?:/([0-9]{1,9}))?", path)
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
            if action in ("download", "export"):
                fields = parse_qs(url.query, max_num_fields=4, keep_blank_values=True)
                format = fields.get("format", ["source"])
                if len(format) != 1:
                    raise Invalid("Choose one export format.")
                name, kind, payload = build_export(data, "source" if action == "download" else format[0])
                return self.send(payload, kind=kind, filename=name)
            return self.send(document(data, shelf.notes(slug, v["number"]), url.query == "run=1"))
        except (Missing, Invalid, ValueError, PermissionError) as exc:
            self.error(exc)

    def do_POST(self):
        if self.path.startswith("/api/v1/"):
            return self.api("POST")
        try:
            self.guard(write=True)
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise Invalid("Use the workbench form to submit changes.")
            raw = self.read_body(max_size=MAX_CONTENT * 6 + 4096)
            fields = parse_qs(raw.decode("ascii"), encoding="utf-8", errors="strict", max_num_fields=8)
            def get(name):
                return fields.get(name, [""])[0]
            shelf = self.server.shelf
            if self.path == "/capture":
                source = get("content")
                try:
                    draft = capture(source, filename=get("filename"))
                except Invalid as exc:
                    return self.send(gallery(shelf.browse(), capture_source=source, capture_error=str(exc)), 400)
                return self.send(editor(draft=draft, quick=True))
            if self.path == "/draft-preview":
                if get("kind") != "html":
                    raise Invalid("Run draft preview is only available for HTML.")
                source = get("content")
                if not source.strip() or len(source.encode("utf-8")) > MAX_CONTENT:
                    raise Invalid("Preview needs nonempty HTML under 1 MB.")
                return self.send(source, csp=PREVIEW_CSP)
            revision = re.fullmatch(r"/revise/([a-z0-9-]{1,60})", self.path)
            if self.path == "/publish" or revision:
                draft = {k:get(k) for k in ("title","kind","content","slug")}
                slug = revision[1] if revision else draft["slug"] or None
                if revision:
                    shelf.get(slug)
                try:
                    rec = shelf.publish(draft["title"], draft["kind"], draft["content"], slug,
                                        new_only=revision is None,
                                        unique_id=revision is None and get("quick") == "1")
                except (Invalid, UnicodeError) as exc:
                    return self.send(editor(draft=draft, error=str(exc), revise_slug=slug if revision else None, quick=get("quick") == "1" and not revision), 400)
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

def valid_token(token):
    return isinstance(token, str) and bool(re.fullmatch(r"[A-Za-z0-9._~-]{32,256}", token))

def run(shelf, port, *, open_browser=False):
    with BenchServer(port, shelf, api_token=os.environ.get("ARTIFACT_BENCH_TOKEN") or None) as server:
        print(f"Artifact Bench: {server.origin}", flush=True)
        if open_browser:
            import webbrowser
            from threading import Thread
            Thread(target=webbrowser.open, args=(server.origin,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

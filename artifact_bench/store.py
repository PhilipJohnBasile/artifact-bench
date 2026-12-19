from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3
import hashlib
import json
from uuid import uuid4

MAX_CONTENT = 1_000_000
MAX_REMOTE_DAILY = 200
KINDS = {"html", "markdown", "text"}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

class Invalid(ValueError):
    pass

class Missing(LookupError):
    pass

class QuotaReached(RuntimeError):
    pass

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def clean(value, label, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise Invalid(f"{label} must contain 1 to {limit} characters.")
    return value.strip()

class Shelf:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("ARTIFACT_BENCH_DB") or
                         Path.home() / ".artifact-bench" / "bench.sqlite3").expanduser().resolve()
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS artifacts (
                    slug TEXT PRIMARY KEY, title TEXT NOT NULL, active INTEGER NOT NULL,
                    updated TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS versions (
                    slug TEXT NOT NULL REFERENCES artifacts(slug), number INTEGER NOT NULL,
                    kind TEXT NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL,
                    PRIMARY KEY (slug, number)
                );
                CREATE TABLE IF NOT EXISTS remote_receipts (
                    request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
                    slug TEXT NOT NULL REFERENCES artifacts(slug), title TEXT NOT NULL, created TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS remote_receipts_created ON remote_receipts(created);
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY, slug TEXT NOT NULL, version INTEGER NOT NULL,
                    anchor TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL,
                    resolved INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (slug, version) REFERENCES versions(slug, number)
                );
                -- Gallery counts only unresolved notes and filters by artifact.
                CREATE INDEX IF NOT EXISTS notes_open_by_artifact
                    ON notes(slug) WHERE resolved=0;
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def validate_artifact(title, kind, content):
        title = clean(title, "Title", 120)
        if not isinstance(kind, str) or kind not in KINDS:
            raise Invalid("Choose HTML, Markdown, or text.")
        if not isinstance(content, str) or not content.strip() or len(content.encode("utf-8")) > MAX_CONTENT:
            raise Invalid("Content must be nonempty and at most 1 MB as UTF-8.")
        return title

    def publish(self, title, kind, content, slug=None, *, new_only=False, unique_id=False):
        title = self.validate_artifact(title, kind, content)
        if slug is None and unique_id:
            stem = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:43].rstrip("-") or "artifact"
            slug = f"{stem}-{uuid4().hex[:16]}"
        if slug is None:
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].rstrip("-")
        if not isinstance(slug, str) or len(slug) > 60 or not SLUG.fullmatch(slug):
            raise Invalid("Use a slug with lowercase letters, numbers, and hyphens.")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            n = db.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM versions WHERE slug=?", (slug,)).fetchone()[0]
            if new_only and n > 1:
                raise Invalid("That artifact ID is already in use. Choose a different ID, or open the existing artifact and select Revise source.")
            db.execute("""INSERT INTO artifacts VALUES (?, ?, ?, ?)
                       ON CONFLICT(slug) DO UPDATE SET title=excluded.title,
                       active=excluded.active, updated=excluded.updated""", (slug, title, n, now()))
            db.execute("INSERT INTO versions VALUES (?, ?, ?, ?, ?)", (slug, n, kind, content, now()))
        return {"slug": slug, "title": title, "version": n}

    def publish_remote(self, title, kind, content, request_id):
        """Create only. Remote clients cannot choose or replace an artifact ID."""
        title = self.validate_artifact(title, kind, content)
        if not isinstance(request_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{8,120}", request_id):
            raise Invalid("Use a unique request_id of 8 to 120 letters, numbers, hyphens, or underscores.")
        encoded = json.dumps([title, kind, content], ensure_ascii=False).encode("utf-8")
        fingerprint = hashlib.sha256(encoded).hexdigest()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            r = db.execute("SELECT * FROM remote_receipts WHERE request_id=?", (request_id,)).fetchone()
            if r:
                if r["fingerprint"] != fingerprint:
                    raise Invalid("This request_id was already used with different content.")
                return {"slug": r["slug"], "title": r["title"], "version": 1, "replayed": True}
            stem = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:35].rstrip("-") or "artifact"
            stamp = now()
            utc_day = stamp[:10]
            existing = db.execute("SELECT COUNT(*) FROM remote_receipts WHERE created>=?",
                                  (utc_day + "T00:00:00",)).fetchone()[0]
            if existing >= MAX_REMOTE_DAILY:
                raise QuotaReached("The gateway reached its daily artifact limit. Retry after midnight UTC.")
            slug = f"{stem}-{uuid4().hex[:16]}"
            db.execute("INSERT INTO artifacts VALUES (?, ?, ?, ?)", (slug, title, 1, stamp))
            db.execute("INSERT INTO versions VALUES (?, ?, ?, ?, ?)", (slug, 1, kind, content, stamp))
            db.execute("INSERT INTO remote_receipts VALUES (?, ?, ?, ?, ?)", (request_id, fingerprint, slug, title, stamp))
        return {"slug": slug, "title": title, "version": 1, "replayed": False}

    def list(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("""
                SELECT a.*, v.kind,
                (SELECT COUNT(*) FROM notes n WHERE n.slug=a.slug AND n.resolved=0) AS open_notes
                FROM artifacts a JOIN versions v ON v.slug=a.slug AND v.number=a.active
                ORDER BY a.updated DESC, a.slug
            """)]

    def browse(self, query="", kind="", page=1, size=24):
        """Bounded gallery view without changing the existing CLI/MCP list contract."""
        query = query.strip()[:120]
        kind = kind if kind in KINDS else ""
        page = max(1, page)
        clauses, args = [], []
        if query:
            clauses.append("(instr(lower(a.title), lower(?)) > 0 OR instr(a.slug, lower(?)) > 0)")
            args.extend([query, query])
        if kind:
            clauses.append("v.kind=?")
            args.append(kind)
        source = "FROM artifacts a JOIN versions v ON v.slug=a.slug AND v.number=a.active"
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.db() as db:
            db.execute("BEGIN")
            total = db.execute(f"SELECT COUNT(*) {source}{where}", args).fetchone()[0]
            pages = max(1, (total + size - 1) // size)
            page = min(page, pages)
            records = [dict(r) for r in db.execute(f"""
                SELECT a.*, v.kind,
                  (SELECT COUNT(*) FROM notes n WHERE n.slug=a.slug AND n.resolved=0) AS open_notes
                {source}{where} ORDER BY a.updated DESC, a.slug LIMIT ? OFFSET ?
                """, [*args, size, (page-1)*size])]
        return {"items":records, "total":total, "query":query, "kind":kind, "page":page, "pages":pages}

    def get(self, slug, version=None):
        with self.db() as db:
            a = db.execute("SELECT * FROM artifacts WHERE slug=?", (slug,)).fetchone()
            if not a:
                raise Missing("Artifact not found.")
            use = a["active"] if version is None else version
            v = db.execute("SELECT * FROM versions WHERE slug=? AND number=?", (slug, use)).fetchone()
            if not v:
                raise Missing("Version not found.")
            history = db.execute("SELECT number, kind, created FROM versions WHERE slug=? ORDER BY number DESC",
                                 (slug,)).fetchall()
            return {**dict(a), "version": dict(v), "history": [dict(r) for r in history]}

    def activate(self, slug, version):
        with self.db() as db:
            if not db.execute("SELECT 1 FROM versions WHERE slug=? AND number=?", (slug, version)).fetchone():
                raise Missing("Version not found.")
            db.execute("UPDATE artifacts SET active=?, updated=? WHERE slug=?", (version, now(), slug))

    def notes(self, slug, version=None):
        with self.db() as db:
            exists = db.execute("SELECT 1 FROM artifacts WHERE slug=?", (slug,)).fetchone()
            if not exists:
                raise Missing("Artifact not found.")
            if version is None:
                rows = db.execute("SELECT * FROM notes WHERE slug=? ORDER BY id", (slug,))
            else:
                if not db.execute("SELECT 1 FROM versions WHERE slug=? AND number=?", (slug, version)).fetchone():
                    raise Missing("Version not found.")
                rows = db.execute("SELECT * FROM notes WHERE slug=? AND version=? ORDER BY id", (slug, version))
            return [dict(r) for r in rows]

    def note(self, slug, version, anchor, body):
        body = clean(body, "Feedback", 4000)
        anchor = clean(anchor, "Section", 160)
        self.get(slug, version)
        with self.db() as db:
            return db.execute("INSERT INTO notes (slug, version, anchor, body, created) VALUES (?, ?, ?, ?, ?)",
                              (slug, version, anchor, body, now())).lastrowid

    def resolve(self, slug, note_id, resolved=True):
        with self.db() as db:
            cur = db.execute("UPDATE notes SET resolved=? WHERE slug=? AND id=?", (int(resolved), slug, note_id))
            if not cur.rowcount:
                raise Missing("Feedback not found.")

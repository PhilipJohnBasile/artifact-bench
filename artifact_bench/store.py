from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3

MAX_CONTENT = 1_000_000
KINDS = {"html", "markdown", "text"}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

class Invalid(ValueError):
    pass

class Missing(LookupError):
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
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY, slug TEXT NOT NULL, version INTEGER NOT NULL,
                    anchor TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL,
                    resolved INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (slug, version) REFERENCES versions(slug, number)
                );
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

    def publish(self, title, kind, content, slug=None):
        title = clean(title, "Title", 120)
        if kind not in KINDS:
            raise Invalid("Choose HTML, Markdown, or text.")
        if not isinstance(content, str) or not content.strip() or len(content.encode("utf-8")) > MAX_CONTENT:
            raise Invalid("Content must be nonempty and at most 1 MB as UTF-8.")
        if slug is None:
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].rstrip("-")
        if not isinstance(slug, str) or len(slug) > 60 or not SLUG.fullmatch(slug):
            raise Invalid("Use a slug with lowercase letters, numbers, and hyphens.")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            n = db.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM versions WHERE slug=?", (slug,)).fetchone()[0]
            db.execute("""INSERT INTO artifacts VALUES (?, ?, ?, ?)
                       ON CONFLICT(slug) DO UPDATE SET title=excluded.title,
                       active=excluded.active, updated=excluded.updated""", (slug, title, n, now()))
            db.execute("INSERT INTO versions VALUES (?, ?, ?, ?, ?)", (slug, n, kind, content, now()))
        return {"slug": slug, "title": title, "version": n}

    def list(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("""
                SELECT a.*, v.kind,
                (SELECT COUNT(*) FROM notes n WHERE n.slug=a.slug AND n.resolved=0) AS open_notes
                FROM artifacts a JOIN versions v ON v.slug=a.slug AND v.number=a.active
                ORDER BY a.updated DESC, a.slug
            """)]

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
        self.get(slug, version)
        with self.db() as db:
            return [dict(r) for r in db.execute(
                "SELECT * FROM notes WHERE slug=? AND (? IS NULL OR version=?) ORDER BY id",
                (slug, version, version))]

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

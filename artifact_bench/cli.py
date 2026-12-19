import argparse
import json
from pathlib import Path
from .store import Shelf, Invalid, Missing, MAX_CONTENT

def main():
    parser = argparse.ArgumentParser(prog="artifact-bench")
    parser.add_argument("--db", help="SQLite file (or set ARTIFACT_BENCH_DB)")
    sub = parser.add_subparsers(dest="action", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--port", type=int, default=8765)
    push = sub.add_parser("publish")
    push.add_argument("file", type=Path)
    push.add_argument("--title")
    push.add_argument("--slug", help="Publish the next version to this artifact")
    push.add_argument("--kind", choices=["html", "markdown", "text"])
    sub.add_parser("list")
    notes = sub.add_parser("notes")
    notes.add_argument("slug")
    notes.add_argument("--version", type=int)
    args = parser.parse_args()
    try:
        shelf = Shelf(args.db)
        if args.action == "serve":
            from .web import run
            run(shelf, args.port)
        elif args.action == "publish":
            if args.file.stat().st_size > MAX_CONTENT:
                raise Invalid("File must be at most 1 MB.")
            kind = args.kind or {".html": "html", ".htm": "html", ".md": "markdown",
                                 ".markdown": "markdown"}.get(args.file.suffix.lower(), "text")
            print(json.dumps(shelf.publish(args.title or args.file.stem, kind,
                                          args.file.read_text(encoding="utf-8"), args.slug), ensure_ascii=False))
        elif args.action == "list":
            print(json.dumps(shelf.list(), indent=2, ensure_ascii=False))
        else:
            print(json.dumps(shelf.notes(args.slug, args.version), indent=2, ensure_ascii=False))
    except (Invalid, Missing, OSError) as exc:
        parser.exit(1, f"artifact-bench: {exc}\n")

if __name__ == "__main__":
    main()

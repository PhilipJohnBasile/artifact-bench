import argparse
import json
import sys
from pathlib import Path
from .store import Shelf, Invalid, Missing, MAX_CONTENT
from .exports import EXPORT_FORMATS, build_export
from .engines import ENGINES, generate, safe_source

def main():
    parser = argparse.ArgumentParser(prog="artifact-bench")
    parser.add_argument("--db", help="SQLite file (or set ARTIFACT_BENCH_DB)")
    sub = parser.add_subparsers(dest="action", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--open", action="store_true", help="Open the local gallery in your browser")
    push = sub.add_parser("publish")
    push.add_argument("file", help="Path to a file, or - to read UTF-8 source from stdin")
    push.add_argument("--title")
    push.add_argument("--slug", help="Publish the next version to this artifact")
    push.add_argument("--kind", choices=["html", "markdown", "text"])
    gen = sub.add_parser("generate", help="Generate through a local or remote model API and publish the result")
    gen.add_argument("--engine", required=True, choices=ENGINES)
    gen.add_argument("--base-url", required=True)
    gen.add_argument("--model", required=True)
    gen.add_argument("--title", required=True)
    gen.add_argument("--kind", default="html", choices=["html", "markdown", "text"])
    gen.add_argument("--slug")
    prompt = gen.add_mutually_exclusive_group(required=True)
    prompt.add_argument("--prompt")
    prompt.add_argument("--prompt-file", type=Path)
    gen.add_argument("--key-env", help="Name of an environment variable containing the API credential")
    gen.add_argument("--max-tokens", type=int, default=4096)
    gen.add_argument("--chat-token-field", choices=["max_tokens", "max_completion_tokens"], default="max_tokens")
    gen.add_argument("--timeout", type=int, default=120)
    export = sub.add_parser("export", help="Export one saved version without publishing it")
    export.add_argument("slug")
    export.add_argument("--version", type=int)
    export.add_argument("--format", choices=EXPORT_FORMATS, default="source")
    export.add_argument("--output", type=Path, required=True, help="New output file (never overwrites)")
    sub.add_parser("list")
    notes = sub.add_parser("notes")
    notes.add_argument("slug")
    notes.add_argument("--version", type=int)
    args = parser.parse_args()
    try:
        shelf = Shelf(args.db)
        if args.action == "serve":
            from .web import run
            run(shelf, args.port, open_browser=args.open)
        elif args.action == "publish":
            if args.file == "-":
                if not args.title or not args.kind:
                    raise Invalid("When reading from stdin, supply --title and --kind.")
                source = sys.stdin.buffer.read(MAX_CONTENT + 1)
                if len(source) > MAX_CONTENT:
                    raise Invalid("Standard input must be at most 1 MB.")
                title, kind, body = args.title, args.kind, safe_source(source.decode("utf-8"), args.kind)
            else:
                path = Path(args.file)
                if path.stat().st_size > MAX_CONTENT:
                    raise Invalid("File must be at most 1 MB.")
                kind = args.kind or {".html": "html", ".htm": "html", ".md": "markdown",
                                     ".markdown": "markdown"}.get(path.suffix.lower(), "text")
                title, body = args.title or path.stem, path.read_text(encoding="utf-8")
            print(json.dumps(shelf.publish(title, kind, body, args.slug), ensure_ascii=False))
        elif args.action == "generate":
            if args.prompt_file and args.prompt_file.stat().st_size > 128_000:
                raise Invalid("Prompt file exceeds the 32,000-character limit.")
            prompt = args.prompt if args.prompt is not None else args.prompt_file.read_text(encoding="utf-8")
            body = generate(args.engine, args.base_url, args.model, args.kind, prompt,
                            args.max_tokens, args.timeout, args.key_env, args.chat_token_field)
            print(json.dumps(shelf.publish(args.title, args.kind, body, args.slug), ensure_ascii=False))
        elif args.action == "export":
            _, _, payload = build_export(shelf.get(args.slug, args.version), args.format)
            with args.output.open("xb") as output:
                output.write(payload)
            print(args.output)
        elif args.action == "list":
            print(json.dumps(shelf.list(), indent=2, ensure_ascii=False))
        else:
            print(json.dumps(shelf.notes(args.slug, args.version), indent=2, ensure_ascii=False))
    except (ValueError, Missing, OSError) as exc:
        parser.exit(1, f"artifact-bench: {exc}\n")

if __name__ == "__main__":
    main()

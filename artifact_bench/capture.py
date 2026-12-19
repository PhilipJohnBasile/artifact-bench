"""Turn a copied chat reply into a draft without changing the shelf."""
from html import unescape
import re

from .store import Invalid, MAX_CONTENT

LANGS = {"html": "html", "htm": "html", "md": "markdown",
         "markdown": "markdown", "text": "text", "txt": "text", "plaintext": "text"}
OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*([^\s`~]*)[^\n]*$")
HTML_START = re.compile(r"^\s*(?:<!doctype\s+html\b|<(?:html|head|body|title|main|article|section|div|h[1-6]|canvas|svg|table|style|script|p)(?=[\s>/]))", re.I)


def blocks(source):
    active = None
    result = []
    for i, line in enumerate(source.split("\n")):
        if active is not None:
            start, marker, language, close = active
            if close.fullmatch(line):
                result.append((start, i, language))
                active = None
        elif match := OPEN.fullmatch(line):
            marker, language = match.groups()
            active = (i, marker, language.lower(),
                      re.compile(r" {0,3}" + re.escape(marker[0]) + "{" + str(len(marker)) + r",}[ \t]*"))
    return result, active is not None


def capture(source, *, filename=""):
    if not source.strip() or len(source.encode("utf-8")) > MAX_CONTENT:
        raise Invalid("Paste between 1 character and 1 MB of source.")
    if filename:
        stem, sep, ext = filename.rpartition(".")
        kind = LANGS.get(ext.lower()) if sep else None
        if kind is None:
            raise Invalid("Choose an HTML, Markdown, or text file.")
        return {"title": " ".join(stem.split())[:120] or "Imported draft",
                "kind": kind, "content": source, "slug": ""}
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    text = source.strip().lstrip("\ufeff")
    if HTML_START.match(text):
        body, kind = source, "html"
    else:
        fenced, incomplete = blocks(text)
        body, kind = source, "markdown"
        if len(fenced) == 1 and not incomplete:
            start, end, language = fenced[0]
            lines = text.split("\n")
            snippet = "\n".join(lines[start+1:end])
            # Do not silently discard an explanation around Markdown or text.
            if snippet.strip() and (LANGS.get(language) == "html" or
                                    (start == 0 and end == len(lines)-1 and language in LANGS)):
                body, kind = snippet, LANGS[language]
    if kind == "html":
        title = re.search(r"<title\b[^>]*>([^<]{1,500})</title\s*>", body, re.I)
        if title is None:
            title = re.search(r"<h1\b[^>]*>([^<]{1,500})</h1\s*>", body, re.I)
        candidate = unescape(title[1]) if title else ""
    else:
        title = re.match(r"\s*#{1,6}[ \t]+([^\n]+)", body)
        candidate = title[1].strip().rstrip("#").strip() if title else ""
    return {"title": " ".join(candidate.split())[:120] or
            {"html": "Interactive draft", "markdown": "Markdown draft", "text": "Text draft"}[kind],
            "kind": kind, "content": body, "slug": ""}

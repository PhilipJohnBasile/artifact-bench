"""Generate portable, version-specific files without publishing or uploading."""
from html import escape
from io import BytesIO
import re
from zipfile import ZipFile, ZIP_DEFLATED

from markdown_it import MarkdownIt

from .store import Invalid

MARKDOWN = MarkdownIt("js-default", {"html": False, "linkify": False}).disable("image")
EXT = {"html": "html", "markdown": "md", "text": "txt"}
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EXPORT_FORMATS = ("source", "html", "web-zip", "docx")
XML_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def web_page(title, kind, source):
    if kind == "html":
        return source
    content = MARKDOWN.render(source) if kind == "markdown" else f"<pre>{escape(source)}</pre>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>
body{{max-width:48rem;margin:3rem auto;padding:0 1rem;font:17px/1.6 system-ui,sans-serif;overflow-wrap:anywhere}}
pre{{background:#f4f4f4;padding:1rem;white-space:pre-wrap}}table{{border-collapse:collapse}}
th,td{{border:1px solid #aaa;padding:.3rem .65rem}}blockquote{{border-left:3px solid #aaa;padding-left:1rem}}
@media print{{body{{margin:0;max-width:none}}}}
</style></head><body><main>{content}</main></body></html>
"""


def word_document(title, kind, source):
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.core_properties.title = XML_INVALID.sub("\ufffd", title)
    doc.core_properties.author = ""
    doc.core_properties.last_modified_by = ""
    doc.core_properties.comments = ""
    source = XML_INVALID.sub("\ufffd", source)
    if kind == "text":
        for line in source.splitlines():
            doc.add_paragraph(line)
    else:
        paragraph = None
        table = row = cell = None
        col = 0
        level = 0
        quote_depth = 0
        lists = []
        for token in MARKDOWN.parse(source):
            name = token.type
            if name == "heading_open":
                level = int(token.tag[1:])
            elif name == "heading_close":
                level = 0
            elif name in ("bullet_list_open", "ordered_list_open"):
                start = int(token.attrGet("start") or 1)
                lists.append([name == "ordered_list_open", start])
            elif name in ("bullet_list_close", "ordered_list_close"):
                lists.pop()
            elif name == "list_item_open":
                ordered, number = lists[-1]
                prefix = f"{number}. " if ordered else "• "
                paragraph = doc.add_paragraph(prefix)
                paragraph.paragraph_format.left_indent = Pt(16 * len(lists))
                lists[-1][1] += 1
            elif name == "list_item_close":
                paragraph = None
            elif name == "blockquote_open":
                quote_depth += 1
            elif name == "blockquote_close":
                quote_depth -= 1
            elif name == "table_open":
                table = None  # Initialized when the header column count is known.
            elif name == "tr_open":
                col = 0
                row = table.add_row() if table is not None else None
            elif name in ("th_open", "td_open"):
                cell = []
            elif name in ("th_close", "td_close"):
                if row is None:
                    if col == 0:
                        headers = []
                    headers.append(cell)
                else:
                    inline(row.cells[col].paragraphs[0], cell)
                col += 1
                cell = None
            elif name == "tr_close" and row is None:
                table = doc.add_table(rows=1, cols=len(headers))
                table.style = "Table Grid"
                for i, value in enumerate(headers):
                    inline(table.rows[0].cells[i].paragraphs[0], value, header=True)
            elif name == "table_close":
                table = row = None
            elif name == "inline":
                if cell is not None:
                    cell.extend(token.children or ())
                else:
                    if paragraph is None:
                        if level:
                            paragraph = doc.add_heading(level=level)
                        else:
                            paragraph = doc.add_paragraph(style="Quote" if quote_depth else None)
                    inline(paragraph, token.children or ())
                    paragraph = None
            elif name in ("fence", "code_block"):
                run = doc.add_paragraph().add_run(token.content.rstrip("\n"))
                run.font.name = "Courier New"
            elif name == "hr":
                doc.add_paragraph("────────")
    with BytesIO() as out:
        doc.save(out)
        return out.getvalue()


def inline(paragraph, children, *, header=False):
    bold = italic = strike = False
    href = None
    for part in children:
        name = part.type
        if name in ("strong_open", "strong_close"):
            bold = name.endswith("_open")
        elif name in ("em_open", "em_close"):
            italic = name.endswith("_open")
        elif name in ("s_open", "s_close"):
            strike = name.endswith("_open")
        elif name == "link_open":
            href = part.attrGet("href")
        elif name == "link_close":
            if href:
                paragraph.add_run(f" ({href})")
            href = None
        elif name == "softbreak":
            paragraph.add_run(" ")
        elif name == "hardbreak":
            paragraph.add_run().add_break()
        elif name in ("text", "code_inline") and part.content:
            run = paragraph.add_run(part.content)
            run.bold, run.italic, run.font.strike = header or bold, italic, strike
            if name == "code_inline":
                run.font.name = "Courier New"


def build_export(data, format):
    version = data["version"]
    source, kind = version["content"], version["kind"]
    basename = f'{data["slug"]}-v{version["number"]}'
    if format == "source":
        return f"{basename}.{EXT[kind]}", "application/octet-stream", source.encode("utf-8")
    if format in ("html", "web-zip"):
        rendered = web_page(data["title"], kind, source).encode("utf-8")
        if format == "html":
            return f"{basename}.html", "text/html; charset=utf-8", rendered
        with BytesIO() as out:
            with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr("index.html", rendered)
                archive.writestr(".nojekyll", "")
            return f"{basename}-site.zip", "application/zip", out.getvalue()
    if format == "docx" and kind != "html":
        return f"{basename}.docx", DOCX, word_document(data["title"], kind, source)
    raise Invalid("Choose an export format supported by this artifact.")

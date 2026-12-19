import unittest

from artifact_bench.capture import capture
from artifact_bench.store import Invalid


class CaptureTest(unittest.TestCase):
    def test_extracts_single_html_from_a_conversational_reply(self):
        draft = capture("Here you go:\r\n\r\n~~~HTML\r\n<title>R&amp;D sprint</title>\r\n<p>Hello</p>\r\n~~~~\r\n\r\nLet me know.")
        self.assertEqual(draft["kind"], "html")
        self.assertEqual(draft["title"], "R&D sprint")
        self.assertEqual(draft["content"], "<title>R&amp;D sprint</title>\n<p>Hello</p>")

    def test_ambiguity_and_incomplete_fences_preserve_source(self):
        for text in ("Here's the markup:\n```html\n<h1>First</h1>\n```\n```css\np{}\n```",
                     "```html\n<h1>Partial</h1>", "Notes\n```md\n# Heading\n```"):
            draft = capture(text)
            self.assertEqual(draft["kind"], "markdown")
            self.assertEqual(draft["content"], text)

    def test_detects_bare_html_markdown_and_explicit_text(self):
        self.assertEqual(capture("<h1>Day plan</h1>")["title"], "Day plan")
        self.assertEqual(capture("# Day plan\n\n- Do work")["title"], "Day plan")
        self.assertEqual(capture("```txt\n# Not Markdown\n```")["kind"], "text")
        with self.assertRaises(Invalid):
            capture("🙂" * 250_001)

    def test_files_keep_their_own_format_and_contents(self):
        text = "\n```html\n<h1>Example code</h1>\n```\n"
        draft = capture(text, filename="Release notes.md")
        self.assertEqual((draft["title"], draft["kind"], draft["content"]),
                         ("Release notes", "markdown", text))
        with self.assertRaises(Invalid):
            capture("hello", filename="notes.exe")

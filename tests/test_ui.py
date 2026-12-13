from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from ela.ui import MarkdownStream, PlainUI, approval_preview, sanitize


class ApprovalPreviewTests(unittest.TestCase):
    def test_short_detail_is_complete(self):
        preview = approval_preview("path: a.txt\ncontent:\nhello")
        self.assertEqual(preview, ["path: a.txt", "content:", "hello"])

    def test_long_detail_keeps_head_and_tail(self):
        text = "HEAD\n" + "x" * 5000 + "\nTAIL"
        joined = "\n".join(approval_preview(text, max_chars=1000, max_lines=10))
        self.assertIn("HEAD", joined)
        self.assertIn("TAIL", joined)
        self.assertIn("omitted", joined)


class MarkdownStreamTests(unittest.TestCase):
    def render(self, text: str) -> str:
        chunks: list[str] = []
        stream = MarkdownStream(chunks.append, enabled=False)
        stream.feed(text)
        stream.flush()
        return "".join(chunks)

    def test_headings_and_fences(self):
        out = self.render("# Title\n\nHello\n```python\nx = 1\n```\n")
        self.assertIn("Title\n", out)
        self.assertIn("Hello\n", out)
        self.assertIn("╭─ python\n", out)
        self.assertIn("│ x = 1\n", out)
        self.assertIn("╰─\n", out)

    def test_flush_closes_open_fence(self):
        out = self.render("```\nstill here")
        self.assertIn("│ still here\n", out)
        self.assertTrue(out.rstrip().endswith("╰─"))

    def test_long_line_streams_without_waiting_for_newline(self):
        stream_chunks: list[str] = []
        stream = MarkdownStream(stream_chunks.append, enabled=False)
        stream.feed("x" * 200)
        self.assertIn("x" * 200, "".join(stream_chunks))
        stream.feed("\n")
        stream.flush()
        self.assertTrue("".join(stream_chunks).endswith("\n"))


class SanitizeTests(unittest.TestCase):
    def test_strips_ansi_and_controls(self):
        self.assertEqual(sanitize("\x1b[31mred\x1b[0m"), "red")
        self.assertEqual(sanitize("a\rb"), "ab")
        self.assertEqual(sanitize("tab\there"), "tab\there")
        self.assertEqual(sanitize("bell\x07"), "bell")


class PlainUITests(unittest.TestCase):
    def test_no_double_newline(self):
        buffer = io.StringIO()
        ui = PlainUI()
        with redirect_stdout(buffer):
            ui.turn_start()
            ui.text("hello\n")
            ui.request_finish()
        self.assertEqual(buffer.getvalue(), "hello\n")

    def test_adds_missing_newline(self):
        buffer = io.StringIO()
        ui = PlainUI()
        with redirect_stdout(buffer):
            ui.turn_start()
            ui.text("hello")
            ui.request_finish()
        self.assertEqual(buffer.getvalue(), "hello\n")


class PlainUIReasoningTests(unittest.TestCase):
    def run_ui(self, ui: PlainUI, *events) -> tuple[str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            ui.turn_start()
            for event in events:
                event(ui)
            ui.request_finish()
        return out.getvalue(), err.getvalue()

    def test_reasoning_goes_to_stderr_with_a_gutter(self):
        out, err = self.run_ui(
            PlainUI(), lambda ui: ui.reasoning("think"), lambda ui: ui.text("answer")
        )
        self.assertEqual(out, "answer\n")
        self.assertIn("think", err)
        self.assertTrue(err.startswith("  ✻ "))

    def test_multi_line_reasoning_indents_continuations(self):
        _, err = self.run_ui(PlainUI(), lambda ui: ui.reasoning("one\ntwo"))
        self.assertIn("  ✻ one\n    two", err)

    def test_collapsed_reasoning_is_silent(self):
        out, err = self.run_ui(
            PlainUI(show_reasoning=False), lambda ui: ui.reasoning("hidden")
        )
        self.assertEqual((out, err), ("", ""))


if __name__ == "__main__":
    unittest.main()

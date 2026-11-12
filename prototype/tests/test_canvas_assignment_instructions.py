import hashlib
import json
import unittest

from imperium.canvas_assignment import extract_canvas_assignment_instructions


def payload(description):
    return json.dumps(dict(id=11, course_id="82", name="Homework", description=description)).encode()


class CanvasInstructionTests(unittest.TestCase):
    def test_inert_text_binds_assignment_and_exact_source_bytes(self):
        raw = payload('<h2>Homework 11</h2><p>Read the <a href="https://example.test/private">rubric</a>. '
                      'Show <strong>work</strong> &amp; cite sources.</p><ul><li>First</li><li>Second</li></ul>')
        result = extract_canvas_assignment_instructions(raw)
        self.assertEqual(result["status"], "extracted")
        self.assertEqual(result["text"], "Homework 11\nRead the rubric. Show work & cite sources.\nFirst\nSecond")
        self.assertEqual((result["assignment_id"], result["course_id"], result["locator"]), ("11", "82", "/description"))
        self.assertEqual(result["resource_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["omitted_link_destinations"], 1)
        self.assertNotIn("example.test", repr(result))

    def test_unsupported_or_incomplete_rendering_never_returns_partial_text(self):
        for description in ('<p>Visible</p><img src="secret">', '<p hidden>Hidden</p>',
                            '<p>Start<script>alert(1)</script></p>', '<p>Unclosed',
                            '<p><em>Mismatch</p></em>', '<p>Before</p><!-- ignored? -->', '<p>Before</p><img',
                            '<iframe src="x"></iframe>', '<p>Math <math>x</math></p>'):
            with self.subTest(description=description):
                result = extract_canvas_assignment_instructions(payload(description))
                self.assertEqual(result["status"], "refused")
                self.assertNotIn("text", result)

    def test_budget_missing_description_and_malformed_resource(self):
        for raw in (payload('x'*8193), payload(None), payload('<p></p>'),
                    b'{"id":11,"id":12,"course_id":82,"name":"Homework","description":"duplicate"}'):
            with self.subTest(prefix=raw[:100]):
                result = extract_canvas_assignment_instructions(raw)
                self.assertEqual(result["status"], "refused")
                self.assertNotIn("text", result)

    def test_inline_boundaries_and_entity_text_do_not_make_markup(self):
        result = extract_canvas_assignment_instructions(payload('<p>home<b>work</b><br/>x &lt; y</p>'))
        self.assertEqual(result["text"], "homework\nx < y")

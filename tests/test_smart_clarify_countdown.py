"""Unit checks for Smart Session clarify countdown helpers."""

from __future__ import annotations

import unittest

from maestro.smart_session_views import clarify_prompt_body, format_clarify_countdown


class ClarifyCountdownTests(unittest.TestCase):
    def test_format_mm_ss(self) -> None:
        self.assertEqual(format_clarify_countdown(180), "3:00")
        self.assertEqual(format_clarify_countdown(179.9), "2:59")
        self.assertEqual(format_clarify_countdown(61), "1:01")
        self.assertEqual(format_clarify_countdown(0), "0:00")
        self.assertEqual(format_clarify_countdown(-5), "0:00")

    def test_prompt_body_includes_countdown(self) -> None:
        body = clarify_prompt_body(
            correlation_id="abc123",
            reason="ambiguous match",
            remaining_s=180,
        )
        self.assertIn("`3:00` left", body)
        self.assertIn("New session", body)
        self.assertIn("Cancel", body)
        self.assertIn("corr `abc123`", body)


if __name__ == "__main__":
    unittest.main()

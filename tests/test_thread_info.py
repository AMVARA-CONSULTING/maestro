"""Unit tests for /thread_info session dump helper."""

from __future__ import annotations

import unittest

from maestro.session_summary import SessionSummary
from maestro.sessions import SessionRecord, format_thread_info


class FormatThreadInfoTests(unittest.TestCase):
    def test_includes_core_fields_in_code_block(self) -> None:
        rec = SessionRecord(
            thread_id=1577302239108669471,
            cursor_chat_id="468eb441-0332-4d27-a3d6-0ecab27b4388",
            workspace="/root",
            project_id="none",
            host="lu-zero",
            owner_id=488728568457854976,
            parent_channel_id=1,
            anchor_message_id=1,
            status="active",
            created_at="2026-12-01T12:36:03.361049+00:00",
            last_activity_at="2026-12-13T03:31:42.623108+00:00",
            thread_name="This will be a test for · lu-zero · 468eb441",
            perpetual=True,
            session_summary=SessionSummary(
                purpose="Operate Helio-3 The Lab",
                current_focus="mac Autoagents",
                keywords=["helio-3-the-lab", "sentinel"],
            ),
        )
        text = format_thread_info(
            rec,
            session_ref="vs_de47becf13157911",
            busy=True,
            queue_len=2,
        )
        self.assertIn("**Thread info**", text)
        self.assertIn("```", text)
        self.assertIn("purpose", text)
        self.assertIn("Operate Helio-3 The Lab", text)
        self.assertIn("perpetual", text)
        self.assertIn("true", text)
        self.assertIn("busy", text)
        self.assertIn("queue_len", text)
        self.assertIn("vs_de47becf13157911", text)
        self.assertIn("468eb441", text)


if __name__ == "__main__":
    unittest.main()

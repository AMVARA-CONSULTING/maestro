"""Persist soft checkpoints auto-continue; default persist has no wall-clock cap."""

from __future__ import annotations

import unittest

from maestro.cursor_agent import next_persist_slice_timeout


class PersistSliceTimeoutTests(unittest.TestCase):
    def test_first_slice_uses_soft_wall(self) -> None:
        spec = next_persist_slice_timeout(
            elapsed_seconds=0.0,
            soft_seconds=1500.0,
            hard_seconds=0.0,
        )
        self.assertEqual(spec, (1500.0, True))

    def test_checkpoint_still_soft_after_two_hours_when_unbounded(self) -> None:
        spec = next_persist_slice_timeout(
            elapsed_seconds=7200.0,
            soft_seconds=1500.0,
            hard_seconds=0.0,
        )
        self.assertEqual(spec, (1500.0, True))

    def test_checkpoint_still_soft_after_many_hours_when_unbounded(self) -> None:
        spec = next_persist_slice_timeout(
            elapsed_seconds=20000.0,
            soft_seconds=1500.0,
            hard_seconds=0.0,
        )
        self.assertEqual(spec, (1500.0, True))

    def test_unbounded_without_soft_has_no_slice_timeout(self) -> None:
        spec = next_persist_slice_timeout(
            elapsed_seconds=10.0,
            soft_seconds=0.0,
            hard_seconds=0.0,
        )
        self.assertIsNone(spec)

    def test_optional_cap_last_slice_is_hard_remaining_time(self) -> None:
        spec = next_persist_slice_timeout(
            elapsed_seconds=6000.0,
            soft_seconds=1500.0,
            hard_seconds=7200.0,
        )
        self.assertEqual(spec, (1200.0, False))

    def test_optional_cap_hard_wall_when_reached(self) -> None:
        spec = next_persist_slice_timeout(
            elapsed_seconds=7200.0,
            soft_seconds=1500.0,
            hard_seconds=7200.0,
        )
        self.assertIsNone(spec)


if __name__ == "__main__":
    unittest.main()

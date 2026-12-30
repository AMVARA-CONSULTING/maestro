"""Persist soft checkpoints must auto-continue until the 2h wall-clock cap."""

from __future__ import annotations

import unittest

from maestro.cursor_agent import next_persist_slice_timeout


class PersistSliceTimeoutTests(unittest.TestCase):
    def test_first_slice_uses_soft_wall(self) -> None:
        spec = next_persist_slice_timeout(
            elapsed_seconds=0.0,
            soft_seconds=1500.0,
            hard_seconds=7200.0,
        )
        self.assertEqual(spec, (1500.0, True))

    def test_third_checkpoint_still_soft_inside_two_hours(self) -> None:
        # After 3 x 25 min the old nudge budget killed the turn. At 75 min a
        # 2h persist cap must still inject another soft slice.
        spec = next_persist_slice_timeout(
            elapsed_seconds=4500.0,
            soft_seconds=1500.0,
            hard_seconds=7200.0,
        )
        self.assertEqual(spec, (1500.0, True))

    def test_last_slice_is_hard_remaining_time(self) -> None:
        spec = next_persist_slice_timeout(
            elapsed_seconds=6000.0,
            soft_seconds=1500.0,
            hard_seconds=7200.0,
        )
        self.assertEqual(spec, (1200.0, False))

    def test_hard_wall_when_cap_reached(self) -> None:
        spec = next_persist_slice_timeout(
            elapsed_seconds=7200.0,
            soft_seconds=1500.0,
            hard_seconds=7200.0,
        )
        self.assertIsNone(spec)


if __name__ == "__main__":
    unittest.main()

"""Regression: unified_ultra usage-summary can zero-out while period has real %."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "cursor-usage"


def _load_cursor_usage():
    loader = importlib.machinery.SourceFileLoader("cursor_usage_script", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class CursorUsageNormalizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cu = _load_cursor_usage()

    def test_period_percent_wins_when_summary_zeroed(self) -> None:
        summary = {
            "membershipType": "unified_ultra",
            "billingCycleEnd": "2027-01-01T00:00:00.000Z",
            "individualUsage": {
                "plan": {
                    "totalPercentUsed": 0,
                    "autoPercentUsed": 0,
                    "used": 0,
                    "limit": 55395,
                    "remaining": 55395,
                    "breakdown": {"total": 0, "included": 0, "bonus": 0},
                },
                "onDemand": {"enabled": False, "used": 0},
            },
        }
        period = {
            "displayMessage": "You've used 44% of your included usage",
            "planUsage": {
                "totalPercentUsed": 44.10686885097933,
                "autoPercentUsed": 44.10686885097933,
            },
        }
        norm = self.cu.normalize(summary, period)
        self.assertAlmostEqual(norm["percent_used"], 44.10686885097933)
        self.assertAlmostEqual(norm["auto_percent_used"], 44.10686885097933)
        # Remaining ≈ $554 * (1 - 0.441) ≈ $310
        self.assertIsNotNone(norm["remaining_dollars"])
        self.assertGreater(norm["remaining_dollars"], 300)
        self.assertLess(norm["remaining_dollars"], 320)
        self.assertEqual(norm["remaining_basis"], "limit_cents_and_percent_used")
        line = self.cu.format_line(norm)
        self.assertIn("Used: 44%", line)
        self.assertNotIn("Used: 0%", line)
        self.assertNotIn("Remaining: $554", line)

    def test_summary_percent_kept_when_real(self) -> None:
        summary = {
            "individualUsage": {
                "plan": {
                    "totalPercentUsed": 12.5,
                    "used": 1000,
                    "limit": 8000,
                    "remaining": 7000,
                }
            }
        }
        period = {"planUsage": {"totalPercentUsed": 12.5}}
        norm = self.cu.normalize(summary, period)
        self.assertEqual(norm["percent_used"], 12.5)
        self.assertEqual(norm["remaining_basis"], "plan.remaining_cents")
        self.assertAlmostEqual(norm["remaining_dollars"], 70.0)


if __name__ == "__main__":
    unittest.main()

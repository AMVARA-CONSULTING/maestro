"""Regression: unified_ultra usage-summary can zero-out while period has real %."""

from __future__ import annotations

import importlib.util
import unittest
from datetime import datetime, timedelta, timezone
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
                    "apiPercentUsed": 0,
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
        self.assertEqual(norm["api_percent_used"], 0.0)
        # Remaining ≈ $554 * (1 - 0.441) ≈ $310
        self.assertIsNotNone(norm["remaining_dollars"])
        self.assertGreater(norm["remaining_dollars"], 300)
        self.assertLess(norm["remaining_dollars"], 320)
        self.assertEqual(norm["remaining_basis"], "limit_cents_and_percent_used")
        line = self.cu.format_line(norm)
        self.assertIn("Included: 44%", line)
        self.assertIn("Other: 0%", line)
        self.assertNotIn("Included: 0%", line)
        self.assertNotIn("Remaining: $554", line)
        self.assertIn("Models: Grok 4.7, Grok 4.6, Grok 4.5, Composer 2.5", line)

    def test_dual_pool_line_shows_other_models(self) -> None:
        summary = {
            "individualUsage": {
                "plan": {
                    "totalPercentUsed": 50,
                    "autoPercentUsed": 50,
                    "apiPercentUsed": 100,
                    "used": 1000,
                    "limit": 2000,
                    "remaining": 1000,
                }
            },
            "namedModelSelectedDisplayMessage": (
                "You've used 0% of your included API usage"
            ),
        }
        period = {
            "planUsage": {
                "totalPercentUsed": 50,
                "autoPercentUsed": 50,
                "apiPercentUsed": 100,
            },
            "namedModelSelectedDisplayMessage": (
                "You've used 100% of your included API usage"
            ),
        }
        norm = self.cu.normalize(summary, period)
        self.assertEqual(norm["auto_percent_used"], 50)
        self.assertEqual(norm["api_percent_used"], 100)
        line = self.cu.format_line(norm)
        self.assertEqual(
            line.split(" | Remaining:")[0],
            "Included: 50% | Other: 100%",
        )
        self.assertIn("Models: Grok 4.7, Grok 4.6, Grok 4.5, Composer 2.5", line)

    def test_api_percent_from_named_message_when_fields_zero(self) -> None:
        summary = {
            "individualUsage": {
                "plan": {
                    "totalPercentUsed": 10,
                    "autoPercentUsed": 10,
                    "apiPercentUsed": 0,
                    "used": 100,
                    "limit": 1000,
                    "remaining": 900,
                }
            },
            "namedModelSelectedDisplayMessage": (
                "You've used 87% of your included API usage"
            ),
        }
        period = {
            "planUsage": {"totalPercentUsed": 10, "autoPercentUsed": 10},
        }
        norm = self.cu.normalize(summary, period)
        self.assertEqual(norm["api_percent_used"], 87.0)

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

    def test_included_models_from_auto_bucket(self) -> None:
        period = {
            "autoBucketModels": [
                "default",
                "composer-2.5",
                "composer-2.5-fast",
                "grok-4.5-high",
                "cursor-grok-4.6",
                "grok-4.7-xhigh-fast",
                "composer-1",
            ],
            "planUsage": {"totalPercentUsed": 10, "autoPercentUsed": 10},
        }
        labels = self.cu.included_model_labels(period)
        self.assertEqual(
            labels,
            ["Grok 4.7", "Grok 4.6", "Grok 4.5", "Composer 2.5"],
        )

    def test_weekly_included_reset_beats_monthly_summary(self) -> None:
        reset = datetime.now(timezone.utc) + timedelta(days=3, hours=2)
        summary = {
            "membershipType": "unified_ultra",
            "billingCycleEnd": "2027-01-01T00:00:00.000Z",
            "individualUsage": {
                "plan": {
                    "totalPercentUsed": 0,
                    "autoPercentUsed": 0,
                    "apiPercentUsed": 0,
                    "used": 0,
                    "limit": 55395,
                    "remaining": 55395,
                }
            },
        }
        period = {
            "billingCycleEnd": str(int(reset.timestamp() * 1000)),
            "autoBucketModels": ["grok-4.7", "composer-2.5"],
            "planUsage": {
                "totalPercentUsed": 54.0,
                "autoPercentUsed": 54.0,
            },
        }
        plan_info = {
            "planInfo": {
                "planName": "Ultra",
                "includedUsagePeriod": "INCLUDED_USAGE_PERIOD_WEEKLY",
                "includedUsageResetsAt": str(int(reset.timestamp() * 1000)),
            },
            "isMerged": True,
        }
        norm = self.cu.normalize(summary, period, plan_info)
        self.assertEqual(norm["included_usage_period"], "weekly")
        self.assertEqual(norm["remaining_basis"], "weekly_included_percent")
        self.assertAlmostEqual(norm["remaining_included_percent"], 46.0)
        self.assertEqual(norm["reset_in_days"], 3)
        self.assertEqual(norm["included_models"], ["Grok 4.7", "Composer 2.5"])
        line = self.cu.format_line(norm)
        self.assertIn("Included: 54%", line)
        self.assertIn("Remaining: 46%", line)
        self.assertIn("Reset in: 3 days", line)
        self.assertIn("Models: Grok 4.7, Composer 2.5", line)
        self.assertNotIn("Remaining: $", line)


if __name__ == "__main__":
    unittest.main()

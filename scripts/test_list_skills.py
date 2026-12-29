#!/usr/bin/env python3
"""Unit checks for /list_skills catalog formatting."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maestro.skills_catalog import (  # noqa: E402
    format_list_skills,
    load_skills,
    normalize_skills_group,
)


def main() -> int:
    skills_dir = ROOT / ".cursor" / "skills"
    skills = load_skills(skills_dir)
    assert skills, "expected Maestro skills on disk"
    ids = {s.id for s in skills}
    for need in (
        "archify",
        "brag",
        "humanizer",
        "octopus",
        "blockbench",
        "blockbench-handheld-calibration",
        "blockbench-mechanical-animation",
        "blockbench-multiblock",
        "blockbench-wearable",
        "browser-tools",
        "weekly",
        "google-cloud",
        "google-play",
        "google-play-reporting",
        "google-search-console",
        "google-calendar",
        "google-analytics",
        "google-tag-manager",
    ):
        assert need in ids, need

    all_body = format_list_skills(skills_dir, group="all")
    assert "**Maestro skills**" in all_body
    assert "`archify`" in all_body
    assert "`brag`" in all_body
    assert "`humanizer`" in all_body
    assert "|" not in all_body.split("\n")[0]  # no pipe-table header vibe

    tools = format_list_skills(skills_dir, group="tools")
    assert "**Maestro skills · `tools`**" in tools
    assert "`archify`" in tools
    assert "`blockbench`" in tools
    assert "`blockbench-handheld-calibration`" in tools
    assert "`blockbench-mechanical-animation`" in tools
    assert "`blockbench-multiblock`" in tools
    assert "`blockbench-wearable`" in tools
    assert "`browser-tools`" not in tools

    ops = format_list_skills(skills_dir, group="ops")
    assert "`browser-tools`" in ops
    assert "`weekly`" in ops
    assert "`google-cloud`" in ops
    assert "`google-play`" in ops
    assert "`google-play-reporting`" in ops
    assert "`google-search-console`" in ops
    assert "`google-calendar`" in ops
    assert "`google-analytics`" in ops
    assert "`google-tag-manager`" in ops
    assert "`brag`" not in ops

    assert normalize_skills_group("tools") == "tools"
    assert normalize_skills_group("opt-in") == "tools"
    assert normalize_skills_group(None) == "all"
    assert normalize_skills_group("nope") == "all"

    print(f"OK list_skills n={len(skills)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

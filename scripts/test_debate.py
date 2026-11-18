#!/usr/bin/env python3
"""Unit checks for Maestro debate peer helpers (Phase 4)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.debate import (
    encode_debate_job,
    format_final_debate_reply,
    looks_like_debate_cue,
    parse_debate_job,
    parse_debate_verdict,
    build_debate_apply_prompt,
    build_debate_brief_prompt,
    debate_brief_is_actionable,
    extract_plan_from_brief,
    prepare_debate_apply_workspace,
    prepare_debate_workspace,
    write_debate_round_files,
    cleanup_debate_workspace,
    is_status_like_bot_message,
    strip_maestro_header,
)


def main() -> int:
    assert parse_debate_job(encode_debate_job("focus")) == "focus"
    assert parse_debate_job("normal task") is None
    assert looks_like_debate_cue("debátelo con ChatGPT")
    assert looks_like_debate_cue("/debate focus on rollback")
    assert looks_like_debate_cue("debate this plan please")
    assert not looks_like_debate_cue("qué versión tiene gitlab?")
    assert not looks_like_debate_cue(
        "Creo que el /debate no ha funcionado bien, El workflow debería ser…"
    )
    assert is_status_like_bot_message("**Busy** · running resume…")
    assert is_status_like_bot_message("**Debate** · started · peer `gpt-5.6-sol`")
    assert is_status_like_bot_message("**Debate finished** · peer rounds 3/3")
    assert not is_status_like_bot_message(
        "**Maestro /persist** · lu-zero · gitlab · cursor-agent\n\n# Plan\nDo X"
    )
    body = strip_maestro_header(
        "**Maestro /persist** · x · exit 0\n\n# Plan\nHello"
    )
    assert body.startswith("# Plan")

    brief = (
        "## Topic\nMailcow migration.\n\n"
        "## Goal\nMove mail to Mailcow.\n\n"
        "## Current plan\n"
        "1. Inventory mailboxes on amvara10.\n"
        "2. Stand up Mailcow in parallel.\n"
        "3. Cut over DNS after dry-run.\n"
        "4. Keep Keycloak clients aligned.\n\n"
        "## Constraints\nNo production cutover without confirm.\n\n"
        "## Decisions so far\nReuse Mailcow; do not invent a GUI.\n\n"
        "## Open questions\nNone.\n\n"
        "## Out of scope\nNew SSO realm.\n\n"
        "## Operator focus\nnone\n"
    )
    plan = extract_plan_from_brief(brief)
    assert "Inventory mailboxes" in plan
    assert debate_brief_is_actionable(plan)
    assert not debate_brief_is_actionable(
        "BLOCKED: no actionable plan yet.\nNeed objective."
    )
    assert not debate_brief_is_actionable("**Debate** · started · peer x")

    prompt = build_debate_brief_prompt(
        prompts_dir=ROOT / "prompts",
        catalog_hint="km0-web @ amvara10",
        focus="stress DNS cutover",
        excerpts="Luipy: prepare mailcow plan",
    )
    assert "English" in prompt or "english" in prompt.casefold()
    assert "stress DNS cutover" in prompt
    assert "km0-web @ amvara10" in prompt

    v = parse_debate_verdict(
        '```json\n{"verdict":"needs_work","critique":"Add rollback",'
        '"maestro_prompt":"Add a rollback step","decisions":[],'
        '"deltas":["add rollback"]}\n```'
    )
    assert v is not None and not v.ok and "rollback" in v.maestro_prompt

    templates = ROOT / "prompts" / "debate-peer"
    with tempfile.TemporaryDirectory() as td:
        state = Path(td)
        ws = prepare_debate_workspace(
            state_dir=state, templates_dir=templates, thread_id=1
        )
        assert (ws / "AGENTS.md").is_file()
        write_debate_round_files(
            ws,
            plan_current="# Plan\nTest",
            focus="",
            round_n=1,
            max_rounds=3,
            catalog_hint="gitlab @ amvara2",
            operator_constraints="Confirm before restart",
            thread_digest="digest",
            prior_critiques=[],
            topic_brief=brief,
        )
        assert "Test" in (ws / "plan_current.md").read_text()
        assert "Mailcow migration" in (ws / "INPUT.md").read_text()
        apply_ws = prepare_debate_apply_workspace(ws)
        assert (apply_ws / "AGENTS.md").is_file()
        apply_prompt = build_debate_apply_prompt(
            plan="# Plan\nTopic B only",
            feedback="Add a rollback step",
        )
        assert "Topic B only" in apply_prompt
        assert "rollback" in apply_prompt
        assert "not the persist thread" in apply_prompt.casefold()
        assert "this persist session" not in apply_prompt.casefold()
        assert "earlier debate" in apply_prompt
        cleanup_debate_workspace(ws)
        assert not ws.exists()

    final = format_final_debate_reply(
        verdict=v,
        plan_current="# Plan\nUpdated",
        rounds_used=2,
        max_rounds=3,
    )
    assert "Changes to the plan" in final
    assert "Updated" in final
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

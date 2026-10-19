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
    assert looks_like_debate_cue("debate this plan please")
    assert not looks_like_debate_cue("qué versión tiene gitlab?")
    assert is_status_like_bot_message("**Busy** · running resume…")
    assert not is_status_like_bot_message(
        "**Maestro /persist** · lu-zero · gitlab · cursor-agent\n\n# Plan\nDo X"
    )
    body = strip_maestro_header(
        "**Maestro /persist** · x · exit 0\n\n# Plan\nHello"
    )
    assert body.startswith("# Plan")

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
        )
        assert "Test" in (ws / "plan_current.md").read_text()
        apply_ws = prepare_debate_apply_workspace(ws)
        assert (apply_ws / "AGENTS.md").is_file()
        prompt = build_debate_apply_prompt(
            plan="# Plan\nTopic B only",
            feedback="Add a rollback step",
        )
        assert "Topic B only" in prompt
        assert "rollback" in prompt
        assert "not the persist thread" in prompt.casefold()
        assert "this persist session" not in prompt.casefold()
        assert "earlier debate" in prompt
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

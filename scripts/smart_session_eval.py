#!/usr/bin/env python3
"""Offline Smart Session evaluation (no Discord, optional Gemma).

Examples:
  .venv/bin/python scripts/smart_session_eval.py --fixtures scripts/fixtures/smart_session_cases.jsonl
  .venv/bin/python scripts/smart_session_eval.py --fixtures … --with-gemma
  .venv/bin/python scripts/smart_session_eval.py --self-check
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.session_summary import SessionSummary  # noqa: E402
from maestro.sessions import SessionRecord, SessionStore  # noqa: E402
from maestro.settings import load_settings  # noqa: E402
from maestro.smart_session import (  # noqa: E402
    decision_log_payload,
    resolve_pipeline,
    settings_from_bot,
)
from maestro.ollama_tunnel import ensure_ollama_reachable  # noqa: E402


def _rec_from_fixture(row: dict) -> SessionRecord:
    now = datetime.now(timezone.utc).isoformat()
    summary = None
    purpose = str(row.get("purpose") or "").strip()
    if purpose:
        summary = SessionSummary(
            purpose=purpose,
            current_focus=str(row.get("current_focus") or purpose),
            keywords=list(row.get("keywords") or []),
            updated_at=now,
        )
    return SessionRecord(
        thread_id=int(row["thread_id"]),
        cursor_chat_id=str(
            row.get("cursor_chat_id")
            or f"aaaaaaaa-bbbb-cccc-dddd-{int(row['thread_id']):012d}"
        ),
        workspace=str(row.get("workspace") or "/tmp"),
        project_id=str(row.get("project_id") or "none"),
        host=str(row.get("host") or "lu-zero"),
        owner_id=int(row.get("owner_id") or 42),
        parent_channel_id=1,
        anchor_message_id=1,
        status=str(row.get("status") or "active"),
        created_at=str(row.get("last_activity_at") or now),
        last_activity_at=str(row.get("last_activity_at") or now),
        session_summary=summary,
        thread_name=str(row.get("thread_name") or ""),
    )


async def _run_case(
    case: dict,
    *,
    with_gemma: bool,
    settings,
) -> dict:
    sessions = case.get("sessions") or []
    with tempfile.TemporaryDirectory() as tmp:
        store = SessionStore(Path(tmp) / "sessions.json")
        for row in sessions:
            store.upsert(_rec_from_fixture(row))
        ss = settings_from_bot(settings)
        pipeline = await resolve_pipeline(
            store,
            owner_id=int(case.get("owner_id") or 42),
            request_text=str(case.get("request") or ""),
            project_id=case.get("project_id"),
            settings=ss,
            ollama_base_url=settings.ollama_base_url,
            ollama_api_key=settings.ollama_api_key,
            cursor_caller=None,
            shadow=True,
            skip_llm=not with_gemma,
        )
        expected = str(case.get("expect_decision") or "").strip().casefold()
        got = pipeline.decision.decision
        ok = (not expected) or got == expected
        expect_ref_thread = case.get("expect_thread_id")
        if ok and expect_ref_thread is not None and got == "resume":
            ok = int(pipeline.decision.thread_id or -1) == int(expect_ref_thread)
        return {
            "id": case.get("id"),
            "ok": ok,
            "expected": expected or None,
            "got": got,
            "source": pipeline.decision.source,
            "reason": pipeline.decision.reason,
            "thread_id": pipeline.decision.thread_id,
            "latencies": {
                "rank_s": round(pipeline.latencies.rank_s, 3),
                "gemma_s": round(pipeline.latencies.gemma_s, 3),
                "total_s": round(pipeline.latencies.total_s, 3),
            },
            "payload": decision_log_payload(pipeline.decision, pipeline=pipeline),
        }


def _builtin_cases() -> list[dict]:
    return [
        {
            "id": "resume_helio_particles",
            "owner_id": 42,
            "project_id": "helio3",
            "request": "Continue Helio-3 Android particle FPS work",
            "expect_decision": "resume",
            "expect_thread_id": 1,
            "sessions": [
                {
                    "thread_id": 1,
                    "project_id": "helio3",
                    "purpose": "Develop Helio-3 Android performance.",
                    "current_focus": "Reduce particle overhead",
                    "keywords": ["helio-3", "android", "particles", "fps"],
                    "owner_id": 42,
                },
                {
                    "thread_id": 2,
                    "project_id": "minecraft",
                    "purpose": "Implement Minecraft Fabric drill logistics.",
                    "keywords": ["minecraft", "fabric"],
                    "owner_id": 42,
                },
            ],
        },
        {
            "id": "create_new_work",
            "owner_id": 42,
            "project_id": None,
            "request": "Start a brand new Typst invoice redesign for AMVARA Q2",
            "expect_decision": "create",
            "sessions": [
                {
                    "thread_id": 1,
                    "project_id": "helio3",
                    "purpose": "Develop Helio-3 Android performance.",
                    "keywords": ["helio-3", "android"],
                    "owner_id": 42,
                }
            ],
        },
        {
            "id": "clarify_same_project",
            "owner_id": 42,
            "project_id": "helio3",
            "request": "Continue Helio-3 work",
            "expect_decision": "clarify",
            "sessions": [
                {
                    "thread_id": 1,
                    "project_id": "helio3",
                    "purpose": "Helio-3 Android particle FPS.",
                    "keywords": ["helio-3", "android", "particles"],
                    "owner_id": 42,
                },
                {
                    "thread_id": 2,
                    "project_id": "helio3",
                    "purpose": "Helio-3 iOS crash on launch.",
                    "keywords": ["helio-3", "ios", "crash"],
                    "owner_id": 42,
                },
            ],
        },
        {
            "id": "never_other_owner",
            "owner_id": 42,
            "request": "Continue secret other user work",
            "expect_decision": "create",
            "sessions": [
                {
                    "thread_id": 9,
                    "project_id": "helio3",
                    "purpose": "Secret other user particle work",
                    "keywords": ["secret", "particle"],
                    "owner_id": 99,
                }
            ],
        },
        {
            "id": "legacy_no_purpose",
            "owner_id": 42,
            "project_id": "maestro",
            "request": "Continue Maestro Smart Session work",
            "expect_decision": "create",
            "sessions": [
                {
                    "thread_id": 3,
                    "project_id": "maestro",
                    "purpose": "",
                    "thread_name": "maestro · lu-zero · deadbeef",
                    "owner_id": 42,
                }
            ],
        },
    ]


async def main_async(args: argparse.Namespace) -> int:
    settings = load_settings(ROOT)
    cases: list[dict] = []
    if args.self_check:
        cases = _builtin_cases()
    if args.fixtures:
        path = Path(args.fixtures)
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            cases.append(json.loads(line))
    if not cases:
        print("No cases. Use --self-check and/or --fixtures.", file=sys.stderr)
        return 2

    if args.with_gemma:
        ok, ran = await ensure_ollama_reachable(
            base_url=settings.ollama_base_url,
            tunnel_script=settings.ollama_tunnel_script,
        )
        print(f"ollama reachable={ok} tunnel_ran={ran}")
        if not ok:
            print("Gemma unavailable; aborting --with-gemma run.", file=sys.stderr)
            return 3

    results = []
    for case in cases:
        results.append(
            await _run_case(case, with_gemma=bool(args.with_gemma), settings=settings)
        )

    passed = sum(1 for r in results if r["ok"])
    print(
        f"cases={len(results)} passed={passed} failed={len(results) - passed} "
        f"mode={'gemma' if args.with_gemma else 'python'}"
    )
    for r in results:
        mark = "OK" if r["ok"] else "FAIL"
        print(
            f"  [{mark}] {r['id']} expect={r['expected']} got={r['got']} "
            f"src={r['source']} t={r['latencies']['total_s']}s"
        )
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(results, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return 0 if passed == len(results) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fixtures", help="JSONL fixture path")
    ap.add_argument("--self-check", action="store_true", help="Run built-in cases")
    ap.add_argument(
        "--with-gemma",
        action="store_true",
        help="Call real Gemma (else Python heuristic only)",
    )
    ap.add_argument("--json-out", help="Write full results JSON")
    args = ap.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Enrich legacy persist sessions missing session_summary.purpose.

Default is report-only. Use ``--apply`` to write summaries derived from
existing store metadata (project_id, thread_name, timestamps) via Gemma.
Never resumes Cursor chats; never mutates Discord or Cursor history.

Examples:
  .venv/bin/python scripts/smart_session_backfill.py
  .venv/bin/python scripts/smart_session_backfill.py --json
  .venv/bin/python scripts/smart_session_backfill.py --apply --limit 5 --dry-run
  .venv/bin/python scripts/smart_session_backfill.py --apply --limit 5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.ollama_tunnel import ensure_ollama_reachable  # noqa: E402
from maestro.session_summary import SessionSummary  # noqa: E402
from maestro.sessions import SessionRecord, SessionStore  # noqa: E402
from maestro.settings import load_settings  # noqa: E402

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


def _missing(rows: list[SessionRecord]) -> list[SessionRecord]:
    out: list[SessionRecord] = []
    for rec in rows:
        summary = rec.session_summary
        if summary is not None and summary.has_purpose:
            continue
        out.append(rec)
    return out


def _heuristic_summary(rec: SessionRecord) -> SessionSummary | None:
    """Conservative metadata-only summary when evidence is thin."""
    project = (rec.project_id or "none").strip() or "none"
    title = (rec.thread_name or "").strip()
    if project in {"", "none"} and not title:
        return None
    purpose = f"Continue work on catalog project `{project}`."
    if title:
        purpose = f"Persist session `{title}` for project `{project}`."
    keywords = [project] if project not in {"", "none"} else []
    for tok in re.findall(r"[a-zA-Z0-9_\-]{3,24}", title):
        t = tok.casefold()
        if t not in keywords and t not in {"lu-zero", "amvara", "cursor"}:
            keywords.append(t)
        if len(keywords) >= 6:
            break
    return SessionSummary(
        purpose=purpose[:200],
        current_focus="Legacy backfill (metadata only).",
        keywords=keywords[:8],
        updated_at=datetime.now(timezone.utc).isoformat(),
    )


async def _gemma_summary(
    rec: SessionRecord,
    *,
    base_url: str,
    api_key: str,
    model: str,
) -> SessionSummary | None:
    prompt = (
        "Write a short session_summary JSON for a Maestro persist thread. "
        "Use only the provided metadata. Do not invent ticket numbers or secrets. "
        "If evidence is insufficient, return {\"skip\":true}.\n"
        f"project_id={rec.project_id}\n"
        f"host={rec.host}\n"
        f"thread_name={rec.thread_name}\n"
        f"last_activity_at={rec.last_activity_at or rec.created_at}\n"
        "JSON schema: "
        '{"purpose":"…","current_focus":"…","keywords":["…"]} or {"skip":true}\n'
    )
    url = f"{base_url.rstrip('/')}/v1/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key or 'ollama'}",
    }
    payload = {
        "model": model,
        "temperature": 0,
        "messages": [
            {
                "role": "system",
                "content": "Return JSON only. English purpose/focus.",
            },
            {"role": "user", "content": prompt},
        ],
    }
    try:
        timeout = aiohttp.ClientTimeout(total=30)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=payload, headers=headers) as resp:
                body = await resp.text()
                if resp.status >= 400:
                    return None
                data = json.loads(body)
        raw = str((data.get("choices") or [{}])[0].get("message", {}).get("content") or "")
        match = _JSON_RE.search(raw)
        if not match:
            return None
        obj = json.loads(match.group(0))
        if not isinstance(obj, dict) or obj.get("skip"):
            return None
        purpose = str(obj.get("purpose") or "").strip()
        if not purpose:
            return None
        return SessionSummary(
            purpose=purpose[:200],
            current_focus=str(obj.get("current_focus") or purpose)[:200],
            keywords=[str(x) for x in (obj.get("keywords") or []) if str(x).strip()][:8],
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
    except Exception:
        return None


async def main_async(args: argparse.Namespace) -> int:
    settings = load_settings(ROOT)
    store = SessionStore(settings.state_dir / "sessions.json")
    if args.status == "active":
        rows = store.iter_active()
    elif args.status == "closed":
        rows = store.iter_by_status("closed")
    else:
        rows = store.iter_all()

    missing = _missing(rows)
    have = len(rows) - len(missing)
    report = {
        "inspected": len(rows),
        "with_purpose": have,
        "missing_purpose": len(missing),
        "method": "gemma_metadata" if args.apply else "list_only",
        "limit": args.limit,
        "dry_run": bool(args.dry_run or not args.apply),
        "estimated_llm_calls": min(len(missing), args.limit) if args.apply else 0,
        "missing": [
            {
                "thread_id": rec.thread_id,
                "project_id": rec.project_id,
                "status": rec.status,
                "thread_name": rec.thread_name,
                "last_activity_at": rec.last_activity_at or rec.created_at,
                "owner_id": rec.owner_id,
            }
            for rec in missing
        ],
    }

    if not args.apply:
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(
                f"inspected={report['inspected']} with_purpose={have} "
                f"missing_purpose={len(missing)}"
            )
            for row in report["missing"][:40]:
                print(
                    f"  #{row['thread_id']} · `{row['project_id']}` · "
                    f"{row['status']} · {(row['thread_name'] or '')[:60]}"
                )
            if len(missing) > 40:
                print(f"  … +{len(missing) - 40} more")
            print(
                "Report only. To enrich: "
                "`--apply --limit N` (add `--dry-run` first). "
                "Uses Gemma on metadata; no Cursor resume."
            )
        return 0

    # Apply path
    print(
        f"Backfill plan: missing={len(missing)} limit={args.limit} "
        f"dry_run={args.dry_run} model={settings.smart_session_gemma_model}"
    )
    ok, ran = await ensure_ollama_reachable(
        base_url=settings.ollama_base_url,
        tunnel_script=settings.ollama_tunnel_script,
    )
    print(f"ollama reachable={ok} tunnel_ran={ran}")
    if not ok:
        print("Ollama unavailable; aborting apply.", file=sys.stderr)
        return 3

    written = 0
    skipped = 0
    for rec in missing[: max(0, args.limit)]:
        summary = await _gemma_summary(
            rec,
            base_url=settings.ollama_base_url,
            api_key=settings.ollama_api_key,
            model=settings.smart_session_gemma_model,
        )
        if summary is None:
            summary = _heuristic_summary(rec)
        if summary is None:
            skipped += 1
            print(f"  skip #{rec.thread_id} (insufficient evidence)")
            continue
        print(
            f"  #{rec.thread_id} purpose={summary.purpose[:80]!r} "
            f"{'(dry-run)' if args.dry_run else '(write)'}"
        )
        if not args.dry_run:
            store.update_session_summary(rec.thread_id, summary)
            written += 1
        else:
            written += 1  # planned
    print(f"done planned_or_written={written} skipped={skipped}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--status",
        default="active",
        choices=("active", "closed", "all"),
    )
    ap.add_argument("--json", action="store_true")
    ap.add_argument(
        "--apply",
        action="store_true",
        help="Enrich missing summaries (requires confirmation via this flag)",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="With --apply: call Gemma but do not write sessions.json",
    )
    ap.add_argument("--limit", type=int, default=10, help="Max sessions to enrich")
    args = ap.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())

"""Phase 4 plan debate: ephemeral Cursor peer + TTL loop (#8303)."""

from __future__ import annotations

import json
import logging
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from maestro.nl_router import extract_json_text
from maestro.sanitize import sanitize_for_discord

logger = logging.getLogger(__name__)

# Enqueued on the persist thread FIFO (queue if busy).
DEBATE_ENQUEUE_PREFIX = "__MAESTRO_DEBATE__:"

DEFAULT_DEBATE_MODEL = "gpt-5.6-sol"
DEFAULT_MAX_ROUNDS = 3

_STATUS_SKIP_PREFIXES = (
    "**busy**",
    "**stopped**",
    "**timed out**",
    "**error**",
    "**soft wall**",
    "**attachment**",
    "**attachments**",
    "**debate**",  # started / finished / queued / failed
    "**debate finished**",
    "**doc + thread_end**",
    "**doc check",
    "maestro consultando",
    "laya ",
    "debate peer",
    "**debate peer",
    "running **`/",
    "could not",
    "**queue",
)

SESSION_CONTEXT = (
    "You are Maestro's ephemeral debate peer only. "
    "Read AGENTS.md, .cursor/rules/debate-peer.mdc, INPUT.md, and plan_current.md. "
    "INPUT.md holds the English topic brief Maestro wrote for you; "
    "plan_current.md is the plan under debate (may be revised across rounds). "
    "Use web research as needed. Do not use fleet SSH. Do not edit any catalog project. "
    "Output exactly one JSON object as specified in AGENTS.md. No markdown fences."
)

USER_REQUEST = (
    "Debate the current plan. Read AGENTS.md and INPUT.md, then plan_current.md. "
    "Search the web as needed for docs and best practices. "
    "Reply with exactly one JSON object (verdict, critique, maestro_prompt, "
    "decisions, deltas). No markdown fences."
)

_PLAN_SECTION_RE = re.compile(
    r"(?ims)^##\s*Current plan\s*\n(.*?)(?=^##\s|\Z)"
)

_MENTION_RE = re.compile(r"^<@!?\d+>\s*")


@dataclass(frozen=True)
class DebateVerdict:
    verdict: str  # needs_work | ok
    critique: str
    maestro_prompt: str
    decisions: list[str] = field(default_factory=list)
    deltas: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.verdict.casefold() == "ok"


def encode_debate_job(focus: str = "") -> str:
    return DEBATE_ENQUEUE_PREFIX + (focus or "").strip()


def parse_debate_job(text: str) -> str | None:
    """Return focus string if ``text`` is a debate job; else None."""
    if not text.startswith(DEBATE_ENQUEUE_PREFIX):
        return None
    return text[len(DEBATE_ENQUEUE_PREFIX) :].strip()


def looks_like_debate_cue(text: str) -> bool:
    """Legacy NL cue detector (unused). Debate is slash ``/debate`` only.

    Kept for unit tests / possible future re-enable. Mentions of ``/debate``
    mid-sentence must NOT match.
    """
    t = _MENTION_RE.sub("", (text or "").strip()).casefold().strip()
    if not t:
        return False
    starts = (
        "/debate",
        "debátelo",
        "debatelo",
        "haz un debate",
        "lanza un debate",
        "run a debate",
        "debate this",
        "debate the plan",
        "debate it",
        "debate with",
        "acta debate",
        "activa debate",
    )
    if any(t.startswith(s) for s in starts):
        return True
    if t in {"debate", "debátelo", "debatelo"}:
        return True
    return False


def debate_focus_from_nl(text: str) -> str:
    """Strip common debate cue phrases; remainder is optional focus."""
    raw = _MENTION_RE.sub("", (text or "").strip()).strip()
    t = raw
    for prefix in (
        "/debate",
        "debátelo con chatgpt",
        "debatelo con chatgpt",
        "debátelo",
        "debatelo",
        "debate this plan",
        "debate the plan",
        "debate this",
        "debate it",
        "debate with chatgpt",
        "haz un debate",
        "lanza un debate",
        "run a debate",
        "activa debate",
    ):
        if t.casefold().startswith(prefix):
            t = t[len(prefix) :].strip(" \t:-,.")
            break
    return t


def is_status_like_bot_message(content: str) -> bool:
    """True for Maestro status / spinner lines (not a plan body)."""
    body = (content or "").strip()
    if not body:
        return True
    head = body.split("\n", 1)[0].casefold()
    if any(head.startswith(p) for p in _STATUS_SKIP_PREFIXES):
        return True
    if "still running" in head or "· starting" in head:
        return True
    # Header-only agent reply (no plan body after the Maestro header line).
    if head.startswith("**maestro"):
        rest = strip_maestro_header(body)
        if not rest.strip():
            return True
    return False


def strip_maestro_header(content: str) -> str:
    """Drop the leading **Maestro /…** header block if present."""
    lines = (content or "").splitlines()
    if lines and lines[0].lstrip().startswith("**Maestro"):
        # Skip header + following blank lines
        i = 1
        while i < len(lines) and not lines[i].strip():
            i += 1
        return "\n".join(lines[i:]).strip()
    return (content or "").strip()


def load_debate_brief_template(prompts_dir: Path) -> str:
    path = prompts_dir / "debate-brief.md"
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return (
        "Write an English debate brief with sections "
        "Topic, Goal, Current plan, Constraints, Decisions so far, "
        "Open questions, Out of scope, Operator focus.\n"
        "Catalog: {{catalog_hint}}\n"
        "Focus: {{focus}}\n"
        "Excerpts:\n{{excerpts}}\n"
    )


def build_debate_brief_prompt(
    *,
    prompts_dir: Path,
    catalog_hint: str,
    focus: str,
    excerpts: str,
) -> str:
    """Fill prompts/debate-brief.md for the persist-chat brief turn."""
    tmpl = load_debate_brief_template(prompts_dir)
    return (
        tmpl.replace("{{catalog_hint}}", (catalog_hint or "_(unbound)_").strip())
        .replace("{{focus}}", (focus or "none").strip() or "none")
        .replace(
            "{{excerpts}}",
            (excerpts or "_(none collected)_").strip() or "_(none collected)_",
        )
    )


def extract_plan_from_brief(brief: str) -> str:
    """Pull the ## Current plan section; else the whole brief."""
    text = strip_maestro_header(brief or "").strip()
    if not text:
        return ""
    m = _PLAN_SECTION_RE.search(text)
    if m:
        return m.group(1).strip()
    return text


def debate_brief_is_actionable(plan: str) -> bool:
    """Preflight: peer must not launch on empty / blocked / status-only plans."""
    p = (plan or "").strip()
    if not p:
        return False
    low = p.casefold()
    if low.startswith("**debate**"):
        return False
    if "blocked: no actionable plan" in low:
        return False
    if low in {"_(empty plan)_", "none", "n/a", "none yet."}:
        return False
    if len(p) < 80:
        return False
    return True


def parse_debate_verdict(stdout: str) -> DebateVerdict | None:
    """Parse peer JSON; None if unusable."""
    raw_text = (stdout or "").strip()
    if not raw_text:
        return None
    try:
        blob = extract_json_text(raw_text)
        data = json.loads(blob)
    except (json.JSONDecodeError, TypeError, ValueError):
        logger.warning("debate peer JSON parse failed len=%s", len(raw_text))
        return None
    if not isinstance(data, dict):
        return None
    verdict = str(data.get("verdict") or "").strip().casefold()
    if verdict not in {"ok", "needs_work"}:
        return None
    critique = str(data.get("critique") or "").strip()
    maestro_prompt = str(data.get("maestro_prompt") or "").strip()
    decisions = _as_str_list(data.get("decisions"))
    deltas = _as_str_list(data.get("deltas"))
    return DebateVerdict(
        verdict=verdict,
        critique=critique,
        maestro_prompt=maestro_prompt,
        decisions=decisions,
        deltas=deltas,
        raw=data,
    )


def _as_str_list(v: Any) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        s = v.strip()
        return [s] if s else []
    if isinstance(v, list):
        out: list[str] = []
        for item in v:
            s = str(item).strip()
            if s:
                out.append(s)
        return out
    return []


def format_final_debate_reply(
    *,
    verdict: DebateVerdict | None,
    plan_current: str,
    rounds_used: int,
    max_rounds: int,
    secret_literals: list[str] | None = None,
) -> str:
    """Operator-facing final message: decisions + plan deltas (not peer dump)."""
    lines: list[str] = [
        f"**Debate finished** · peer rounds {rounds_used}/{max_rounds}",
    ]
    if verdict is None:
        lines.append("Peer returned no usable JSON. Plan left unchanged.")
        return sanitize_for_discord(
            "\n".join(lines), secret_literals=secret_literals
        )

    status = "OK" if verdict.ok else "needs work (cap reached)" if rounds_used >= max_rounds else "needs work"
    lines.append(f"**Verdict:** {status}")

    if verdict.decisions:
        lines.append("")
        lines.append("**Decisions**")
        for d in verdict.decisions:
            lines.append(f"• {d}")
    if verdict.deltas:
        lines.append("")
        lines.append("**Changes to the plan**")
        for d in verdict.deltas:
            lines.append(f"• {d}")
    if not verdict.decisions and not verdict.deltas and verdict.critique:
        lines.append("")
        lines.append("**Summary**")
        lines.append(verdict.critique[:1500])

    plan = (plan_current or "").strip()
    if plan:
        lines.append("")
        lines.append("**Current plan**")
        # Keep Discord-friendly length
        if len(plan) > 3500:
            plan = plan[:3490] + "\n…"
        lines.append(plan)

    return sanitize_for_discord(
        "\n".join(lines), secret_literals=secret_literals
    )


def build_debate_apply_prompt(*, plan: str, feedback: str) -> str:
    """Prompt for the debate-only reviser. The plan text is the whole context."""
    body = (plan or "").strip() or "_(empty plan)_"
    note = (feedback or "").strip() or "Revise the plan using the peer critique."
    return (
        "You are revising one plan inside a debate-only chat.\n"
        "This chat ends when this debate ends. It is not the persist thread.\n"
        "Use only the plan and the peer feedback below. "
        "Do not import any earlier debate or any other topic.\n"
        "Update the plan in your reply. "
        "Do not run fleet changes unless the plan already required them.\n\n"
        "## Plan\n\n"
        f"{body}\n\n"
        "## Peer feedback\n\n"
        f"{note}\n"
    )


def prepare_debate_apply_workspace(debate_workspace: Path) -> Path:
    """Workspace for the reviser, separate from the peer role files."""
    root = debate_workspace / "apply"
    root.mkdir(parents=True, exist_ok=True)
    (root / "AGENTS.md").write_text(
        "# Debate apply\n\n"
        "Revise only the plan in the user message.\n"
        "This chat belongs to the current debate and ends when that debate ends.\n"
        "Do not resume the persist thread and do not carry another topic.\n",
        encoding="utf-8",
    )
    return root


def prepare_debate_workspace(
    *,
    state_dir: Path,
    templates_dir: Path,
    thread_id: int,
) -> Path:
    """Create tmp workspace with AGENTS.md + rules copied from prompts/debate-peer."""
    run_id = uuid4().hex[:10]
    root = state_dir / "debate-tmp" / f"{thread_id}-{run_id}"
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)

    agents_src = templates_dir / "AGENTS.md"
    rule_src = templates_dir / ".cursor" / "rules" / "debate-peer.mdc"
    if not agents_src.is_file():
        raise FileNotFoundError(f"debate template missing: {agents_src}")
    shutil.copy2(agents_src, root / "AGENTS.md")
    rules_dest = root / ".cursor" / "rules"
    rules_dest.mkdir(parents=True, exist_ok=True)
    if rule_src.is_file():
        shutil.copy2(rule_src, rules_dest / "debate-peer.mdc")
    else:
        (rules_dest / "debate-peer.mdc").write_text(
            "---\nalwaysApply: true\n---\n# Debate peer\nSee AGENTS.md.\n",
            encoding="utf-8",
        )
    (root / "prior_critiques.md").write_text("_(none yet)_\n", encoding="utf-8")
    return root


def write_debate_round_files(
    workspace: Path,
    *,
    plan_current: str,
    focus: str,
    round_n: int,
    max_rounds: int,
    catalog_hint: str,
    operator_constraints: str,
    thread_digest: str,
    prior_critiques: list[str],
    secret_literals: list[str] | None = None,
    topic_brief: str = "",
) -> None:
    """Rewrite plan_current.md + INPUT.md for this peer round (scrubbed)."""
    plan = sanitize_for_discord(
        plan_current or "", secret_literals=secret_literals
    ).strip()
    if not plan:
        plan = "_(empty plan)_"
    (workspace / "plan_current.md").write_text(plan + "\n", encoding="utf-8")

    prior_block = "\n\n".join(
        f"### Round {i}\n{c}" for i, c in enumerate(prior_critiques, start=1)
    ) or "_(none — round 1)_"
    (workspace / "prior_critiques.md").write_text(prior_block + "\n", encoding="utf-8")

    focus_s = sanitize_for_discord(
        focus or "", secret_literals=secret_literals
    ).strip() or "_(empty — debate the current plan)_"
    digest = sanitize_for_discord(
        thread_digest or "", secret_literals=secret_literals
    ).strip() or "_(none)_"
    constraints = sanitize_for_discord(
        operator_constraints or "", secret_literals=secret_literals
    ).strip() or "_(none stated)_"
    hint = sanitize_for_discord(
        catalog_hint or "", secret_literals=secret_literals
    ).strip() or "_(unbound)_"
    brief = sanitize_for_discord(
        topic_brief or "", secret_literals=secret_literals
    ).strip() or "_(no Maestro brief)_"

    input_md = f"""# Debate round input (scrubbed)

## Meta

- round: {round_n} / {max_rounds}
- trigger: `/debate`
- catalog_hint: {hint}
- focus: {focus_s}

## Your role

You are the ephemeral debate peer. Maestro already prepared an English topic brief
for you. Critique and refine the plan; do not re-ask for Discord history.

## Topic brief (English, authored by Maestro)

{brief}

## Operator constraints (non-secret)

{constraints}

## Thread digest (short)

{digest}

## Plan

See `plan_current.md` (Current plan extracted from the brief; may be revised across rounds).

## Prior critiques

See `prior_critiques.md`.
"""
    (workspace / "INPUT.md").write_text(input_md, encoding="utf-8")


def cleanup_debate_workspace(workspace: Path | None) -> None:
    if workspace is None:
        return
    try:
        if workspace.is_dir() and "debate-tmp" in workspace.parts:
            shutil.rmtree(workspace, ignore_errors=True)
    except OSError as e:
        logger.warning("debate tmp cleanup failed path=%s err=%s", workspace, e)


_CONSTRAINT_RE = re.compile(
    r"(?i)(confirm before|nunca |never |do not |don't |no secrets|sin secretos|"
    r"no reiniciar|without confirm|ask before)"
)


def extract_constraints_hint(plan_text: str) -> str:
    """Pull simple constraint lines from the plan body (best-effort)."""
    lines = []
    for line in (plan_text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if _CONSTRAINT_RE.search(s) or s.casefold().startswith("constraint"):
            lines.append(s.lstrip("-*• ").strip())
    return "\n".join(lines[:12])

"""Durable Maestro schedules: registry + next-run math + envelopes + signals.

Owned by ``maestro.service`` (asyncio ticker). Not Sentinel ``/loop``.
See Redmine #8524.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

logger = logging.getLogger(__name__)

SCHEDULE_JOB_PREFIX = "__MAESTRO_SCHEDULE__:"
DONE_TOKEN = "SCHEDULE_DONE"
STOP_TOKEN = "SCHEDULE_STOP"

Status = Literal["active", "paused", "running", "error"]
WhenKind = Literal["every", "at", "in", "on"]
ActionKind = Literal["discord_post", "redmine_note", "script", "thread_prompt"]

_INTERVAL_RE = re.compile(
    r"^(?:(?P<d>\d+)\s*d)?(?:(?P<h>\d+)\s*h)?(?:(?P<m>\d+)\s*m)?$",
    re.IGNORECASE,
)
_HOW_EVERY_RE = re.compile(
    r"how\s*:\s*every\b|(?:^|\s)every\b",
    re.IGNORECASE,
)
_TOKEN_LINE_RE = re.compile(
    rf"^\s*({DONE_TOKEN}|{STOP_TOKEN})\s*$",
    re.MULTILINE,
)

_DOW = {
    "mon": 0,
    "tue": 1,
    "wed": 2,
    "thu": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().isoformat()


def parse_utc(raw: str | None) -> datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_interval(spec: str) -> timedelta:
    """Parse ``30m``, ``6h``, ``1d``, ``1d2h``, ``2h30m``."""
    text = (spec or "").strip().casefold().replace(" ", "")
    if not text:
        raise ValueError("empty interval")
    # allow bare forms like 30m / 6h / 7d
    m = _INTERVAL_RE.match(text)
    if not m or not any(m.group(g) for g in ("d", "h", "m")):
        raise ValueError(f"bad interval: {spec!r}")
    days = int(m.group("d") or 0)
    hours = int(m.group("h") or 0)
    minutes = int(m.group("m") or 0)
    if days == 0 and hours == 0 and minutes == 0:
        raise ValueError(f"zero interval: {spec!r}")
    return timedelta(days=days, hours=hours, minutes=minutes)


def parse_how(how: str) -> dict[str, Any]:
    """Parse canonical how string into a ``when`` dict.

    Examples:
      every m:30 | every 30m | every h:6
      at h:9 m:0 | at dow:mon h:9 m:0
      in d:10 | in 10d
      on 2026-12-01T09:00
    """
    raw = (how or "").strip()
    if not raw:
        raise ValueError("empty how")
    text = raw
    if text.casefold().startswith("how:"):
        text = text[4:].strip()

    # on <iso>
    m_on = re.match(r"^on\s+(\S+)$", text, re.IGNORECASE)
    if m_on:
        dt = parse_utc(m_on.group(1))
        if dt is None:
            raise ValueError(f"bad on timestamp: {m_on.group(1)!r}")
        return {"kind": "on", "at": dt.isoformat()}

    # in …
    m_in = re.match(r"^in\s+(.+)$", text, re.IGNORECASE)
    if m_in:
        body = m_in.group(1).strip()
        # in d:10 / in m:30,h:0
        kv = _parse_kv(body)
        if kv:
            parts = []
            if "d" in kv:
                parts.append(f"{kv['d']}d")
            if "h" in kv:
                parts.append(f"{kv['h']}h")
            if "m" in kv:
                parts.append(f"{kv['m']}m")
            if not parts:
                raise ValueError(f"bad in how: {how!r}")
            spec = "".join(parts)
        else:
            spec = body.replace(",", "").replace(" ", "")
        # validate
        parse_interval(spec)
        return {"kind": "in", "in": spec}

    # every …
    m_every = re.match(r"^every\s+(.+)$", text, re.IGNORECASE)
    if m_every:
        body = m_every.group(1).strip()
        kv = _parse_kv(body)
        if kv:
            parts = []
            if int(kv.get("d") or 0):
                parts.append(f"{kv['d']}d")
            if int(kv.get("h") or 0):
                parts.append(f"{kv['h']}h")
            if int(kv.get("m") or 0):
                parts.append(f"{kv['m']}m")
            if not parts:
                raise ValueError(f"bad every how: {how!r}")
            spec = "".join(parts)
        else:
            spec = body.replace(",", "").replace(" ", "")
        parse_interval(spec)
        return {"kind": "every", "every": spec}

    # at …
    m_at = re.match(r"^at\s+(.+)$", text, re.IGNORECASE)
    if m_at:
        kv = _parse_kv(m_at.group(1).strip())
        if not kv:
            raise ValueError(f"bad at how: {how!r}")
        hh = int(kv.get("h") if "h" in kv else kv.get("hh") or 0)
        mm = int(kv.get("m") if "m" in kv else kv.get("mm") or 0)
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            raise ValueError(f"bad at time: {how!r}")
        out: dict[str, Any] = {
            "kind": "at",
            "time": f"{hh:02d}:{mm:02d}",
        }
        if "dow" in kv:
            dow = str(kv["dow"]).casefold()[:3]
            if dow not in _DOW:
                raise ValueError(f"bad dow: {kv['dow']!r}")
            out["dow"] = dow
        return out

    raise ValueError(f"unrecognized how: {how!r}")


def _parse_kv(body: str) -> dict[str, str]:
    """Parse ``m:30,h:0,d:0`` or ``m:30 h:0`` into a dict."""
    out: dict[str, str] = {}
    for part in re.split(r"[\s,]+", body.strip()):
        if not part or ":" not in part:
            continue
        k, v = part.split(":", 1)
        k = k.strip().casefold()
        v = v.strip()
        if k and v:
            out[k] = v
    return out


def compute_next_run(
    when: dict[str, Any],
    *,
    now: datetime | None = None,
    from_last: datetime | None = None,
) -> datetime:
    """Compute next UTC fire time from a parsed ``when`` dict."""
    ref = now or utc_now()
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    kind = str(when.get("kind") or "").casefold()

    if kind == "every":
        delta = parse_interval(str(when.get("every") or ""))
        base = from_last or ref
        return base + delta

    if kind == "in":
        delta = parse_interval(str(when.get("in") or ""))
        return ref + delta

    if kind == "on":
        dt = parse_utc(str(when.get("at") or ""))
        if dt is None:
            raise ValueError("on missing at")
        return dt

    if kind == "at":
        time_s = str(when.get("time") or "00:00")
        hh_s, mm_s = time_s.split(":", 1)
        hh, mm = int(hh_s), int(mm_s)
        dow_raw = when.get("dow")
        candidate = ref.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if dow_raw:
            target = _DOW[str(dow_raw).casefold()[:3]]
            days_ahead = (target - candidate.weekday()) % 7
            if days_ahead == 0 and candidate <= ref:
                days_ahead = 7
            return candidate + timedelta(days=days_ahead)
        if candidate <= ref:
            candidate += timedelta(days=1)
        return candidate

    raise ValueError(f"unknown when kind: {kind!r}")


def how_from_when(when: dict[str, Any]) -> str:
    kind = str(when.get("kind") or "").casefold()
    if kind == "every":
        return f"every {when.get('every')}"
    if kind == "in":
        return f"in {when.get('in')}"
    if kind == "on":
        return f"on {when.get('at')}"
    if kind == "at":
        parts = ["at"]
        if when.get("dow"):
            parts.append(f"dow:{when['dow']}")
        time_s = str(when.get("time") or "00:00")
        hh, mm = time_s.split(":", 1)
        parts.append(f"h:{int(hh)}")
        parts.append(f"m:{int(mm)}")
        return " ".join(parts)
    return kind


@dataclass
class ScheduleRecord:
    id: str
    name: str
    enabled: bool
    status: Status
    tz: str
    how: str
    when: dict[str, Any]
    action: dict[str, Any]
    until: dict[str, Any] | None
    last_run_at: str | None
    next_run_at: str | None
    running_since: str | None
    created_by: int
    created_at: str
    run_count: int = 0
    last_error: str | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ScheduleRecord:
        until_raw = raw.get("until")
        until = until_raw if isinstance(until_raw, dict) else None
        status = str(raw.get("status") or "active").casefold()
        if status not in {"active", "paused", "running", "error"}:
            status = "active"
        return cls(
            id=str(raw["id"]),
            name=str(raw.get("name") or raw["id"]),
            enabled=bool(raw.get("enabled", True)),
            status=status,  # type: ignore[arg-type]
            tz=str(raw.get("tz") or "UTC"),
            how=str(raw.get("how") or ""),
            when=dict(raw.get("when") or {}),
            action=dict(raw.get("action") or {}),
            until=until,
            last_run_at=raw.get("last_run_at"),
            next_run_at=raw.get("next_run_at"),
            running_since=raw.get("running_since"),
            created_by=int(raw.get("created_by") or 0),
            created_at=str(raw.get("created_at") or utc_now_iso()),
            run_count=int(raw.get("run_count") or 0),
            last_error=raw.get("last_error"),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def new_schedule_id(prefix: str = "sched") -> str:
    return f"{prefix}-{secrets.token_hex(3)}"


def encode_schedule_job(schedule_id: str, prompt: str) -> str:
    return f"{SCHEDULE_JOB_PREFIX}{schedule_id}\n{prompt}"


def parse_schedule_job(text: str) -> tuple[str, str] | None:
    """Return (schedule_id, prompt) if text is a schedule inject job."""
    if not (text or "").startswith(SCHEDULE_JOB_PREFIX):
        return None
    rest = text[len(SCHEDULE_JOB_PREFIX) :]
    if "\n" in rest:
        sid, prompt = rest.split("\n", 1)
    else:
        sid, prompt = rest, ""
    sid = sid.strip()
    if not sid:
        return None
    return sid, prompt


def parse_schedule_signals(text: str) -> Literal["done", "stop"] | None:
    """Find DONE/STOP tokens on their own lines. STOP wins if both present."""
    found: list[str] = []
    for m in _TOKEN_LINE_RE.finditer(text or ""):
        found.append(m.group(1))
    if STOP_TOKEN in found:
        return "stop"
    if DONE_TOKEN in found:
        return "done"
    return None


def extract_signal_reason(text: str, signal: Literal["done", "stop"]) -> str:
    token = DONE_TOKEN if signal == "done" else STOP_TOKEN
    lines = (text or "").splitlines()
    for i, line in enumerate(lines):
        if line.strip() == token:
            # next non-empty line as reason
            for nxt in lines[i + 1 :]:
                s = nxt.strip()
                if s and s not in {DONE_TOKEN, STOP_TOKEN}:
                    return s[:200]
            return ""
    return ""


def build_envelope(
    rec: ScheduleRecord,
    *,
    run_n: int | None = None,
) -> str:
    """Kind-specific mini-prompt prepended by the bot runtime."""
    kind = str(rec.when.get("kind") or "").casefold()
    until = rec.until or {}
    token = str(until.get("token") or DONE_TOKEN)
    max_runs = until.get("max_runs")
    run_disp = run_n if run_n is not None else rec.run_count + 1
    max_disp = str(max_runs) if max_runs else "∞"

    if kind == "every":
        body = (
            "This prompt was auto-injected by the Maestro bot runtime "
            "(schedule interval: every). Do the operator task below. "
            f"If the watch goal is met, end your reply with a line that is "
            f"exactly `{token}`, then one short reason. "
            f"If the problem is already resolved but this schedule should stop "
            f"early, end with exactly `{STOP_TOKEN}`, then one short reason. "
            "You must emit that token when stopping. The bot runtime will delete "
            "the schedule and post the Discord notice after it reads your reply. "
            "Do not edit `data/schedules/registry.json` yourself and do not post "
            "the stop alert yourself."
        )
    elif kind == "at":
        body = (
            "This prompt was auto-injected by the Maestro bot runtime "
            "(schedule clock: at). One due fire for this clock time; the series "
            "continues unless you end with exactly "
            f"`{STOP_TOKEN}` (cancel the whole series), then one short reason. "
            "You must emit that token when cancelling. The bot runtime will delete "
            "the schedule and post the Discord notice after it reads your reply. "
            f"Do not emit `{DONE_TOKEN}` unless the operator text defines a finite "
            "watch. Do not edit the registry or post the stop alert yourself."
        )
    else:
        # in / on one-shot
        body = (
            "This prompt was auto-injected by the Maestro bot runtime "
            "(schedule one-shot: in/on). After this run the bot runtime removes "
            "the schedule automatically. Focus on the operator task. Emit "
            f"`{STOP_TOKEN}` only to abort before acting, with one short reason. "
            "Do not edit the registry yourself."
        )

    meta = (
        f"Schedule id: `{rec.id}` · name: `{rec.name}` · how: `{rec.how}` · "
        f"run: {run_disp}/{max_disp} · next_run_at: {rec.next_run_at or 'n/a'}"
    )
    return (
        "### Maestro schedule (auto-injected)\n"
        f"{body}\n\n"
        f"{meta}\n"
        f"Done signal (if finished): reply with exactly `{token}` on its own line.\n"
        f"Stop signal (cancel series / early end): reply with exactly `{STOP_TOKEN}` "
        "on its own line, then one short reason.\n\n"
        "### Operator prompt\n"
    )


def build_thread_prompt(rec: ScheduleRecord) -> str:
    operator = str((rec.action or {}).get("prompt") or "").strip()
    return build_envelope(rec) + operator


def resolve_script_path(repo_root: Path, raw: str) -> Path:
    """Allow only scripts under ``scripts/schedules/``."""
    text = (raw or "").strip()
    if not text:
        raise ValueError("empty script path")
    root = (repo_root / "scripts" / "schedules").resolve()
    candidate = Path(text)
    if candidate.is_absolute():
        candidate = candidate.resolve()
    else:
        p = text.replace("\\", "/")
        if p.startswith("scripts/schedules/"):
            p = p[len("scripts/schedules/") :]
        candidate = (root / p).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as e:
        raise ValueError(f"script not under scripts/schedules/: {raw}") from e
    if not candidate.is_file():
        raise ValueError(f"script not found: {candidate}")
    if candidate.suffix not in {".py", ".sh"}:
        raise ValueError(f"script type not allowed: {candidate.suffix}")
    return candidate


def until_expired(rec: ScheduleRecord, *, now: datetime | None = None) -> str | None:
    """Return reason if until ceiling hit, else None."""
    until = rec.until or {}
    ref = now or utc_now()
    max_runs = until.get("max_runs")
    if max_runs is not None:
        try:
            if rec.run_count >= int(max_runs):
                return f"max_runs={max_runs}"
        except (TypeError, ValueError):
            pass
    after = parse_utc(str(until.get("after") or "") or None)
    if after is not None and ref >= after:
        return f"after={after.isoformat()}"
    return None


class ScheduleStore:
    def __init__(self, path: Path, *, runs_path: Path | None = None) -> None:
        self.path = path
        self.runs_path = runs_path or (path.parent / "runs.jsonl")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._items: dict[str, ScheduleRecord] = {}
        self.load()

    def load(self) -> None:
        if not self.path.is_file():
            self._items = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("schedules load failed: %s", e)
            self._items = {}
            return
        items = raw.get("schedules") if isinstance(raw, dict) else None
        out: dict[str, ScheduleRecord] = {}
        if isinstance(items, list):
            for v in items:
                if not isinstance(v, dict):
                    continue
                try:
                    rec = ScheduleRecord.from_dict(v)
                    out[rec.id] = rec
                except (KeyError, TypeError, ValueError) as e:
                    logger.warning("skip bad schedule: %s", e)
        elif isinstance(items, dict):
            for k, v in items.items():
                if not isinstance(v, dict):
                    continue
                try:
                    rec = ScheduleRecord.from_dict({**v, "id": v.get("id") or k})
                    out[rec.id] = rec
                except (KeyError, TypeError, ValueError) as e:
                    logger.warning("skip bad schedule %s: %s", k, e)
        self._items = out

    def save(self) -> None:
        payload = {
            "version": 1,
            "updated_at": utc_now_iso(),
            "schedules": [r.to_dict() for r in sorted(self._items.values(), key=lambda x: x.id)],
        }
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            dir=str(self.path.parent),
            prefix=".schedules.",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                fp.write(text)
                fp.flush()
                os.fsync(fp.fileno())
            os.replace(tmp, self.path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def append_run(
        self,
        *,
        schedule_id: str,
        trigger: str,
        outcome: str,
        detail: str = "",
    ) -> None:
        line = {
            "ts": utc_now_iso(),
            "id": schedule_id,
            "trigger": trigger,
            "outcome": outcome,
            "detail": (detail or "")[:500],
        }
        self.runs_path.parent.mkdir(parents=True, exist_ok=True)
        with self.runs_path.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(line, ensure_ascii=False) + "\n")

    def get(self, schedule_id: str) -> ScheduleRecord | None:
        return self._items.get(schedule_id)

    def list(self) -> list[ScheduleRecord]:
        return sorted(self._items.values(), key=lambda r: r.id)

    def upsert(self, rec: ScheduleRecord) -> None:
        self._items[rec.id] = rec
        self.save()

    def remove(self, schedule_id: str) -> ScheduleRecord | None:
        rec = self._items.pop(schedule_id, None)
        if rec is not None:
            self.save()
        return rec

    def remove_for_thread(self, thread_id: int | str) -> list[ScheduleRecord]:
        tid = str(thread_id)
        removed: list[ScheduleRecord] = []
        for sid, rec in list(self._items.items()):
            action = rec.action or {}
            if str(action.get("kind") or "") != "thread_prompt":
                continue
            if str(action.get("thread_id") or "") == tid:
                removed.append(self._items.pop(sid))
        if removed:
            self.save()
        return removed

    def due(self, *, now: datetime | None = None) -> list[ScheduleRecord]:
        ref = now or utc_now()
        out: list[ScheduleRecord] = []
        for rec in self._items.values():
            if not rec.enabled or rec.status not in {"active", "error"}:
                continue
            if rec.status == "running":
                continue
            nxt = parse_utc(rec.next_run_at)
            if nxt is None or nxt <= ref:
                out.append(rec)
        out.sort(key=lambda r: parse_utc(r.next_run_at) or datetime.min.replace(tzinfo=timezone.utc))
        return out

    def recover_stale_running(self, *, max_age_seconds: float = 7200.0) -> int:
        """Clear stale running flags after restart / crash."""
        ref = utc_now()
        n = 0
        for rec in self._items.values():
            if rec.status != "running":
                continue
            since = parse_utc(rec.running_since)
            age = (ref - since).total_seconds() if since else max_age_seconds + 1
            if age >= max_age_seconds:
                rec.status = "active"
                rec.running_since = None
                rec.last_error = "recovered stale running after restart"
                n += 1
        if n:
            self.save()
        return n


def resolve_discord_post_guild_id(
    *,
    explicit: int | None,
    source_guild_id: int | None,
    allowed_guild_ids: frozenset[int] | set[int] | tuple[int, ...] | None,
) -> int | None:
    """Pick guild_id for discord_post: explicit wins, else source listen guild.

    ``source_guild_id`` is the Discord guild where the operator asked (slash /
    NL / persist thread). Only accepted when it is a configured Maestro home.
    """
    if explicit is not None:
        try:
            gid = int(explicit)
        except (TypeError, ValueError):
            return None
        return gid if gid > 0 else None
    if source_guild_id is None:
        return None
    try:
        gid = int(source_guild_id)
    except (TypeError, ValueError):
        return None
    if gid <= 0:
        return None
    if allowed_guild_ids is not None and gid not in {int(x) for x in allowed_guild_ids}:
        return None
    return gid


def build_action(
    *,
    action_kind: str,
    text: str = "",
    thread_id: str = "",
    issue_id: int | None = None,
    script: str = "",
    guild_id: int | None = None,
    repo_root: Path | None = None,
    allowed_guild_ids: frozenset[int] | set[int] | tuple[int, ...] | None = None,
) -> dict[str, Any]:
    """Build a validated action dict or raise ValueError."""
    kind = (action_kind or "").strip().casefold()
    if kind == "thread_prompt":
        tid = (thread_id or "").strip()
        if not tid:
            raise ValueError(
                "thread_prompt needs thread_id (persist Discord thread)"
            )
        if not (text or "").strip():
            raise ValueError("thread_prompt needs text/prompt")
        return {
            "kind": "thread_prompt",
            "thread_id": tid,
            "prompt": text.strip(),
        }
    if kind == "discord_post":
        if not (text or "").strip():
            raise ValueError("discord_post needs text")
        out: dict[str, Any] = {
            "kind": "discord_post",
            "channel": "home",
            "text": text.strip(),
        }
        if guild_id is not None:
            try:
                gid = int(guild_id)
            except (TypeError, ValueError) as e:
                raise ValueError(f"bad guild_id: {guild_id!r}") from e
            if gid <= 0:
                raise ValueError(f"bad guild_id: {guild_id!r}")
            if allowed_guild_ids is not None and gid not in {
                int(x) for x in allowed_guild_ids
            }:
                raise ValueError(
                    f"guild_id {gid} is not a configured Maestro home"
                )
            out["guild_id"] = gid
        return out
    if kind == "redmine_note":
        if not (text or "").strip():
            raise ValueError("redmine_note needs text")
        return {
            "kind": "redmine_note",
            "issue_id": int(issue_id or 8066),
            "text": text.strip(),
        }
    if kind == "script":
        if not (script or "").strip():
            raise ValueError("script needs path under scripts/schedules/")
        if repo_root is not None:
            resolve_script_path(repo_root, script.strip())
        return {"kind": "script", "script": script.strip()}
    raise ValueError(f"unknown action: {kind!r}")


def create_schedule(
    store: ScheduleStore,
    *,
    name: str,
    how: str,
    action_kind: str,
    text: str = "",
    thread_id: str = "",
    issue_id: int | None = None,
    script: str = "",
    guild_id: int | None = None,
    max_runs: int | None = None,
    after: str = "",
    created_by: int = 0,
    repo_root: Path | None = None,
    min_interval_seconds: int = 60,
    allowed_guild_ids: frozenset[int] | set[int] | tuple[int, ...] | None = None,
) -> ScheduleRecord:
    """Parse how + action, persist, append run log. Raises ValueError."""
    when = parse_how(how)
    if when.get("kind") == "every":
        delta = parse_interval(str(when.get("every") or ""))
        if delta.total_seconds() < int(min_interval_seconds):
            raise ValueError(
                f"every interval below min {min_interval_seconds}s"
            )
    action_obj = build_action(
        action_kind=action_kind,
        text=text,
        thread_id=thread_id,
        issue_id=issue_id,
        script=script,
        guild_id=guild_id,
        repo_root=repo_root,
        allowed_guild_ids=allowed_guild_ids,
    )
    until: dict[str, Any] | None = None
    if max_runs is not None or (after or "").strip():
        until = {"kind": "signal", "token": DONE_TOKEN}
        if max_runs is not None:
            until["max_runs"] = int(max_runs)
        if (after or "").strip():
            dt = parse_utc(after.strip())
            if dt is None:
                raise ValueError(f"bad after ISO: {after!r}")
            until["after"] = dt.isoformat()
    elif action_obj.get("kind") == "thread_prompt":
        until = {"kind": "signal", "token": DONE_TOKEN, "max_runs": 48}

    nxt = compute_next_run(when, now=utc_now())
    sid = new_schedule_id()
    rec = ScheduleRecord(
        id=sid,
        name=(name or sid).strip()[:80] or sid,
        enabled=True,
        status="active",
        tz="UTC",
        how=how_from_when(when),
        when=when,
        action=action_obj,
        until=until,
        last_run_at=None,
        next_run_at=nxt.isoformat(),
        running_since=None,
        created_by=int(created_by or 0),
        created_at=utc_now_iso(),
    )
    store.upsert(rec)
    store.append_run(
        schedule_id=sid, trigger="manual", outcome="ok", detail="created"
    )
    return rec

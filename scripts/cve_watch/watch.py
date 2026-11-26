"""CVE watch Phase A: cvelistV5 radar + SQLite + optional Discord notice."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cvelist_v5 import (
    SOURCE,
    DeltaItem,
    extract_cvss,
    fetch_cve_record,
    fetch_delta,
    fetch_delta_log,
    parse_delta_items,
    parse_iso,
)
from notify import post_cve_notice
from store import Store, process_lock

HOURS_24 = 24 * 3600


@dataclass
class RunStats:
    delta_items: int = 0
    fetched_records: int = 0
    stored: int = 0
    suppressed: int = 0
    pending_new: int = 0
    would_notify: list[str] = field(default_factory=list)
    notified: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    bootstrap: bool = False
    t0: str | None = None
    dry_run: bool = True
    notes: list[str] = field(default_factory=list)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def ensure_t0(store: Store) -> tuple[str, bool]:
    """Return (t0_iso, created_now)."""
    existing = store.get_meta("t0")
    if existing:
        return existing, False
    t0 = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    store.set_meta("t0", t0)
    store.set_meta("monitoring_started_at", t0)
    return t0, True


def _eligible_for_notify(
    *,
    state: str,
    date_published: str | None,
    t0_ts: float,
    now_ts: float,
) -> tuple[bool, str]:
    if state != "PUBLISHED":
        return False, f"state={state}"
    pub_ts = parse_iso(date_published)
    if pub_ts is None:
        return False, "missing datePublished"
    # Silent baseline: publication in the 24h before T0 → store only
    if pub_ts < t0_ts - HOURS_24:
        return False, "published_before_baseline_window"
    if pub_ts < t0_ts:
        return False, "baseline_pre_t0"
    if pub_ts > now_ts + 3600:
        return False, "published_in_future"
    return True, "eligible"


def process_delta_items(
    store: Store,
    items: list[DeltaItem],
    *,
    t0: str,
    dry_run: bool,
    repo_root: Path,
    stats: RunStats,
    send_notifications: bool,
) -> None:
    t0_ts = parse_iso(t0) or time.time()
    now_ts = time.time()

    for item in items:
        stats.delta_items += 1
        try:
            record = fetch_cve_record(item)
        except Exception as e:  # noqa: BLE001 — collect and continue
            stats.errors.append(f"{item.cve_id}: fetch failed: {e}")
            continue
        stats.fetched_records += 1

        eligible, why = _eligible_for_notify(
            state=record.state,
            date_published=record.date_published,
            t0_ts=t0_ts,
            now_ts=now_ts,
        )
        notify_status = store.upsert_cve_observation(
            cve_id=record.cve_id,
            state=record.state,
            date_published=record.date_published,
            source=SOURCE,
            source_url=record.source_url,
            date_updated=record.date_updated,
            payload=record.payload,
            eligible_for_notify=eligible,
        )
        stats.stored += 1
        if notify_status == "suppressed":
            stats.suppressed += 1
            continue
        if notify_status != "pending":
            continue

        stats.pending_new += 1
        if not send_notifications:
            # bootstrap / store-only pass
            if not eligible:
                store.mark_notify(record.cve_id, "suppressed")
            continue

        # Only notify if still eligible under policy
        if not eligible:
            store.mark_notify(record.cve_id, "suppressed")
            stats.suppressed += 1
            stats.notes.append(f"{record.cve_id}: pending→suppressed ({why})")
            continue

        result = post_cve_notice(
            record.cve_id,
            repo_root=repo_root,
            dry_run=dry_run,
            assigner=record.assigner,
            cvss_score=record.cvss_score,
            cvss_severity=record.cvss_severity,
        )
        if not dry_run:
            # gentle spacing so Discord burst rate limits are less likely
            time.sleep(0.6)
        if dry_run:
            stats.would_notify.append(record.cve_id)
            # dry-run does not mark sent
            stats.notes.append(
                f"dry-run would post: {result.message} ({result.reason})"
            )
            continue

        if result.skipped:
            stats.errors.append(f"{record.cve_id}: notify skipped: {result.reason}")
            continue
        if result.ok:
            store.mark_notify(record.cve_id, "sent", result.message_id)
            stats.notified.append(record.cve_id)
        else:
            # keep pending for retry; ambiguous timeout path → uncertain
            if "timeout" in result.reason.lower() or "transport" in result.reason.lower():
                store.mark_notify(record.cve_id, "uncertain")
            stats.errors.append(f"{record.cve_id}: notify failed: {result.reason}")


def run_bootstrap_baseline(store: Store, t0: str, stats: RunStats) -> None:
    """Store records from deltaLog in the 24h before T0 without notifying."""
    stats.bootstrap = True
    stats.notes.append("bootstrap: loading deltaLog for silent 24h baseline")
    try:
        log = fetch_delta_log()
    except Exception as e:  # noqa: BLE001
        stats.errors.append(f"deltaLog fetch failed: {e}")
        return

    t0_ts = parse_iso(t0) or time.time()
    window_start = t0_ts - HOURS_24
    batches = 0
    items: list[DeltaItem] = []
    oldest_ft: str | None = None
    newest_ft: str | None = None

    for batch in log:
        if not isinstance(batch, dict):
            continue
        ft = batch.get("fetchTime")
        ft_ts = parse_iso(ft if isinstance(ft, str) else None)
        if ft_ts is None:
            continue
        if oldest_ft is None or (isinstance(ft, str) and ft < oldest_ft):
            oldest_ft = ft if isinstance(ft, str) else oldest_ft
        if newest_ft is None or (isinstance(ft, str) and ft > newest_ft):
            newest_ft = ft if isinstance(ft, str) else newest_ft
        # Keep batches that overlap [T0-24h, T0)
        if ft_ts < window_start or ft_ts >= t0_ts:
            continue
        batches += 1
        items.extend(parse_delta_items(batch))

    if oldest_ft and parse_iso(oldest_ft) is not None:
        if parse_iso(oldest_ft) > window_start:
            stats.notes.append(
                f"recovery gap: deltaLog oldest fetchTime={oldest_ft} "
                f"does not reach T0-24h; baseline may be incomplete"
            )

    # Deduplicate by cve_id keeping last occurrence
    by_id: dict[str, DeltaItem] = {}
    for it in items:
        by_id[it.cve_id] = it
    unique = list(by_id.values())
    stats.notes.append(
        f"bootstrap: {batches} batches, {len(unique)} unique CVE refs "
        f"(log span {oldest_ft} -> {newest_ft})"
    )

    # Cap baseline fetches for Phase A practicality (newest first)
    unique.sort(key=lambda x: x.date_updated or "", reverse=True)
    max_baseline = 80
    if len(unique) > max_baseline:
        stats.notes.append(
            f"bootstrap: capping record downloads at {max_baseline}/{len(unique)}"
        )
        unique = unique[:max_baseline]

    process_delta_items(
        store,
        unique,
        t0=t0,
        dry_run=True,
        repo_root=_repo_root(),
        stats=stats,
        send_notifications=False,
    )
    store.set_source_state(
        f"{SOURCE}:recovery",
        {
            "bootstrap_done": True,
            "t0": t0,
            "batches": batches,
            "unique_refs": len(by_id),
            "downloaded": len(unique),
            "oldest_fetchTime": oldest_ft,
            "newest_fetchTime": newest_ft,
        },
    )


def run_once(
    *,
    db_path: Path,
    dry_run: bool = True,
    skip_bootstrap: bool = False,
) -> RunStats:
    stats = RunStats(dry_run=dry_run)
    store = Store(db_path)
    store.init()
    lock_path = db_path.with_suffix(db_path.suffix + ".lock")

    with process_lock(lock_path) as got:
        if not got:
            stats.errors.append(f"process lock busy: {lock_path}")
            return stats

        t0, created = ensure_t0(store)
        stats.t0 = t0
        if created:
            stats.notes.append(f"T0 established at {t0}")

        recovery = store.get_source_state(f"{SOURCE}:recovery")
        if not skip_bootstrap and not recovery.get("bootstrap_done"):
            run_bootstrap_baseline(store, t0, stats)
        elif skip_bootstrap:
            stats.notes.append("bootstrap skipped (--skip-bootstrap)")

        # Latest delta poll
        state = store.get_source_state(f"{SOURCE}:latest")
        etag = state.get("etag")
        try:
            delta, new_etag = fetch_delta(etag=etag if isinstance(etag, str) else None)
        except Exception as e:  # noqa: BLE001
            stats.errors.append(f"delta fetch failed: {e}")
            return stats

        if delta is None:
            stats.notes.append("delta: HTTP 304 not modified")
        else:
            items = parse_delta_items(delta)
            stats.notes.append(
                f"delta fetchTime={delta.get('fetchTime')} "
                f"changes={delta.get('numberOfChanges')} items={len(items)}"
            )

            # Persist checkpoint only after successful processing of listed items
            process_delta_items(
                store,
                items,
                t0=t0,
                dry_run=dry_run,
                repo_root=_repo_root(),
                stats=stats,
                send_notifications=True,
            )

            if not stats.errors or stats.fetched_records == len(items):
                store.set_source_state(
                    f"{SOURCE}:latest",
                    {
                        "fetchTime": delta.get("fetchTime"),
                        "etag": new_etag,
                        "numberOfChanges": delta.get("numberOfChanges"),
                        "processed_items": len(items),
                    },
                )
            else:
                stats.notes.append(
                    "latest checkpoint not advanced (incomplete record downloads)"
                )

        # Retry any CVE left pending (e.g. prior Discord 429), even on 304
        flush_pending_notifications(
            store,
            dry_run=dry_run,
            repo_root=_repo_root(),
            stats=stats,
        )

        counts = store.counts()
        stats.notes.append(f"db counts: {counts}")
        return stats


def flush_pending_notifications(
    store: Store,
    *,
    dry_run: bool,
    repo_root: Path,
    stats: RunStats,
) -> None:
    """Send Discord notices for CVE rows still in notify_status=pending."""
    pending = store.list_pending()
    if not pending:
        return
    stats.notes.append(f"flush pending: {len(pending)}")
    for cve_id in pending:
        payload = store.payload_for(cve_id) or {}
        score, sev = extract_cvss(payload)
        result = post_cve_notice(
            cve_id,
            repo_root=repo_root,
            dry_run=dry_run,
            assigner=store.assigner_for(cve_id),
            cvss_score=score,
            cvss_severity=sev,
        )
        if not dry_run:
            time.sleep(0.6)
        if dry_run:
            stats.would_notify.append(cve_id)
            stats.notes.append(f"dry-run would post pending: {result.message}")
            continue
        if result.skipped:
            stats.errors.append(f"{cve_id}: notify skipped: {result.reason}")
            continue
        if result.ok:
            store.mark_notify(cve_id, "sent", result.message_id)
            stats.notified.append(cve_id)
        else:
            if "timeout" in result.reason.lower() or "transport" in result.reason.lower():
                store.mark_notify(cve_id, "uncertain")
            stats.errors.append(f"{cve_id}: notify failed: {result.reason}")


def stats_to_dict(stats: RunStats) -> dict[str, Any]:
    return {
        "dry_run": stats.dry_run,
        "bootstrap": stats.bootstrap,
        "t0": stats.t0,
        "delta_items": stats.delta_items,
        "fetched_records": stats.fetched_records,
        "stored": stats.stored,
        "suppressed": stats.suppressed,
        "pending_new": stats.pending_new,
        "would_notify": stats.would_notify,
        "notified": stats.notified,
        "errors": stats.errors,
        "notes": stats.notes,
    }

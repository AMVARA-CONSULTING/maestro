# CVE watch — Phase A (PoC)

Standalone radar for **new** CVE List V5 publications. Not part of the Maestro
Discord daemon yet. No GitHub Advisories in Phase A. No fleet match (Phase B).

## What it does

1. Sets monitoring start `T0` on first run.
2. Optional silent baseline from `deltaLog.json` (≈24h before `T0`) — store only.
3. Polls `cves/delta.json`, downloads referenced CVE JSON, keeps `PUBLISHED` records.
4. Dedupes by CVE ID in SQLite.
5. For eligible CVEs published **at/after T0**, prepares Discord notice with a
   markdown link (short label = CVE id → cve.org), optional CNA name:

   `New vulnerability detected: PostgreSQL [CVE-2026-1](https://www.cve.org/CVERecord?id=CVE-2026-1) · CVSS 5.9 MEDIUM`

   CVSS comes from the CNA/ADP metrics in the CVE JSON when present (else omitted).

   Destination (authorized Maestro home): guild `788074756044750891` /
   channel `1543636451890176040` (Team Maza).

## Commands

```bash
cd /root/bots/maestro

# unit tests (no network Discord posts)
python3 scripts/cve_watch/test_cve_watch.py

# one-shot dry-run (default): fetch + store + print would-notify
cd /root/bots/maestro/scripts
python3 -m cve_watch --once --dry-run

# live Discord post (operator only)
python3 -m cve_watch --once --live

# continuous poll every 120s (still dry-run unless --live)
python3 -m cve_watch --loop --dry-run --poll-seconds 120
```

SQLite default: `data/cve_watch/cve_watch.sqlite3` (gitignored).

## Dry-run

- Does **not** call Discord.
- Does **not** mark notifications as `sent` (stays `pending` so you can inspect).
- Prints JSON stats including `would_notify`.

## Policy notes

- “New” = admitted by this watcher after `T0`, not first disclosure on the internet.
- `REJECTED` / non-`PUBLISHED` → stored or suppressed; no new alert.
- No CVSS / severity / product filter (Phase B later).
- Do not enable a production Maestro schedule until you accept the PoC.

## systemd timer (lu-zero)

Units in repo: `systemd/maestro-cve-watch.service` + `.timer` (every **10 minutes**).

```bash
# install / enable
cp /root/bots/maestro/systemd/maestro-cve-watch.service /etc/systemd/system/
cp /root/bots/maestro/systemd/maestro-cve-watch.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now maestro-cve-watch.timer
systemctl status maestro-cve-watch.timer

# stop (easy off)
systemctl stop maestro-cve-watch.timer
systemctl disable maestro-cve-watch.timer

# logs
tail -n 50 /root/bots/maestro/data/cve_watch/cve_watch.log
```

Does **not** use Maestro `/schedule`. Does **not** require `maestro.service` to be running.

## Known limits

- Bootstrap caps CVE JSON downloads (see run notes) for first-run practicality.
- `deltaLog` coverage is ~30 days; if it does not reach `T0-24h`, a gap note is printed.
- Exactly-once Discord delivery is best-effort; DB dedupe still holds.

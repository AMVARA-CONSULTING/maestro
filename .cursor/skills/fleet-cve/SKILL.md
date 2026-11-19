---
name: fleet-cve
description: >-
  Fleet CVE audit + remediation desk. Read Heise/vendor advisory, map hosts,
  open parent/child Redmine tickets, wait for vendor packages, apply only on
  explicit order, never reboot lu-zero. Use when Luipy says Fleet CVE /
  Activa Fleet CVE / Broccoli2Shell / CVE fleet / vuln sweep / kernel CVE
  remediation across the fleet.
disable-model-invocation: true
---

# Fleet CVE (opt-in)

Skill id: **`fleet-cve`**. Display: **Fleet CVE**.

Load **only** when Luipy names it (`Fleet CVE`, `Activa Fleet CVE`, Broccoli2Shell,
“CVE fleet”, “vuln sweep”, kernel/TLS/Brotli fleet remediation) or clearly asks
for a **multi-host CVE audit/patch** playbook. Do **not** load for one-host
routine apt, Maestro product bugs, Weekly, Sentinel, or normal `redmine-notes`.

Reference sessions (good shape):

| Parent | Cursor stamp | Topic |
|--------|--------------|-------|
| `#8390` | `d8c1dd70` | Broccoli2Shell / Brotli + related |
| `#8406` | `78fcd4cc` | CVE-2026-98432 Linux TCP UAF |

## Purpose

| Do | Do not |
|----|--------|
| Read-only fleet matrix first | Panic-patch every host on day 0 |
| Parent ticket + focused children | One mega-ticket with no host split |
| Wait for **vendor** packages | DIY rebuild / backports without order |
| Apply only on **explicit** host order | Assume “fix CVE” = reboot fleet |
| Mitigate when patch missing (sysctl/firewall) | Claim Solved while kernel still old |
| MaestroBot notes (ASD-STE100 + Textile) | Secrets / Discord dumps of `.env` |

## Hard gates

1. **No patch / no reboot** without an explicit operator order for **that host**.
2. **`lu-zero`:** never reboot the host from Maestro. Bot restart is only
   Luipy via `/restart_maestro` (service ≠ kernel).
3. **Vendor-only packages** for distro libs/kernels (`apt-get install --only-upgrade`
   of named packages). No source DIY unless Luipy orders it.
4. **Protect end-user data** (no wipe “to free disk for kernels”).
5. **No secrets on Discord.**

## Loop

### 1. Intake (advisory)

- Capture CVE id(s), CVSS, affected components (kernel, libbrotli, Node, Python
  binding, …), fixed versions, Heise/vendor links.
- Separate **decoder** vs **encoder** risk (e.g. Brotli decode vs encode-only
  proxies).
- State day-to-day risk honestly (often “patch when ready”, not outage).

### 2. Read-only fleet audit

For each catalog/ops host (`lu-zero`, `lu-one`, `lu-oracle`, `amvara2`…`amvara10`):

```
OS · running version · package candidate · PATH runtime · notes
```

Examples: `libbrotli1`, `python3-brotli`, `node -v`, `uname -r`,
`apt-cache policy <pkg>`. Prefer SSH one-liners; no writes.

Emit a Discord-safe matrix (monospace columns or bullets; **no** pipe tables).

### 3. Redmine tree

- **Parent** `[AMVARA] …` (or fitting tag) = advisory + policy + roll-up.
- **Children** = one host **or** one component waiting on vendor (e.g. Ubuntu
  USN, bullseye DSA, single-host reboot).
- Subject prefix mandatory: `[AMVARA] …` (see `redmine-notes`).
- Hub for Maestro product notes stays `#8066`; these fleet parents live under
  AMVARA internal.

### 4. Remediate (only when ordered)

Order of preference:

1. **Vendor package** available → `apt-get update` +
   `apt-get install --only-upgrade <pkgs>` on the named host.
2. **Mitigation** while waiting (example `#8406`: `net.mptcp.enabled=0` +
   DROP TCP option 30; persist via sysctl.d / UFW / systemd oneshot).
3. **App-layer** residual (venv `certifi`/`pip`) when the CVE is binding-side
   and Luipy allows it.
4. **Reboot** only when Luipy names the host and accepts the service checklist.

After apply: verify package/version (and running kernel if reboot happened).
Do not mark Solved if disk has the package but the running process/kernel is
still old unless the ticket scope was “install only”.

### 5. Park / recheck

- Parent → **Sleep** when nothing left except vendor wait.
- Periodic **vendor recheck** (apt + changelog / USN / DSA). Apply only what
  appeared; leave the rest Sleep.
- Close children when verified; keep parent Sleep until all children are
  Solved or consciously deferred.

## Redmine notes (MaestroBot)

Follow `.cursor/skills/redmine-notes/SKILL.md`:

- English ASD-STE100, Textile only, `{{collapse(Title · Project · cursor-stamp)}}`.
- Stamp = first 8 hex of Cursor chat id.
- Mid-session: **one** note to the active parent (or the child you just closed).
- Facts + versions + hosts. No WIP fluff.

## Discord report shape

Short:

- Matrix or bullet roll-up (patched / waiting / mitigated).
- What you changed this turn (commands/hosts).
- What still waits on vendor or operator reboot.
- Child `#ids` touched.

## Anti-patterns (learned)

- Treating a Discord status line or empty plan as “done”.
- Solving a child while the running kernel/lib is still vulnerable.
- Rebooting `lu-zero` or any host “to finish the CVE” without a named order.
- Mixing unrelated CVEs into one child without a clear split.
- Skipping the read-only matrix and jumping straight to apt.

## Related

- Journals: `redmine-notes`
- Browser advisory pages: `browser-tools` / `chrome-mcp` (optional)
- Not for booking hours: `weekly`

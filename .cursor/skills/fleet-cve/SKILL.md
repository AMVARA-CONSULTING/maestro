---
name: fleet-cve
description: >-
  Fleet CVE audit + remediation desk. Read Heise/vendor advisory, map hosts,
  open one root Redmine ticket plus a child per host documenting what to do,
  wait for vendor packages, apply only on explicit order, never reboot lu-zero.
  Use when Luipy says Fleet CVE / Activa Fleet CVE / Broccoli2Shell / CVE fleet
  / vuln sweep / kernel or PHP CVE remediation across the fleet.
disable-model-invocation: true
---

# Fleet CVE (opt-in)

Skill id: **`fleet-cve`**. Display: **Fleet CVE**.

Load **only** when Luipy names it (`Fleet CVE`, `Activa Fleet CVE`, Broccoli2Shell,
“CVE fleet”, “vuln sweep”, kernel/TLS/Brotli/PHP fleet remediation) or clearly asks
for a **multi-host CVE audit/patch** playbook. Do **not** load for one-host
routine apt, Maestro product bugs, Weekly, Sentinel, or normal `redmine-notes`.

## The Maestro way (mandatory)

This is the important part. Same shape as `#8485` (`db4d8ee3`), `#8390`
(`d8c1dd70`), `#8406` (`78fcd4cc`):

1. **Root ticket** — advisory, policy, full host roll-up.
2. **One child per host** (or per distinct surface) — even when the verdict is
   *no action* / *not affected*.
3. **Document what to do** on the root **and** on each child (current version,
   target, exact next step: apt / rebuild / wait USN / none).

Do **not** leave work only in Discord chat. The Redmine tree is the durable map.

Reference sessions:

```
Parent   Stamp      Topic
#8390    d8c1dd70   Broccoli2Shell / Brotli
#8406    78fcd4cc   CVE-2026-98432 Linux TCP UAF
#8485    db4d8ee3   PHP security 2026-11-19 (17 CVEs)  ← clearest tree shape
```

## Purpose

```
Do                                      Do not
--------------------------------------  --------------------------------------
Read-only fleet matrix first            Panic-patch every host on day 0
Root + child per host (+ doc actions)   One mega-ticket with no host split
Wait for vendor packages                DIY rebuild / backports without order
Apply only on explicit host order       Assume “fix CVE” = reboot fleet
Mitigate when patch missing             Claim Solved while runtime still old
MaestroBot notes (ASD-STE100 Textile)   Secrets / .env on Discord
```

## Hard gates

1. **No patch / no reboot / no image rebuild** without an explicit operator
   order for **that host** (or that child ticket).
2. **`lu-zero`:** never reboot the host from Maestro. Bot restart is only
   Luipy via `/restart_maestro` (service ≠ kernel/host).
3. Prefer **vendor** packages / official image tags. No source DIY unless
   Luipy orders it.
4. **Protect end-user data** (no wipe “to free disk”).
5. **No secrets on Discord.**

## Loop

### 1. Intake (advisory)

- CVE id(s), CVSS, components, fixed versions, Heise/vendor links.
- Separate real exposure paths (e.g. decode vs encode-only; active SAPI vs
  dormant CLI).
- State day-to-day risk honestly.

### 2. Read-only fleet audit

Inventory **every** home/ops host in scope (`lu-zero` … `amvara10`, plus CMDIP
or other fleets when Luipy includes them):

```
host · surface · current version · candidate / fixed · action
```

Examples: `php -v`, `libbrotli1`, `uname -r`, Docker image tags,
`apt-cache policy <pkg>`. SSH one-liners; **no writes**.

Discord: monospace columns or bullets (**no** Markdown pipe tables).

### 3. Redmine tree (root + per-host children)

#### Root (parent)

Subject: `[AMVARA] …` (or `[CMDIP]` / fitting tag). Body must include:

- **Summary** — what the advisory is
- **Fleet risk** — practical impact
- **Policy** — no apply / no reboot without order; `lu-zero` rule
- **Host roll-up** — one row/bullet **per host**: surface, current, **Action**
  (exact next step, or `No action`)
- **References** — Heise / vendor / CVE links

Gold shape: `#8485` (PHP 2026-11-19).

#### Children (mandatory coverage)

- Create **one child per host** in the roll-up (including *no action* /
  *not affected*). Example: `#8485` → `#8486`…`#8495` plus `#8496` CMDIP audit.
- Optional extra children for a **separate fleet audit** (CMDIP) or a shared
  vendor-wait bucket only when it is clearer than duplicating the same USN text
  — default remains **one child per host**.
- Subject: `[AMVARA] <topic> <host> <verb>` (e.g. `apt 8.4.28`,
  `wait Ubuntu USN`, `no PHP action`, `rebuild site images`).
- Child **description** documents what that host needs:

```
h2. Goal
h2. Current
h2. Need to (exact steps or "No action — …")
h2. Blocked on (vendor package / image tag / operator order)  — if any
h2. Verify after (commands / expected versions)
```

- Do not open children with empty bodies. The child is the runbook for that host.
- Maestro product hub stays `#8066`; these parents live under AMVARA (or CMDIP).

### 4. Remediate (only when ordered)

Work **one child at a time** when Luipy authorizes that host:

1. Vendor package / official image available → upgrade or rebuild as documented.
2. Else **mitigate** if useful (example `#8406` MPTCP disable) and keep the child
   open / Sleep until the real fix lands.
3. App-layer residual only when in scope and allowed.
4. Reboot only when Luipy names the host and accepts the checklist.

Verify after apply. Mark the **child** Solved only when the documented Need to
is done (or consciously deferred as no action). Do not mark Solved if disk has
the package but the running process/kernel/image is still old, unless the child
scope was install-only.

### 5. Park / recheck

- Parent → **Sleep** when only vendor/operator waits remain.
- Recheck vendors; update the matching children; apply only with order.
- Parent stays open/Sleep until every child is Solved or consciously deferred.

## Redmine notes (MaestroBot)

Follow `.cursor/skills/redmine-notes/SKILL.md`:

- English ASD-STE100, Textile only, `{{collapse(Title · Project · cursor-stamp)}}`.
- Stamp = first 8 hex of Cursor chat id.
- Mid-session: **one** note to the active parent (or the child you just closed).
- Facts + versions + hosts. No WIP fluff.

## Discord report shape

Short:

- Roll-up: patched / waiting / no-action / mitigated
- Root `#id` + child `#ids` created or closed this turn
- What still needs operator order

## Anti-patterns

- Root ticket only, no per-host children
- Children without a documented Need to
- Skipping *no action* hosts (hides coverage gaps)
- Solving a child while runtime is still vulnerable
- Rebooting `lu-zero` / any host without a named order
- Leaving the only “what to do” text in Discord

## Related

- Journals: `redmine-notes`
- CMDIP reach: `howtocmdip`
- Browser advisory pages: `browser-tools` / `chrome-mcp` (optional)
- Not for booking hours: `weekly`

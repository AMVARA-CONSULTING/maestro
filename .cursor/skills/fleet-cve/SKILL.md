---
name: fleet-cve
description: >-
  Fleet CVE audit + remediation desk (catalog id fleet-cve). Heise/vendor
  advisory URL, CVE-YYYY, Broccoli2Shell, All fleet investigation, do we need
  to update PHP/Python/kernel across servers, vuln sweep, root+child Redmine
  per host. Phase 1 detect only; confirm before apply; confirm before
  restart/rebuild; never reboot lu-zero. Use whenever the ask is a fleet CVE /
  Heise security check — naming Fleet CVE is optional.
disable-model-invocation: true
---

# Fleet CVE (opt-in)

Skill id: **`fleet-cve`**. Display: **Fleet CVE**. Catalog id: **`fleet-cve`**.

**Auto-load** when Luipy names it (`Fleet CVE`, `Activa Fleet CVE`, Broccoli2Shell,
“CVE fleet”, “vuln sweep”) **or** clearly asks for a fleet/CVE/Heise check, e.g.:

- Heise / vendor advisory link (`heise.de/-…`, USN, DSA, NVD) + servers/fleet
- “All fleet investigation”, audit mode, no changes yet
- “do we need to update … PHP / Python / kernel / openssl …” across hosts
- “Root ticket, subticket for every host” after a CVE find

Do **not** load for one-host routine apt, Maestro product bugs, Weekly, Sentinel,
or normal `redmine-notes` alone.

## Typical steps (mandatory)

Three phases. **Phase 1 runs without apply.** **Ask Luipy before phase 2 and
before phase 3.**

### Phase 1 — Detect + find patches (read-only)

Scan **host → projects → Docker/images** (and related runtimes: apt packages,
language runtimes, compose services):

1. What is vulnerable (version / image tag / package).
2. What patch exists (vendor package, official image tag, USN/DSA, upstream).
3. What each surface needs (apt upgrade, image rebuild, wait vendor, no action).

Then open the Redmine tree (below) so the map is durable — not only Discord.

**Stop.** Show the roll-up. Do **not** install, rebuild, or restart yet.

### Phase 2 — Apply patches (confirm first)

Ask Luipy which hosts/children to patch. On confirm only:

- `apt-get install --only-upgrade …` / vendor package install
- pull/retag base images, update Dockerfiles, etc. as documented on the child
- no host reboot in this phase unless Luipy explicitly includes it here

Verify installed package/image versions after apply.

### Phase 3 — Restart / rebuild projects (confirm first)

Ask again (can be the same message as phase 2 if Luipy already authorized both).
On confirm only:

- reload/restart services (`apache2`, `php-fpm`, …)
- `compose up -d --build` / redeploy site containers
- kernel **reboot** only when Luipy names that host (never reboot `lu-zero`
  from Maestro)

Verify the **running** process/image/kernel, not only what sits on disk.

```
Phase 1  detect + patches + Redmine tree     no confirm needed (read-only)
Phase 2  apply patches                       CONFIRM per host / batch
Phase 3  restart / rebuild projects          CONFIRM per host / batch
```

## Redmine tree (how Maestro documents phase 1)

Same shape as `#8485` (`db4d8ee3`), `#8390` (`d8c1dd70`), `#8406` (`78fcd4cc`):

1. **Root ticket** — advisory, policy, full host roll-up (Action column = phase
   2/3 Need to).
2. **One child per host** (or per distinct surface) — even *no action*.
3. Each child documents Goal / Current / Need to / Blocked on / Verify after.

Do **not** leave the only “what to do” text in Discord.

```
Parent   Stamp      Topic
#8390    d8c1dd70   Broccoli2Shell / Brotli
#8406    78fcd4cc   CVE-2026-98432 Linux TCP UAF
#8485    db4d8ee3   PHP security 2026-11-19 (17 CVEs)  ← clearest tree
```

### Root (parent)

Subject: `[AMVARA] …` (or `[CMDIP]` / fitting tag). Body:

- Summary, fleet risk, policy (confirm before phase 2/3; `lu-zero` rule)
- Host roll-up: surface · current · **Action** (phase 2/3 or `No action`)
- References (Heise / vendor / CVE)

### Children

- One child per host in the roll-up (including no-action hosts).
- Optional extra child for a separate fleet audit (e.g. CMDIP `#8496`).
- Subject: `[AMVARA] <topic> <host> <verb>` (`apt 8.4.28`, `wait Ubuntu USN`,
  `no PHP action`, `rebuild site images`).
- Child body:

```
h2. Goal
h2. Current (host / project / docker)
h2. Need to — phase 2 (patch) and phase 3 (restart/rebuild) or "No action"
h2. Blocked on (vendor / image tag / operator confirm) — if any
h2. Verify after
```

## Hard gates

1. **Confirm before phase 2** (apply) and **before phase 3** (restart/rebuild).
2. **`lu-zero`:** never reboot the host from Maestro. `/restart_maestro` is bot
   only.
3. Prefer vendor packages / official image tags. No source DIY unless ordered.
4. Protect end-user data. No secrets on Discord.

## Phase details

### Phase 1 inventory depth

For each host, look through layers:

```
host packages / runtimes
  → catalog projects on that host
    → Docker images / compose services / local builds
```

Examples: `php -v`, `libbrotli1`, `uname -r`, image tags,
`apt-cache policy <pkg>`, compose service PHP/Node base. SSH read-only.

Discord report: monospace columns or bullets (**no** pipe tables).

### Phase 2 / 3 execution

- Work **one child (or named batch)** after confirm.
- If patch is missing: mitigate only if useful and confirmed; keep child open /
  Sleep until vendor lands.
- Mark child Solved only when Need to is done (or no-action accepted).
- Disk upgraded but process still old → phase 3 still open (or say so).

### Park / recheck

- Parent → Sleep when only vendor/operator waits remain.
- Recheck vendors; update children; return to phase 2/3 only with new confirm.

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

- Jumping to phase 2/3 without confirm
- Detecting only host packages and skipping project/Docker layers
- Root ticket only, no per-host children
- Children without a documented Need to (phase 2 + phase 3)
- Skipping *no action* hosts (hides coverage gaps)
- Solving a child while runtime is still vulnerable (phase 3 unfinished)
- Rebooting `lu-zero` / any host without a named order
- Leaving the only “what to do” text in Discord

## Related

- Journals: `redmine-notes`
- CMDIP reach: `howtocmdip`
- Browser advisory pages: `browser-tools` / `chrome-mcp` (optional)
- Not for booking hours: `weekly`

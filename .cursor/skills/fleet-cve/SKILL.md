---
name: fleet-cve
description: >-
  Fleet CVE audit + remediation desk (catalog id fleet-cve). Heise/vendor
  advisory URL, CVE-YYYY, Broccoli2Shell, All fleet investigation, do we need
  to update PHP/Python/kernel across servers, vuln sweep, root+child Redmine
  per host.   Phase 1 detect only; confirm before apply; confirm before
  restart/rebuild; after rebuild verify healthy; if compose/yaml image tags
  must change, confirm before commit+push — ticket not done until that lands.
  Never reboot or shut down any host. Use whenever the ask is a fleet CVE /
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

Four phases. **Phase 1 runs without apply.** **Ask Luipy before phase 2, before
phase 3, and before any git commit/push (phase 4).**

### Phase 1 — Detect + find patches (read-only)

Scan **host → projects → Docker/images** (and related runtimes: apt packages,
language runtimes, compose services):

1. What is vulnerable (version / image tag / package).
2. What patch exists (vendor package, official image tag, USN/DSA, upstream).
3. What each surface needs (apt upgrade, image rebuild, wait vendor, no action).
4. Whether compose / Dockerfile / deploy **YAML** (or equivalent) pins an image
   tag that must change after the fix.

Then open the Redmine tree (below) so the map is durable — not only Discord.

**Stop.** Show the roll-up. Do **not** install, rebuild, or restart yet.

### Phase 2 — Apply patches (confirm first)

Ask Luipy which hosts/children to patch. On confirm only:

- `apt-get install --only-upgrade …` / vendor package install
- pull/retag base images, update Dockerfiles, etc. as documented on the child
- **never** host reboot / shutdown (any host)

Verify installed package/image versions after apply.

### Phase 3 — Restart / rebuild + health check (confirm first)

Ask again (can be the same message as phase 2 if Luipy already authorized both).
On confirm only:

- reload/restart **services** (`apache2`, `php-fpm`, …)
- `compose up -d --build` / redeploy site containers
- If a **host** reboot is still required (e.g. kernel): document it on the child
  as **operator-only** and stop. Do **not** run `reboot` / `shutdown` /
  `poweroff` on any host (rule `maestro-no-host-reboot`).

Then **verify healthy** before calling the surface done:

- container/service **healthy** / up (`compose ps`, healthchecks, systemd)
- **running** process/image/kernel matches the patched version (not only disk)
- quick smoke for the project if it has a known URL/port check

Do **not** mark the child Solved if health fails or the runtime is still old.

### Phase 4 — Pin YAML / git ship (confirm before commit+push)

**Always** review whether the fix must land in git (compose YAML image tag,
Dockerfile `FROM`, helm values, deploy manifest, etc.).

- If **no** pin change is needed: say so on the child and close.
- If **yes**: draft the diff, show it, and **ask Luipy before commit and before
  push**. On confirm only: commit + push on the project repo (project identity /
  rules; never invent remotes).

**A child (and the parent roll-up for that host) is not finished** until phase 4
is done when a YAML/pin change was required — including the push. Rebuild alone
is not enough.

```
Phase 1  detect + patches + Redmine tree     no confirm needed (read-only)
Phase 2  apply patches                       CONFIRM per host / batch
Phase 3  restart / rebuild + health check    CONFIRM per host / batch
Phase 4  YAML pin + commit + push (if any)   CONFIRM before commit/push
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

- Summary, fleet risk, policy (confirm before phase 2/3/4; never host reboot)
- Host roll-up: surface · current · **Action** (phase 2/3/4 or `No action`)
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
h2. Need to — phase 2 (patch), phase 3 (restart/rebuild + healthy), phase 4 (YAML pin commit/push) or "No action"
h2. Blocked on (vendor / image tag / operator confirm) — if any
h2. Verify after (healthy + running version; git SHA/tag if phase 4)
```

## Hard gates

1. **Confirm before phase 2** (apply), **before phase 3** (service/container
   restart/rebuild), and **before phase 4** (commit + push of YAML/pin changes).
2. **Never reboot or shut down any host** (absolute). Kernel needs → tell Luipy
   to reboot manually; Maestro does not. `/restart_maestro` is bot-only and
   Luipy-only.
3. Prefer vendor packages / official image tags. No source DIY unless ordered.
4. Protect end-user data. No secrets on Discord.
5. **Done means durable:** if a compose/YAML image pin must change, the ticket
   stays open until that change is committed **and** pushed (after confirm).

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

### Phase 2 / 3 / 4 execution

- Work **one child (or named batch)** after confirm.
- If patch is missing: mitigate only if useful and confirmed; keep child open /
  Sleep until vendor lands.
- After rebuild: run health/smoke; fail → keep child open.
- Always ask: does compose/YAML (or Dockerfile pin) need a new image tag?
- Mark child Solved only when Need to is done **including** phase 4 push when
  required (or no-action / no-pin accepted).
- Disk upgraded but process still old → phase 3 still open.
- Rebuild healthy but YAML still pins the vulnerable tag → phase 4 still open.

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

- Jumping to phase 2/3/4 without confirm
- Detecting only host packages and skipping project/Docker layers
- Root ticket only, no per-host children
- Children without a documented Need to (phase 2 + 3 + 4)
- Skipping *no action* hosts (hides coverage gaps)
- Solving a child while runtime is still vulnerable (phase 3 unfinished)
- Solving a child after rebuild without a **healthy** check
- Solving a child while compose/YAML still pins the old image (phase 4 unfinished)
- Commit/push of pin changes without operator confirm
- Rebooting or shutting down **any** host (forbidden even if asked)
- Leaving the only “what to do” text in Discord

## Related

- Journals: `redmine-notes`
- CMDIP reach: `howtocmdip`
- Browser advisory pages: `browser-tools` / `chrome-mcp` (optional)
- Not for booking hours: `weekly`

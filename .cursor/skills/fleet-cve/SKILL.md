---
name: fleet-cve
description: >-
  Fleet CVE audit + remediation desk (catalog id fleet-cve). Heise/vendor
  advisory URL, CVE-YYYY, Broccoli2Shell, All fleet investigation, do we need
  to update PHP/Python/kernel across servers, vuln sweep. Phase 1 detect +
  Discord report only — never create Redmine tickets without Luipy confirm;
  then confirm before apply, restart/rebuild+healthy, and YAML commit+push.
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

Five phases. **Phase 1 = investigate + Discord report only** (no tickets, no
apply). **Ask Luipy before creating any Redmine issue**, before apply, before
restart/rebuild, and before any git commit/push.

### Phase 1 — Detect + Discord report (read-only, no tickets)

Scan **host → projects → Docker/images** (and related runtimes: apt packages,
language runtimes, compose services):

1. What is vulnerable (version / image tag / package).
2. What patch exists (vendor package, official image tag, USN/DSA, upstream).
3. What each surface needs (apt upgrade, image rebuild, wait vendor, no action).
4. Whether compose / Dockerfile / deploy **YAML** (or equivalent) pins an image
   tag that must change after the fix.

**Stop.** Post the full roll-up on Discord (proposed root + per-host Need to).
Do **not** create Redmine tickets yet. Do **not** install, rebuild, or restart.

Ask Luipy explicitly whether to open the Redmine tree (root + children).

### Phase 2 — Create Redmine tree (confirm first)

Only after Luipy approves ticket creation: open the Redmine tree (below) so the
map is durable. Same turn: close *no action* children Solved/Rejected as below.

Do **not** invent tickets “for later” without that confirm — even if the Discord
roll-up already lists every host.

### Phase 3 — Apply patches (confirm first)

Ask Luipy which hosts/children to patch. On confirm only:

- `apt-get install --only-upgrade …` / vendor package install
- pull/retag base images, update Dockerfiles, etc. as documented on the child
- **never** host reboot / shutdown (any host)

Verify installed package/image versions after apply.

### Phase 4 — Restart / rebuild + health check (confirm first)

Ask again (can be the same message as phase 3 if Luipy already authorized both).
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

### Phase 5 — Pin YAML / git ship (confirm before commit+push)

**Always** review whether the fix must land in git (compose YAML image tag,
Dockerfile `FROM`, helm values, deploy manifest, etc.).

- If **no** pin change is needed: say so on the child and close.
- If **yes**: draft the diff, show it, and **ask Luipy before commit and before
  push**. On confirm only: commit + push on the project repo (project identity /
  rules; never invent remotes).

**A child (and the parent roll-up for that host) is not finished** until phase 5
is done when a YAML/pin change was required — including the push. Rebuild alone
is not enough.

```
Phase 1  detect + Discord report             no tickets / no apply
Phase 2  create Redmine root + children      CONFIRM before any new issue
Phase 3  apply patches                       CONFIRM per host / batch
Phase 4  restart / rebuild + health check    CONFIRM per host / batch
Phase 5  YAML pin + commit + push (if any)   CONFIRM before commit/push
```

## Redmine tree (phase 2 only — after confirm)

Same shape as `#8485` (`db4d8ee3`), `#8390` (`d8c1dd70`), `#8406` (`78fcd4cc`):

1. **Root ticket** — advisory, policy, full host roll-up (Action column = phase
   3/4/5 Need to).
2. **One child per host** (or per distinct surface) — even *no action*.
3. Each child documents Goal / Current / Need to / Blocked on / Verify after.

After tickets exist, do **not** leave the only “what to do” text in Discord.

```
Parent   Stamp      Topic
#8390    d8c1dd70   Broccoli2Shell / Brotli
#8406    78fcd4cc   CVE-2026-98432 Linux TCP UAF
#8485    db4d8ee3   PHP security 2026-11-19 (17 CVEs)  ← clearest tree
```

### Root (parent)

Subject: `[AMVARA] …` (or `[CMDIP]` / fitting tag). Body:

- Summary, fleet risk, policy (confirm before phase 3/4/5; never host reboot)
- Host roll-up: surface · current · **Action** (phase 3/4/5 or `No action`)
- References (Heise / vendor / CVE)

### Children

- One child per host in the roll-up (including no-action hosts).
- CMDIP / Cognos host audits: create under Redmine project **`dip-re`**
  (catalog `howtocmdip` → `redmine_project_identifier`), **not** under
  `amvara_internal`. Link to an Amvara fleet parent if needed. Never book
  hours as MaestroBot on `dip-re` tickets.
- Optional extra child for a separate fleet audit (prefer a `dip-re` ticket;
  do not repeat the `#8496` `amvara_internal` mistake).
- Subject: `[AMVARA] <topic> <host> <verb>` (`apt 8.4.28`, `wait Ubuntu USN`,
  `no PHP action`, `rebuild site images`).
- Child body:

```
h2. Goal
h2. Current (host / project / docker)
h2. Need to — phase 3 (patch), phase 4 (restart/rebuild + healthy), phase 5 (YAML pin commit/push) or "No action"
h2. Blocked on (vendor / image tag / operator confirm) — if any
h2. Verify after (healthy + running version; git SHA/tag if phase 5)
```

### No-action / N/A children (mandatory close)

Create the child for coverage **only in phase 2 after confirm**, then **close it
in the same turn**. Do **not** leave *no action* children in **New/Neu** while
the parent sits in Sleep or Solved.

| Verdict | Redmine status | When |
|---------|----------------|------|
| No surface for this CVE on that host | **Solved/Gelöst** | Default. Need to = `No action — …`. Short journal: coverage recorded, no patch. |
| Child opened by mistake / out of scope | **Rejected/Zurückgewiesen** | Rare. Note why it is not part of this tree. |
| Wait for vendor / operator confirm | Keep **New** or **Sleep** on that child | Real work still pending — not “no action”. |

Rules:

1. *No action* = consciously finished for this advisory → **Solved**, not left New.
2. Do **not** park the **parent** in Sleep while any child is still New solely
   because it is no-action (that is an inconsistent tree — fix the children first).
3. When **every** child is Solved (or Rejected), set the **parent** to
   **Solved** (or Closed if the project uses Closed for done trees). Parent
   **Sleep** only when at least one child still waits on vendor or operator
   confirm for real phase 3/4/5 work.
4. Optional: one collapse note on the parent listing no-action host ids closed
   in batch (`#8502`–`#8508` style).

## Hard gates

1. **Confirm before phase 2** (any new Redmine issue), **before phase 3**
   (apply), **before phase 4** (service/container restart/rebuild), and
   **before phase 5** (commit + push of YAML/pin changes).
2. **Never reboot or shut down any host** (absolute). Kernel needs → tell Luipy
   to reboot manually; Maestro does not. `/restart_maestro` is bot-only and
   Luipy-only.
3. Prefer vendor packages / official image tags. No source DIY unless ordered.
4. Protect end-user data. No secrets on Discord.
5. **Done means durable:** if a compose/YAML image pin must change, the ticket
   stays open until that change is committed **and** pushed (after confirm).
   Same bar as rule `maestro-git-durable-ship`.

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

Discord report: monospace columns or bullets (**no** pipe tables). End with an
explicit ask: create Redmine root + children? **Yes/No**.

### Phase 3 / 4 / 5 execution

- Work **one child (or named batch)** after confirm.
- If patch is missing: mitigate only if useful and confirmed; keep child open /
  Sleep until vendor lands.
- After rebuild: run health/smoke; fail → keep child open.
- Always ask: does compose/YAML (or Dockerfile pin) need a new image tag?
- Mark child Solved only when Need to is done **including** phase 5 push when
  required, **or** when Need to is *No action* (see No-action / N/A above).
- Disk upgraded but process still old → phase 4 still open.
- Rebuild healthy but YAML still pins the vulnerable tag → phase 5 still open.

### Park / recheck

- Parent → **Sleep** only when ≥1 child still waits on vendor package / image
  tag / operator confirm for real phase 3/4/5 work.
- Parent → **Solved** when every child is Solved or Rejected (tree complete).
- Never leave no-action children in New under a Sleeping/Solved parent.
- Recheck vendors; update waiting children; return to phase 3/4 only with new
  confirm.

## Redmine notes (MaestroBot)

Follow `.cursor/skills/redmine-notes/SKILL.md`:

- English ASD-STE100, Textile only, `{{collapse(Title · Project · cursor-stamp)}}`.
- Stamp = first 8 hex of Cursor chat id.
- Mid-session: **one** note to the active parent (or the child you just closed).
- Facts + versions + hosts. No WIP fluff.

## Discord report shape

**Phase 1 (before tickets):** full host roll-up + proposed Need to + ask to
create Redmine tree.

**Later turns:** short roll-up (patched / waiting / no-action / mitigated),
root `#id` + child `#ids` created or closed this turn, what still needs order.

## Anti-patterns

- Creating Redmine issues (root or children) without Luipy confirm
- Jumping to phase 3/4/5 without confirm
- Detecting only host packages and skipping project/Docker layers
- Root ticket only, no per-host children (once tickets are approved)
- Children without a documented Need to (phase 3 + 4 + 5)
- Skipping *no action* hosts (hides coverage gaps)
- Leaving *no action* children in **New** under a Sleep/Solved parent
  (inconsistent tree — close them Solved/Rejected same turn)
- Parking parent in Sleep when the only open children are unfinished no-action
  tickets
- Solving a child while runtime is still vulnerable (phase 4 unfinished)
- Solving a child after rebuild without a **healthy** check
- Solving a child while compose/YAML still pins the old image (phase 5 unfinished)
- Commit/push of pin changes without operator confirm
- Rebooting or shutting down **any** host (forbidden even if asked)
- After tickets exist: leaving the only “what to do” text in Discord

## Related

- Journals: `redmine-notes`
- CMDIP reach: `howtocmdip`
- Browser advisory pages: `browser-tools` / `chrome-mcp` (optional)
- Not for booking hours: `weekly`

# Sentinel — monitor tick (Maestro)

Run this checklist every tick (default 15m) or on human “¿cómo va?”.
All commands run on the **catalog host** against the project root / `aa_dir`
(`ssh <alias>` when remote).

## 1. Snapshot

Adapt paths to the install (`agents/` vs `autoagents/`, loop script name):

```bash
# Prefer project helpers when they exist:
./scripts/agent-loop-status.sh 2>/dev/null || true
pgrep -af '<loop-script-name>' || true
ls -1 <aa_dir>/tasks/FEAT-* <aa_dir>/tasks/NEW-* <aa_dir>/tasks/WIP-* \
  <aa_dir>/tasks/UNTESTED-* <aa_dir>/tasks/TESTING-* <aa_dir>/tasks/CLOSED-* 2>/dev/null
ls -1 <aa_dir>/tasks/hold/*/*.md 2>/dev/null | head -40
git -C "<project_root>" log -1 --oneline
# version stamp if the project has one (example Helio):
# grep -E 'config/version' helio-3/project.godot | head -3
```

Also skim the newest head of `<aa_dir>/memory/MEMORY.md` (if any) and the
watched task file bodies (Status table + coder/test notes).

## 2. Classify each watched task

| State | Healthy sign | Stuck sign |
|-------|--------------|------------|
| In hold | Waiting for promote | Orphaned with empty active + loop idle too long |
| Active FEAT/NEW | Loop / coder will pick up | Same task >2 ticks with no WIP rename |
| WIP | File gains Plan/evidence | No file edits + no MEMORY note across ticks |
| UNTESTED | Test role should run | Overnight without Testing report |
| TESTING | Short-lived | Flip-flops WIP↔TESTING without verdict |
| CLOSED in root | Closer should archive | CLOSED sitting in root many ticks |
| In `done/` | Complete for that task | — |

## 3. Act (Sentinel may)

- **Factory first:** if the loop is down (`lock_held=0` / no live loop process)
  while any `FEAT|NEW|WIP|UNTESTED|TESTING` sits in `tasks/` (or the watched set
  still needs drain), **start it** with the project's run pattern, re-check, and
  tell the human you restarted. Stale pid files with a dead process count as stopped.
  “Do not hard-stop the loop” ≠ leave it dead — only avoid killing a healthy
  singleton / other Sentinel's work.
- Promote **one** next hold task if active root empty and watch set still has
  hold items (project promote script or careful `mv`). Skip `sentinel-parked`
  unless the human said go.
- Clarify AC / Testing instructions if the test role fails for ambiguous criteria
  (edit the task file; do not implement unless asked).
- If smoke/harness/CI is red and nobody is fixing: note in MEMORY + tell human on
  tick.
- Do **not** force-skip statuses. Do **not** mark CLOSED yourself unless you are
  explicitly closing a Sentinel-only paperwork task the human ordered.

## 4. Report to human (short, Discord-safe)

- Watched set progress: `N/M` CLOSED.
- Active item + status + last evidence (log / version).
- Blockers (one line each).
- Next tick ETA / still armed.

No Markdown pipe tables. Prefer a short monospace block or bullets.
Only expand when stuck or complete.

## 5. Complete → ship

When every task in the **watched set** is archived under `done/…`:

1. Message the human: watch complete + version/stamp if any.
2. Run ship/export **only if** asked or project-documented; confirm paths.
3. Report pass/fail + path(s).
4. Stop the monitor loop.
5. MEMORY: Sentinel watch closed + ship paths + version.

## Watch-set tracking

Prefer an explicit list in project MEMORY (or Maestro outbound note if no MEMORY):

```markdown
## YYYY-MM-DD — Sentinel watch `<id>`
- Project: `<catalog id>` @ `<host>`
- Interval: 15m
- Tasks: 0090, 0091, 0092
- Active: …
- Ship on complete: <none | command>
```

Update that block each meaningful transition (promote, UNTESTED, CLOSED, ship).

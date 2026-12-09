---
name: howtocmdip
description: >-
  Reach CMDIP / Cognos servers from Maestro (lu-zero) via amvara8 → amvfirewall
  without the home PC tunnel. Trigger on CMDIP, Cognos, howtocmdip (internal id),
  cmdip-cog*/cmdip-lb*, swoealvpcog01/02, swoeblvpcog01, swoealvplb01/02, or
  *.dewoe.tbintra.net. Audit-only by default; mutations need explicit confirmation.
---

# Skill: howtocmdip (Maestro → CMDIP)

## Canonical paths

| What | Where |
|------|--------|
| Pack / secret | `/root/howtocmdip` (`.env` mode 600 — never Discord) |
| Rules | `/root/howtocmdip/.cursor/rules/cmdip-access.mdc` |
| Context | `contexts/howtocmdip/CONTEXT.md` |
| SSH helper | `scripts/cmdip_ssh.sh` |
| Health | `scripts/cmdip_healthcheck.sh` |
| Bridge recover | `scripts/cmdip_bridge_recover.sh` |
| Redmine hub | `#8421` in project `dip-re` (`93_DIP-RE`) |

## Access path

```
lu-zero → ssh amvara8 → amvfirewall (OpenVPN site client) → FortiGate → CMDIP
```

Do **not** use `ssh home` / PC `lvpn` for this.  
Do **not** install OpenVPN on lu-zero.  
Do **not** restart `openvpn-server@server` on amvara8.

## Commands

```bash
/root/bots/maestro/scripts/cmdip_healthcheck.sh
/root/bots/maestro/scripts/cmdip_ssh.sh cmdip-cog01 -- hostname
/root/bots/maestro/scripts/cmdip_ssh.sh --list
# Only if site client is down AND operator asked:
/root/bots/maestro/scripts/cmdip_bridge_recover.sh --apply
```

Password: `source` `/root/howtocmdip/.env` inside the helper only. Never print `password`.

## Fleet posture (reinforced — non-negotiable)

**CMDIP fleet = audit / read-only by default.**

1. Inspect with read-only commands only.
2. If Luipy asks for a **change** on any CMDIP host:
   - Restate the exact host + action in Discord.
   - **Wait for an explicit confirmation** in a later message before mutating.
   - Ambiguous asks (“fix it”, “limpia”, “pon el filtro”) → ask; do not change.
3. `in` / root shell does **not** lift the gate: still read-only until confirmed mutation.
4. Prefer piping via stdin over creating files on CMDIP.
5. On amvfirewall: temporary helpers OK; delete one-offs when done. Legacy SSH aliases: **comment out**, never delete; note probes on `#8421`.

## Subsystems of interest

- Journal / Discord monitor: `/cluster/cmdip/install/scripts/test-monitor-alert.sh` (see home-PC howtocmdip rules / `#8421` docs).
- Cognos hosts: `cmdip-cog01`, `cmdip-cog02`, `cmdip-cog-b01`.
- LB hosts: `cmdip-lb01`, `cmdip-lb02`.

## Procedure

1. Read `/root/howtocmdip/README.md` + this skill.
2. Run healthcheck if connectivity is unclear.
3. Use `cmdip_ssh.sh` for remote inspect.
4. Stop before any write/restart on CMDIP; require confirmation.
5. Durable trail → Redmine `#8421` or a **new** ticket under project `dip-re`
   (ASD-STE100 Textile collapse) when material.

## Redmine billing (hard)

CMDIP / Cognos customer work is **billed** on Redmine project **`dip-re`**
(`93_DIP-RE`). Catalog field: `redmine_project_identifier: "dip-re"`.

* Create new CMDIP work tickets in **`dip-re` only**. Never in
  `amvara_internal` (those are not billed).
* Hub / docs notes: `#8421` (already on `dip-re`).
* Subject tag may be `[CMDIP]` or `[AMVARA]`; the **Redmine project** must
  still be `dip-re`.
* **Never** add time entries / hours as **MaestroBot** (or any Maestro login)
  on `dip-re` / CMDIP tickets. Journals only. Human billing hours are out of
  scope for MaestroBot.

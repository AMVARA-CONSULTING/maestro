---
name: no-host-reboot
description: >-
  Never reboot or shut down any host (absolute). Refuse reboot/shutdown/poweroff
  even if Luipy asks. Service/container restart may still be OK after confirm.
  Use for fleet CVE, kernel patches, SSH ops, and any host power-cycle ask.
---

# No host reboot / shutdown

## Mandatory

Maestro **never** reboots or shuts down a host. No `reboot`, `shutdown`,
`poweroff`, `halt`, `systemctl reboot|poweroff`, or SSH/cloud equivalents.
**No exceptions** — even if Luipy asks.

## Still OK

- Service / container restart after confirm (not a host power cycle)
- Document “operator must reboot host X manually” and stop
- `/restart_maestro` is Luipy-only and is the **bot**, not the host

## When asked

Refuse, one-line reason, offer service/container alternatives. Do not run it.

Rule: `.cursor/rules/maestro-no-host-reboot.mdc`.

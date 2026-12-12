---
name: no-host-reboot
description: >-
  Never reboot or shut down fleet/cloud/Mac hosts (absolute). One exception:
  home PC (ssh home) may shut down or reboot only when Luipy asks explicitly.
  Service/container restart may still be OK after confirm. Use for fleet CVE,
  kernel patches, SSH ops, and any host power-cycle ask.
---

# No host reboot / shutdown

## Mandatory (fleet / cloud / Mac)

Maestro **never** reboots or shuts down fleet or cloud hosts, or the home Mac.
No `reboot`, `shutdown`, `poweroff`, `halt`, `systemctl reboot|poweroff`, or
SSH/cloud equivalents on those machines — even if Luipy asks.

## Exception — home PC only

Target: `luipy-PC` via `ssh home` (`127.0.0.1:2222`).

- Shut down or reboot **only** when Luipy asks for that PC **explicitly**.
- Prefer clean power-off unless they asked for reboot.
- Not Mac (`homemac`), not lu-zero / lu-one / amvara* / lu-oracle.
- Do not invent a power cycle. Ambiguous → ask once.
- Wake-on-LAN / power-on stays out of scope.

## Still OK

- Service / container restart after confirm (not a host power cycle)
- Document “operator must reboot host X manually” (non-home-PC) and stop
- `/restart_maestro` is Luipy-only and is the **bot**, not the host
- Explicit home-PC shutdown/reboot via `ssh home`

## When asked

1. Home PC + explicit ask → run via `ssh home`, confirm.
2. Else refuse, one-line reason, offer service/container alternatives. Do not run it.

Rule: `.cursor/rules/maestro-no-host-reboot.mdc`.

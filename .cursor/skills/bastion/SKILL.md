---
name: bastion
description: >-
  Maestro bastion PoC: reverse SSH from a client PC to mbastion.ldeluipy.es
  (lu-zero). Use when Luipy asks about bastion, mbastion, PC reverse tunnel,
  or running a command on the connected PC through 127.0.0.1:2222.
---

# Bastion PoC (Maestro-internal)

Code: `maestro/bastion/`. Docs: `docs/bastion-poc.md`. Hub note: `#8066`.

```bash
cd /root/bots/maestro
.venv/bin/python -m maestro.bastion status
.venv/bin/python -m maestro.bastion exec -- whoami
.venv/bin/python -m maestro.bastion exec -- hostname
.venv/bin/python -m maestro.bastion pubkey
```

- Tunnel listen: `127.0.0.1:2222` (not public).
- Discord connect notice → Team Maza home `788074756044750891` / `1543636451890176040`.
- One PC at a time. No autossh. Closing the PC’s foreground SSH drops the bridge.
- PC setup is operator-side; do not invent keys in Discord.

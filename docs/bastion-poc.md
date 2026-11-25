# Maestro bastion PoC (reverse SSH)

Minimal bridge: one client PC opens `ssh mbastion.ldeluipy.es`; Maestro reaches that PC via `127.0.0.1:2222` on **lu-zero**.

All code lives in `maestro/bastion/` (`python3 -m maestro.bastion`). Not a separate service.

## Topology

```
PC  --ssh-->  mbastion.ldeluipy.es (lu-zero)
              RemoteForward 127.0.0.1:2222 -> 127.0.0.1:22
Maestro (same host)  --ssh-->  127.0.0.1:2222  (PC user + Maestro key)
```

Discord notice target (authorized home): guild `788074756044750891` / channel `1543636451890176040` (Team Maza Maestro home).

## One-time: bastion (lu-zero)

Already applied by the PoC install when present:

- System user `mbastion` (SSH auth only; no password)
- sshd drop-in `/etc/ssh/sshd_config.d/99-maestro-bastion-poc.conf`
- sudoers `/etc/sudoers.d/maestro-bastion-poc` — only  
  `python -m maestro.bastion session` as root (because Maestro lives under `/root`)
- ForceCommand → `sudo -n …/python -m maestro.bastion session`
- Keys under `data/bastion/` (host-local; private key not in git)
- DNS `mbastion.ldeluipy.es` A → lu-zero

Authorize the **PC’s** public key:

```bash
# on lu-zero, as root
mkdir -p /home/mbastion/.ssh
chmod 700 /home/mbastion/.ssh
# append the PC account pubkey:
#   echo 'ssh-ed25519 AAAA… pc-user@pc' >> /home/mbastion/.ssh/authorized_keys
chown -R mbastion:mbastion /home/mbastion/.ssh
chmod 600 /home/mbastion/.ssh/authorized_keys
```

Print Maestro→PC pubkey (install on the PC account Maestro will use):

```bash
cd /root/bots/maestro && python3 -m maestro.bastion pubkey
```

## One-time: client PC

1. Enable OpenSSH server (`sshd`) listening on `127.0.0.1:22` (or adapt forward).
2. Create/use the PC account (`MAESTRO_BASTION_PC_USER`, default `luipy`).
3. Append Maestro pubkey to that account’s `~/.ssh/authorized_keys`.
4. Add client SSH config (adapt user if needed):

```ssh-config
Host mbastion.ldeluipy.es
    User mbastion
    IdentityFile ~/.ssh/id_ed25519
    IdentitiesOnly yes
    RemoteForward 127.0.0.1:2222 127.0.0.1:22
    ExitOnForwardFailure yes
    ServerAliveInterval 15
    ServerAliveCountMax 3
    ControlMaster no
    ControlPath none
    ControlPersist no
    ForkAfterAuthentication no
```

5. Verify host key for `mbastion.ldeluipy.es` on first connect.

Do **not** use `ssh -N` for this PoC (session hook must run).

## Usage

```bash
# on PC (foreground — keep open)
ssh mbastion.ldeluipy.es
```

On success you should see readiness + Discord: `Device has just connected to the bastion.`

```bash
# on lu-zero / Maestro agents
cd /root/bots/maestro
python3 -m maestro.bastion status
python3 -m maestro.bastion exec -- whoami
python3 -m maestro.bastion exec -- hostname
```

## Behaviour notes

| Topic | Behaviour |
|-------|-----------|
| One device | Exclusive lock + bind `127.0.0.1:2222`. Second client fails (`ExitOnForwardFailure` / lock). First undisturbed. |
| Abrupt drop | sshd `ClientAliveInterval 15` × `ClientAliveCountMax 3` ≈ **45s** then session ends and lock releases. |
| Close bridge | Exit the foreground SSH (Ctrl-D / disconnect). Does **not** kill detached processes already started on the PC. |
| Notify failure | Logged; tunnel stays up. No retry loop. |
| Unauthorized destination | Skip notify; do not edit allowlists. |

## Rollback

```bash
# remove sshd drop-in + sudoers and reload (does not reboot)
rm -f /etc/ssh/sshd_config.d/99-maestro-bastion-poc.conf
rm -f /etc/sudoers.d/maestro-bastion-poc
sshd -t && systemctl reload ssh
# optional: disable user login
# usermod -L mbastion
# DNS: remove A mbastion via cdmon when desired
```

Code rollback: revert the Maestro git commit that added `maestro/bastion/`.

## Env / config overrides

Optional `config.json` → `bastion` object, or env:

- `MAESTRO_BASTION_PC_USER`
- `MAESTRO_BASTION_LISTEN_HOST` / `MAESTRO_BASTION_LISTEN_PORT`
- `MAESTRO_BASTION_NOTIFY_GUILD_ID` / `MAESTRO_BASTION_NOTIFY_CHANNEL_ID`
- `MAESTRO_BASTION_READY_TIMEOUT_S` / `MAESTRO_BASTION_READY_RETRY_S`

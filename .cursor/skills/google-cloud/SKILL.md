---
name: google-cloud
description: >-
  Maestro Google Cloud foundation: discover/enable Google APIs and inspect the
  Maestro GCP project via isolated gcloud + service account. Use when Luipy
  asks about Google Cloud, GCP, gcloud, enabling Google APIs, or the
  maestro-agent project. Product reads: google-play, google-search-console. Not for
  Gmail / Drive / Calendar / Analytics product integrations yet.
disable-model-invocation: true
---

# Google Cloud (Maestro foundation)

Opt-in. Load when Luipy names **Google Cloud** / **GCP** / **gcloud** / **Activa Google Cloud**, or asks to list/enable Google APIs on the Maestro project.

Not an MCP server. **Skill + helper CLI** on lu-zero. Prefer official `gcloud`; no extra Google client libraries.

## Scope (this PoC)

| In scope | Out of scope |
|----------|----------------|
| Auth, project inspect, API list/check/enable | Gmail / Drive / Calendar / Analytics / Search Console |
| List service accounts + SA IAM roles (read) | Enabling billing, mutating IAM, creating keys |
| Diagnose missing permissions (explain only) | Product CLIs (see below) |

Product skills reusing these credentials: **`google-play`**, **`google-search-console`**.

## Layout

| Layer | Role |
|-------|------|
| Skill + `reference.md` | When/how agents operate GCP safely |
| `scripts/google_cloud.py` | whoami, project, apis, service-accounts, roles, doctor |
| `.env` | Paths + project id (no private key inline) |
| `data/secrets/google/` | SA JSON + isolated `CLOUDSDK_CONFIG` + API caches (gitignored, mode 700/600) |

## Project lock

| Item | Value |
|------|-------|
| Host | `lu-zero` |
| Project | `maestro-agent-516111` |
| Service account | `maestro@maestro-agent-516111.iam.gserviceaccount.com` |
| Config dir | `data/secrets/google/gcloud-config` (`CLOUDSDK_CONFIG`) |

Do **not** target other GCP projects. Do **not** create credentials or change IAM from this skill.

## Credentials (host only)

| Env var | Role |
|---------|------|
| `GOOGLE_APPLICATION_CREDENTIALS` | Absolute path to SA JSON under `data/secrets/google/` |
| `GOOGLE_CLOUD_PROJECT` / `CLOUDSDK_CORE_PROJECT` | `maestro-agent-516111` |
| `CLOUDSDK_CONFIG` | Isolated gcloud config (not shared `~/.config/gcloud`) |

Load from process env or `/root/bots/maestro/.env`. **Never** print, log, commit, or post keys / tokens / JSON private keys to Discord.

## Expected IAM (already granted)

- `roles/serviceusage.serviceUsageAdmin`
- `roles/iam.serviceAccountAdmin`
- `roles/browser`

If an operation fails with `PERMISSION_DENIED`, report the hint from the CLI and ask Luipy to grant the role in GCP Console. **Do not** call `gcloud projects add-iam-policy-binding` unless Luipy explicitly approves a scoped change (default: refuse).

## CLI (preferred)

```bash
python3 /root/bots/maestro/scripts/google_cloud.py doctor
python3 /root/bots/maestro/scripts/google_cloud.py whoami
python3 /root/bots/maestro/scripts/google_cloud.py project
python3 /root/bots/maestro/scripts/google_cloud.py apis enabled
python3 /root/bots/maestro/scripts/google_cloud.py apis check androidpublisher.googleapis.com
python3 /root/bots/maestro/scripts/google_cloud.py apis available --filter androidpublisher
python3 /root/bots/maestro/scripts/google_cloud.py apis enable SOME_API.googleapis.com --yes
python3 /root/bots/maestro/scripts/google_cloud.py service-accounts
python3 /root/bots/maestro/scripts/google_cloud.py roles
```

## Rate limits / anti-spam

- Prefer `--filter` for available APIs. Never dump the full catalog to Discord.
- `enable` requires `--yes`. No loops, no polling watches.
- CLI uses bounded retries with exponential backoff on transient errors; caches enabled (5m) and optional available (24h) lists under `data/secrets/google/cache/`.
- Do **not** enable billing. Do **not** disable APIs without explicit approval.

## Safety

- **No secrets on Discord** (tokens, SA JSON, private keys, `.env`).
- Restrict filesystem modes: dirs `700`, credential/cache files `600`.
- Project-locked to `maestro-agent-516111`.
- Enabling an API ≠ product access (e.g. Play Console still needs manual linking).

## Related

- Play Console reads: skill `google-play` + `scripts/google_play.py`.
- Search Console: skill `google-search-console` + `scripts/google_search_console.py`.
- Details + examples: `reference.md` in this skill directory.
- Redmine Maestro hub: `#8066`.

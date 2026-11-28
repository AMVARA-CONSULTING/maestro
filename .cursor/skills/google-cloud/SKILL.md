---
name: google-cloud
description: >-
  Luipy-only Google Cloud foundation (GCP project maestro-agent-516111):
  discover/enable Google APIs and inspect the Maestro SA project. Never Amvara.
  Use when Luipy asks about Google Cloud, GCP, gcloud, enabling Google APIs, or
  catalog google-luipy. Product skills: google-play, google-play-reporting,
  google-search-console, google-calendar, google-analytics, google-tag-manager.
disable-model-invocation: true
---

# Google Cloud (Luipy foundation)

Opt-in. Load when Luipy names **Google Cloud** / **GCP** / **gcloud** / **Activa Google Cloud**, binds catalog **`google-luipy`**, or asks to list/enable Google APIs on the Maestro Luipy project.

Not an MCP server. **Skill + helper CLI** on lu-zero. Prefer official `gcloud`; no extra Google client libraries.

## Ownership (hard rule — never Amvara)

| Item | Owner |
|------|-------|
| GCP `maestro-agent-516111` | **Luipy** |
| SA `maestro@maestro-agent-516111.iam.gserviceaccount.com` | **Luipy** |
| Catalog | **`google-luipy`** |

Do **not** use this skill, SA, or project for AMVARA / KM0 / Satisfecho Google work. Amvara Google asks → refuse and clarify (this is Luipy-only).

## Scope

| In scope | Out of scope |
|----------|----------------|
| Auth, project inspect, API list/check/enable | Gmail / Drive / GA product apps (Calendar → `google-calendar`) |
| List service accounts + SA IAM roles (read) | Enabling billing, mutating IAM, creating keys |
| Diagnose missing permissions (explain only) | Any Amvara GCP project |

Product skills (same Luipy ownership): **`google-play`**, **`google-play-reporting`**, **`google-search-console`**, **`google-calendar`**, **`google-analytics`**, **`google-tag-manager`**.

## Layout

| Layer | Role |
|-------|------|
| Skill + `reference.md` | When/how agents operate GCP safely |
| Catalog `google-luipy` | Bound-project CONTEXT pack |
| `scripts/google_cloud.py` | whoami, project, apis, service-accounts, roles, doctor |
| `.env` | Paths + project id (no private key inline) |
| `data/secrets/google/` | SA JSON + isolated `CLOUDSDK_CONFIG` + caches (gitignored, 700/600) |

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
python3 /root/bots/maestro/scripts/google_cloud.py apis check searchconsole.googleapis.com
python3 /root/bots/maestro/scripts/google_cloud.py apis available --filter searchconsole
python3 /root/bots/maestro/scripts/google_cloud.py apis enable SOME_API.googleapis.com --yes
python3 /root/bots/maestro/scripts/google_cloud.py service-accounts
python3 /root/bots/maestro/scripts/google_cloud.py roles
```

## Rate limits / anti-spam (ban risk)

Google may **permanently ban** the SA/project for API abuse.

- Prefer `--filter`. Never dump the full available-API catalog to Discord.
- `enable` requires `--yes`. No loops, no polling watches.
- **Minimum calls.** Prefer cache. CLI: bounded backoff for true transients only.
- **On failure: stop.** Report once. Do **not** re-run the same failing call, fan
  out parallel retries, or “check again” in a loop — ban risk is real.
- **No real spend** (absolute): see Safety. Do **not** enable billing. Do **not**
  disable APIs without explicit approval.

## Safety

### No real spend (absolute)

**Never** run an action that can create **real economic cost** (enable/link
billing, paid APIs, Cloud Run/Functions/Storage chargeable use, Maps/Places,
paid AI, quota upgrades that unlock paid tiers, etc.). If spend risk is unclear:
**stop** and ask Luipy. Default = refuse. Enabling APIs must not be used to
“fix” a billing requirement.

### Other

- **No secrets on Discord** (tokens, SA JSON, private keys, `.env`).
- Restrict filesystem modes: dirs `700`, credential/cache files `600`.
- Project-locked to `maestro-agent-516111` (Luipy).
- Enabling an API ≠ product access (Play / GSC still need Console linking).

## Related

- Catalog pack: `contexts/google-luipy/CONTEXT.md`
- Play: skill `google-play` + `scripts/google_play.py`
- Search Console: skill `google-search-console` + `scripts/google_search_console.py`
- Calendar: skill `google-calendar` + `scripts/google_calendar.py`
- Analytics GA4: skill `google-analytics` + `scripts/google_analytics.py`
- Tag Manager: skill `google-tag-manager` + `scripts/google_tag_manager.py`
- Play Reporting / Vitals: skill `google-play-reporting` + `scripts/google_play_reporting.py`
- Details: `reference.md`
- Redmine hub: `#8066`

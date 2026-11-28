# Google Cloud foundation — reference

## Ownership

**Luipy only.** GCP project `maestro-agent-516111` and the Maestro SA are not Amvara.
Catalog id: `google-luipy`. Never use for AMVARA / KM0 Google work.

## No real spend (absolute)

Never create billable resources, enable/link billing, or call paid Google
services that incur charges. If enable/use fails for billing: stop and report.
Never “fix” billing from Maestro.

## No API spam / ban risk (absolute)

On any hard failure (403/401/billing/invalid): **stop**. Do not loop retries at
the agent layer. Permanent Google bans are possible.

## Authentication

1. Service-account JSON lives at `data/secrets/google/maestro-agent-516111.json` (mode `600`).
2. Isolated gcloud state: `data/secrets/google/gcloud-config` (`CLOUDSDK_CONFIG`, mode `700`).
3. Maestro `.env` points at those paths (`GOOGLE_APPLICATION_CREDENTIALS`, `CLOUDSDK_*`, `GOOGLE_CLOUD_PROJECT`).
4. `scripts/google_cloud.py` loads `.env`, sets the env for every `gcloud` child, and never prints secret material.

Activate / re-activate (host only, rare):

```bash
export CLOUDSDK_CONFIG=/root/bots/maestro/data/secrets/google/gcloud-config
export GOOGLE_APPLICATION_CREDENTIALS=/root/bots/maestro/data/secrets/google/maestro-agent-516111.json
gcloud auth activate-service-account --key-file="$GOOGLE_APPLICATION_CREDENTIALS" --project=maestro-agent-516111
```

Prefer the CLI `doctor` / `whoami` after any credential move.

## CLI commands

| Command | Purpose | API cost |
|---------|---------|----------|
| `whoami` | Active SA + project | 1 (auth list) |
| `project` | Project describe | 1 |
| `apis enabled` | Enabled services | 1 (cached ~5m) |
| `apis available --filter X` | Search Discovery preferred catalog (cached 24h) | 0–1 |
| `apis available --all --limit N` | Preferred Discovery list (cached; not full GCP marketplace) | 0–1 |
| `apis check NAME` | Enabled? | uses enabled cache |
| `apis enable NAME --yes` | Enable + verify | 1 enable + verify |
| `service-accounts` | List SAs | 1 |
| `roles` | Roles on Maestro SA | 1 |
| `doctor` | Auth + baseline APIs | few |

`apis enable` refuses without `--yes`. No disable / billing / IAM mutate commands.

## Caching

| Cache file | TTL | Notes |
|------------|-----|-------|
| `data/secrets/google/cache/enabled_apis.json` | 5 minutes | Invalidated after successful enable |
| `data/secrets/google/cache/available_apis.json` | 24 hours | Discovery `preferred=true` directory (never `gcloud services list --available`) |

Cache files mode `600`. Safe to delete; next command rebuilds.

## Retries

Transient failures (429 / 5xx / timeout markers) → up to 4 retries with exponential backoff (`1.5s * 2^attempt`). Non-transient permission errors fail immediately with a human hint.

## Permission hints

| Symptom | Manual action (Luipy / Console) |
|---------|----------------------------------|
| `serviceusage.services.enable` denied | Grant `roles/serviceusage.serviceUsageAdmin` |
| `iam.serviceAccounts.list` denied | Grant `roles/iam.serviceAccountViewer` or Admin |
| `resourcemanager.projects.get` denied | Grant `roles/browser` or Viewer |
| Billing / paid-API errors | Stop. Never enable billing or spend from Maestro. Ask Luipy. |

## PoC validation (Bootstrap)

Verified on lu-zero:

- `androidpublisher.googleapis.com` enabled and listed as `ENABLED`.
- Baseline: Service Usage, IAM, Cloud Resource Manager enabled.
- SA roles: `serviceUsageAdmin`, `serviceAccountAdmin`, `browser`.

Enabling `androidpublisher` does **not** grant Play Console access; that remains a separate manual product step.

## Reuse for future Google products

1. Keep using this SA + isolated `CLOUDSDK_CONFIG`.
2. Enable the product API via `apis enable … --yes` (after Luipy OK if billable risk).
3. Add a **new** product skill (Play / Calendar / GSC / GA4 / GTM / …) that calls
   this CLI for API readiness, then uses the product API with its own scope —
   do not fold product logic into this foundation skill.
4. Product skills today: `google-play`, `google-play-reporting`, `google-search-console`,
   `google-calendar`, `google-analytics`, `google-tag-manager` (all Luipy / `google-luipy`).
5. Still never post credentials to Discord.

## Security checklist

- [ ] SA JSON not under `/tmp`, not in git (`data/` gitignored)
- [ ] Dirs `700`, files `600`
- [ ] No secrets in skill docs, Discord, or Redmine notes
- [ ] Project locked to `maestro-agent-516111`
- [ ] No real spend / no billing enable; no IAM mutate; no API disable without explicit OK

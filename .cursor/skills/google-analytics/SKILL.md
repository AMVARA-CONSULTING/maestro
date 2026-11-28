---
name: google-analytics
description: >-
  Luipy-only GA4 read reports (Serralleria Solidària – Web and other granted
  properties). Never Amvara. Traffic, acquisition, pages, events, ecommerce,
  realtime via analytics.readonly. Use when Luipy asks about Google Analytics,
  GA4, Activa Google Analytics, or catalog google-luipy. Strictly read-only;
  no GA4/GTM/event mutations. No real spend. No API spam.
disable-model-invocation: true
---

# Google Analytics GA4 (Luipy)

Opt-in. Load when Luipy names **Google Analytics** / **GA4** / **Activa Google Analytics**, binds **`google-luipy`**, or asks for Serralleria / Luipy web traffic reports via API.

Not an MCP server. **Skill + helper CLI** on lu-zero. Reuses **google-cloud** Luipy SA. Scope (read-only only):

`https://www.googleapis.com/auth/analytics.readonly`

## Ownership

| Item | Owner |
|------|-------|
| GA4 properties granted to Maestro SA | **Luipy** |
| Catalog | **`google-luipy`** (same pack as other Google skills) |
| Never | Amvara GA4 properties |

## Defaults / registry

| Item | Value |
|------|-------|
| Serralleria measurement ID | `G-TS9QP8HY4H` |
| Registry | `config/google/ga4_properties.json` |
| Env | `GOOGLE_ANALYTICS_PROPERTY_ID=properties/NNNN` |

Discovery uses Admin `accountSummaries`. If empty, set the numeric property id in the registry or env (from GA Admin URL `…/pNNNN/…`).

## CLI

```bash
python3 /root/bots/maestro/scripts/google_analytics.py doctor
python3 /root/bots/maestro/scripts/google_analytics.py properties
python3 /root/bots/maestro/scripts/google_analytics.py traffic --property serralleria --days 28 --compare
python3 /root/bots/maestro/scripts/google_analytics.py acquisition --property properties/123 --limit 20
python3 /root/bots/maestro/scripts/google_analytics.py pages --days 7
python3 /root/bots/maestro/scripts/google_analytics.py events --days 7
python3 /root/bots/maestro/scripts/google_analytics.py ecommerce --days 28
python3 /root/bots/maestro/scripts/google_analytics.py realtime --property serralleria
```

## Safety

- **Read-only:** never create/update GA4 settings, GTM, events, conversions, audiences.
- **No real spend** (absolute).
- **No API spam / ban risk:** minimum calls, cache, **stop on failure** (no retry storms).
- Prefer small `--limit` / `--days`. Realtime: rare, not polled.

## Related

- Catalog: `contexts/google-luipy/CONTEXT.md`
- Foundation: `google-cloud` (`analyticsdata` + `analyticsadmin` APIs)
- Details: `reference.md`
- Redmine: `#8066` (Serra analytics docs also `#8465`)

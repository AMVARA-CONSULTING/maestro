---
name: google-search-console
description: >-
  Luipy-only Google Search Console (ldeluipy.es, serralleriasolidaria.cat).
  Never Amvara. List properties, Search Analytics, URL Inspection, sitemap
  HTML audit (not Page-indexing report), sitemap list/get (submit/delete gated).
  Use when Luipy asks about Search Console, GSC, SEO queries, URL inspection,
  indexing emails, sitemaps, Activa Google Search Console, or catalog
  google-luipy. Read-only by default; never mutate serralleria.
disable-model-invocation: true
---

# Google Search Console (Luipy)

Opt-in. Load when Luipy names **Search Console** / **GSC** / **Activa Google Search Console**, binds catalog **`google-luipy`**, or asks for Luipy property analytics / URL inspection / sitemaps via API.

Not an MCP server. **Skill + helper CLI** on lu-zero. Reuses **google-cloud** Luipy credentials. JWT scopes:

| Mode | Scope |
|------|-------|
| Reads | `https://www.googleapis.com/auth/webmasters.readonly` |
| Mutations | `https://www.googleapis.com/auth/webmasters` (requires `--yes`) |

## Ownership (hard rule — never Amvara)

| Item | Owner |
|------|-------|
| GSC properties below | **Luipy** |
| GCP / SA | **Luipy** (`google-luipy`) |

Do **not** use this skill for Amvara / KM0 / amvara.de Search Console properties. Amvara GSC asks → refuse and clarify.

## Known properties (Luipy grants)

| Property | Notes |
|----------|-------|
| `sc-domain:ldeluipy.es` | Full user — reads OK; sitemap writes need `--yes` |
| `sc-domain:serralleriasolidaria.cat` | Full user — **reads only**; mutations **refused** |

## Layout

| Layer | Role |
|-------|------|
| Skill + `reference.md` | When/how agents operate GSC |
| Catalog `google-luipy` | Bound-project CONTEXT |
| `scripts/google_search_console.py` | CLI |
| `scripts/google_cloud.py` | Shared Luipy secrets / API enable |
| `data/secrets/google/cache/searchconsole/` | Tokens + response caches |

## CLI (preferred)

```bash
python3 /root/bots/maestro/scripts/google_search_console.py doctor
python3 /root/bots/maestro/scripts/google_search_console.py sites
python3 /root/bots/maestro/scripts/google_search_console.py analytics --site sc-domain:ldeluipy.es --dimensions query --limit 10
python3 /root/bots/maestro/scripts/google_search_console.py inspect --site sc-domain:ldeluipy.es --url https://ldeluipy.es/
python3 /root/bots/maestro/scripts/google_search_console.py audit --site sc-domain:ldeluipy.es --max-urls 80
python3 /root/bots/maestro/scripts/google_search_console.py sitemaps list --site sc-domain:serralleriasolidaria.cat
```

`audit` = local sitemap/HTML check (canonical / noindex). Optional `--inspect-limit N` (hard cap 10) only for FIX/CHECK rows. **Does not** replace GSC Page-indexing UI (Google has no API for reason→URL lists). Never remove `/lab/` from sitemaps without an explicit Luipy ask.

Sitemap **submit/delete** require `--yes` and are **blocked** for serralleria. Do not call them during validation.

## Safety

### No real spend (absolute)

**Never** take actions that can create **real economic cost** (paid Google
products, billing changes, chargeable APIs). GSC reads/analytics/inspect are
fine within free quotas; do not chase paid SEO add-ons or billable side APIs.
Unclear spend risk → **stop** and ask Luipy.

### No API spam / ban risk (absolute)

GSC / Google can **permanently ban** abusive use (especially URL Inspection).

- Minimum calls. Prefer cache. Small `--limit`. No polling.
- **On failure: stop** — do not retry analytics/inspect in a loop.
- Never bulk-inspect URLs. Never hammer sitemap submit.
- CLI bounded backoff for transients only; agents must not add more retries.

### Other

- **No secrets on Discord.**
- Prefer reads. No property add/delete from this CLI.
- Serralleria: never submit/delete sitemaps (hard refuse in CLI).
- Luipy properties only — never Amvara GSC.

## Related

- Catalog: `contexts/google-luipy/CONTEXT.md`
- Foundation: `google-cloud`
- Details: `reference.md`
- Redmine: `#8066`

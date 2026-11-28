---
name: google-search-console
description: >-
  Google Search Console for Maestro: list properties, Search Analytics,
  URL Inspection, and sitemap list/get (submit/delete gated). Use when Luipy
  asks about Search Console, GSC, SEO queries/impressions, URL inspection,
  sitemaps, ldeluipy.es, or serralleriasolidaria.cat via API. Reuses google-cloud
  SA credentials. Read-only by default; never mutate serralleria.
disable-model-invocation: true
---

# Google Search Console (Maestro)

Opt-in. Load when Luipy names **Search Console** / **GSC** / **Activa Google Search Console**, or asks for property analytics / URL inspection / sitemaps via API.

Not an MCP server. **Skill + helper CLI** on lu-zero. Reuses **google-cloud** credentials. JWT scopes:

| Mode | Scope |
|------|-------|
| Reads | `https://www.googleapis.com/auth/webmasters.readonly` |
| Mutations | `https://www.googleapis.com/auth/webmasters` (requires `--yes`) |

## Known properties (Luipy grants)

| Property | Notes |
|----------|-------|
| `sc-domain:ldeluipy.es` | Full user — reads OK; sitemap writes need `--yes` |
| `sc-domain:serralleriasolidaria.cat` | Full user — **reads only**; mutations **refused** |

## Layout

| Layer | Role |
|-------|------|
| Skill + `reference.md` | When/how agents operate GSC |
| `scripts/google_search_console.py` | CLI |
| `scripts/google_cloud.py` | Shared secrets / API enable |
| `data/secrets/google/cache/searchconsole/` | Tokens + response caches |

## CLI (preferred)

```bash
python3 /root/bots/maestro/scripts/google_search_console.py doctor
python3 /root/bots/maestro/scripts/google_search_console.py sites
python3 /root/bots/maestro/scripts/google_search_console.py analytics --site sc-domain:ldeluipy.es --dimensions query --limit 10
python3 /root/bots/maestro/scripts/google_search_console.py inspect --site sc-domain:ldeluipy.es --url https://ldeluipy.es/
python3 /root/bots/maestro/scripts/google_search_console.py sitemaps list --site sc-domain:serralleriasolidaria.cat
```

Sitemap **submit/delete** require `--yes` and are **blocked** for serralleria. Do not call them during validation.

## Safety

- **No secrets on Discord.**
- Prefer reads. No billing. No property add/delete from this CLI.
- Serralleria: never submit/delete sitemaps (hard refuse in CLI).
- Cache + bounded retries; avoid analytics spam (default small `--limit`, cached windows).

## Related

- Foundation: `google-cloud` (enable `searchconsole.googleapis.com`).
- Details: `reference.md`.
- Redmine: `#8066`.

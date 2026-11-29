# Google Search Console — reference

## Ownership

**Luipy only** (`sc-domain:ldeluipy.es`, `sc-domain:serralleriasolidaria.cat`).
Catalog `google-luipy`. Never Amvara / KM0 Search Console properties.

## No real spend (absolute)

Never enable billing or call paid Google services that incur charges. Stay on
free GSC read paths; stop if a step might bill.

## No API spam / ban risk (absolute)

On failure: stop. Never loop URL Inspection or analytics. Ban risk is real.

## Authentication

1. Same SA as google-cloud: `data/secrets/google/maestro-agent-516111.json`.
2. JWT → `https://oauth2.googleapis.com/token` with Webmasters scopes.
3. Tokens cached under `data/secrets/google/cache/searchconsole/` (mode `600`).
4. GCP API: `searchconsole.googleapis.com` (enable via `google_cloud.py apis enable … --yes`).

## Endpoints used

| Op | HTTP |
|----|------|
| List sites | `GET https://www.googleapis.com/webmasters/v3/sites` |
| Get site | `GET …/sites/{siteUrl}` |
| Analytics | `POST …/sites/{siteUrl}/searchAnalytics/query` |
| Sitemaps list | `GET …/sites/{siteUrl}/sitemaps` |
| Sitemap get | `GET …/sites/{siteUrl}/sitemaps/{feedpath}` |
| Sitemap submit | `PUT …/sites/{siteUrl}/sitemaps/{feedpath}` |
| Sitemap delete | `DELETE …/sites/{siteUrl}/sitemaps/{feedpath}` |
| URL Inspection | `POST https://searchconsole.googleapis.com/v1/urlInspection/index:inspect` |

`siteUrl` examples: `sc-domain:ldeluipy.es`, `https://www.example.com/` (URL-prefix must end with `/`).

## CLI

```bash
python3 /root/bots/maestro/scripts/google_search_console.py whoami
python3 /root/bots/maestro/scripts/google_search_console.py doctor
python3 /root/bots/maestro/scripts/google_search_console.py sites
python3 /root/bots/maestro/scripts/google_search_console.py site --site sc-domain:ldeluipy.es
python3 /root/bots/maestro/scripts/google_search_console.py analytics --site sc-domain:ldeluipy.es --days 7 --dimensions query,page --limit 25
python3 /root/bots/maestro/scripts/google_search_console.py inspect --site sc-domain:serralleriasolidaria.cat --url https://serralleriasolidaria.cat/
python3 /root/bots/maestro/scripts/google_search_console.py audit --site sc-domain:ldeluipy.es --max-urls 80
python3 /root/bots/maestro/scripts/google_search_console.py audit --site sc-domain:ldeluipy.es --inspect-limit 3
python3 /root/bots/maestro/scripts/google_search_console.py sitemaps list --site sc-domain:ldeluipy.es
python3 /root/bots/maestro/scripts/google_search_console.py sitemaps get --site sc-domain:ldeluipy.es --feed https://ldeluipy.es/sitemap.xml
# writes (never on serralleria):
python3 /root/bots/maestro/scripts/google_search_console.py sitemaps submit --site sc-domain:ldeluipy.es --feed https://ldeluipy.es/sitemap.xml --yes
```

Default analytics window: last 7 days ending ~3 days ago (GSC lag).

`audit` fetches listed sitemap feeds over HTTP, parses HTML for canonical/noindex,
classifies KEEP/FIX/IGNORE/CHECK. Optional `--inspect-limit` (cap 10) runs URL
Inspection only on FIX/CHECK. Stops further inspect on first API failure.
Not a substitute for the Console **Page indexing** report (no public API).

## Caching / retries

| Cache | TTL |
|-------|-----|
| Tokens | ~expires_in − 60s |
| sites / sitemaps list | 5 minutes |
| analytics query key | 10 minutes |

Transient 429/5xx → up to 4 retries with exponential backoff.

## Protected property

Mutations matching `serralleriasolidaria.cat` / `serralleria` are **always refused**, even with `--yes`.

## Validation snapshot (read-only)

* Both domain properties visible with `siteFullUser`.
* ldeluipy: 3 sitemaps; analytics rows present; homepage inspect PASS / indexed.
* serralleria: 1 sitemap; analytics rows present; homepage inspect PASS / indexed.
* No sitemap submit/delete executed during validation.

## Gaps

| Item | Notes |
|------|-------|
| Property add/delete | Not implemented |
| Page indexing report | UI only — no API to list reasons/examples by date |
| Inspect quota | Daily inspect limits apply — do not loop |
| Analytics completeness | API returns top rows, not necessarily all queries |
| Restricted users | If permission drops below Full/Restricted needed for an op, doctor/hint explains Console fix |

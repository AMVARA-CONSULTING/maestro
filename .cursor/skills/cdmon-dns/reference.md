# Multi-account DNS — reference

## Account registry (no secrets)

| File | Role |
|------|------|
| `config/dns/providers.json` | Provider adapters (`cdmon` ready; `joker` soft-deleted) |
| `config/dns/accounts.json` | Account ids, provider link, env var names, aliases |

Secrets: `.env` only (`CDMON_API_KEY` = Luipy/`cdmon-1`, `CDMON_API_KEY_2` = AMVARA/`cdmon-2`). Never Discord. **Never mix** Luipy and AMVARA accounts. joker is soft-deleted (`accounts --all`).

```bash
python3 /root/bots/maestro/scripts/cdmon_dns.py accounts
python3 /root/bots/maestro/scripts/cdmon_dns.py --account cdmon-1 zones
```

---

# cdmon Domains & DNS API — verified contract

Sources used while building the Maestro skill:

- Official production base URL and POST/`apikey` pattern from the Domains API Blueprint (`apiary.apib` / Apiary).
- Marketing/help pages for activation and product scope (not for inventing alternate REST shapes).
- Live Apiary HTML (`apidedominios.docs.apiary.io`) returned **502** at build time; Blueprint text is the contract source of truth until Apiary recovers.

## Confirmed

### Base URL

```text
https://api-domains.cdmon.services/api-domains/
```

Example: `https://api-domains.cdmon.services/api-domains/getDnsRecords`

### Authentication

Every request:

```http
Accept: application/json
Content-Type: application/json
apikey: <account API key>
```

Key comes from the account’s `env_api_key` (default account `cdmon-1` → `CDMON_API_KEY`). Not `Authorization: Bearer` for this Domains API.

### Envelope

Request:

```json
{"data": { }}
```

Success often includes `"status": "ok"`. Failure may be HTTP 403/500 and/or `"status": "ko"`.

### DNS endpoints (focus)

| Operation | Path | Body (inside `data`) |
|-----------|------|----------------------|
| List domains (zones) | `domains/list` | `extended_info`: `0` or `1` |
| List records | `getDnsRecords` | `domain` |
| Create record | `dnsrecords/create` | `domain`, `type`, `ttl`, `host`, `destination` (TXT often `value`) |
| Edit record | `dnsrecords/edit` | `domain`, `current` `{host,type}`, `new` `{ttl?, destination?}` |
| Delete record | `dnsrecords/delete` | `domain`, `type`, `host` |
| Endpoint health | `status` | `action` e.g. `getdnsrecords`, `creatednsrecords` |

### Mutable record types (documented)

Create / edit / delete documentation text: **A**, **CNAME**, **TXT** only.

List responses may include other types (e.g. `NS`). Treat write support for **AAAA, MX, SRV, CAA** as **unresolved** until confirmed.

### Host formatting

- Apex: `"host": "@"`
- Subdomain label: `"www"`, `"_dmarc"`, …
- TTL examples in docs: `900`, `3600`, …

### Create example (A)

```json
{
  "data": {
    "domain": "example.com",
    "type": "A",
    "ttl": 900,
    "host": "@",
    "destination": "203.0.113.10"
  }
}
```

### Create example (TXT)

Prefer `value` for TXT (CLI maps `--destination` → `value`):

```json
{
  "data": {
    "domain": "example.com",
    "type": "TXT",
    "ttl": 300,
    "host": "_acme-challenge",
    "value": "token"
  }
}
```

### Edit example

```json
{
  "data": {
    "domain": "example.com",
    "current": {"host": "www", "type": "A"},
    "new": {"ttl": 900, "destination": "203.0.113.20"}
  }
}
```

Note: selection is by `host` + `type`. If the zone has multiple A records for the same host with different destinations, the API shape does not include a record id in the public edit example — Maestro CLI requires `--match-destination` and refuses ambiguous matches before calling edit.

### List example (response shape)

```json
{
  "status": "ok",
  "data": {
    "msg": "DNS records for domain test.com",
    "result": [
      {"type": "TXT", "host": "_dmarc", "ttl": 900, "value": "v=DMARC1; …"},
      {"type": "NS", "host": "@", "ttl": 3600, "value": "ns1.cdmon.net"}
    ]
  }
}
```

## Unresolved / do not invent

- Pagination / rate-limit headers (not described in the Blueprint sections used).
- Stable per-record numeric ids for edit/delete (examples use host+type only).
- Write support for AAAA, MX, SRV, CAA.
- Whether edit replaces one RRset member or all records matching host+type when duplicates exist.
- Alternate base URL `https://api.cdmon.com/v1/` from marketing curl samples (different product surface).

Ask Luipy for sanitized docs/examples if any of the above blocks a real change.

## Maestro CLI mapping

| Intent | Command |
|--------|---------|
| List accounts | `…/cdmon_dns.py accounts` |
| Health | `…/cdmon_dns.py --account cdmon-1 status getdnsrecords` |
| Zones | `…/cdmon_dns.py -a cdmon-1 zones` |
| Records | `…/cdmon_dns.py --account cdmon-1 list <domain>` |
| Create dry-run | `…/cdmon_dns.py --account cdmon-1 add … --dry-run` |
| Update dry-run | `…/cdmon_dns.py update … --dry-run` |

Script path: `/root/bots/maestro/scripts/cdmon_dns.py`

## joker.com (soft-deleted)

Provider and account marked `soft_deleted` in the registry (2026-11-24). Hidden from default `accounts`. Re-enable later with confirmed API docs + credentials. Do not invent DMAPI endpoints.

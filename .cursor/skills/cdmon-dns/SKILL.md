---
name: cdmon-dns
description: >-
  Manage Luipy DNS zones on cdmon via the Domains & DNS API. Use when Luipy asks
  to list domains/zones, list or change DNS records (A/CNAME/TXT), dry-run a
  DNS change, verify a record, or operate CDMON DNS from Maestro.
---

# cdmon DNS (Domains & DNS API)

Not an MCP server. **Maestro skill + helper CLI** for cdmon DNS on lu-zero.

| Layer | Role |
|-------|------|
| Skill + `reference.md` | When/how agents operate DNS safely |
| `scripts/cdmon_dns.py` | List zones/records, add, update, dry-run |
| `.env` `CDMON_API_KEY` | Secret (never Discord) |

## When to use

- Luipy asks about **cdmon**, **CDMON**, DNS for domains hosted there, zone records, apex/`@`, TXT verification, or changing an A/CNAME target.
- Need a **dry-run** of a DNS create/update before a live mutation.

Do **not** use this skill to invent endpoints. If docs are incomplete, ask Luipy for the missing Apiary/OpenAPI section (never for the API key in chat).

## Credentials (host only)

| Key | Role |
|-----|------|
| `CDMON_API_KEY` | Domains API key from cdmon Control Panel → User and security / API Key |

Load from process env or `/root/bots/maestro/.env`. **Never** print, log, commit, or post the key to Discord.

Activation guide: https://helpdesk.cdmon.com/portal/en/kb/articles/domains-api-and-dns

## Verified API contract (do not guess)

Live Apiary HTML may 502; contract is confirmed from the official API Blueprint / production notes:

| Item | Value |
|------|--------|
| Base URL | `https://api-domains.cdmon.services/api-domains/` |
| Auth | HTTP header `apikey: <CDMON_API_KEY>` (not Bearer) |
| Style | **POST** only; body `{"data": {…}}`; JSON |
| Zone list | `POST domains/list` |
| Record list | `POST getDnsRecords` with `domain` |
| Create | `POST dnsrecords/create` — official docs: **A, CNAME, TXT** |
| Edit | `POST dnsrecords/edit` — `current` `{host,type}` + `new` fields |
| Delete | `POST dnsrecords/delete` — `host` + `type` (not wired in CLI by default) |

Marketing pages mentioning `Authorization: Bearer` / `https://api.cdmon.com/v1/…` are **not** the Domains API Blueprint used here. Prefer the table above.

**AAAA / MX / SRV / CAA:** listing may show various types; official create/edit/delete text only documents **A, CNAME, TXT**. Do not claim write support for other types unless Luipy supplies confirming docs. Ask rather than guess.

Details + examples: `reference.md` in this skill directory.

## CLI (preferred)

```bash
python3 /root/bots/maestro/scripts/cdmon_dns.py status getdnsrecords
python3 /root/bots/maestro/scripts/cdmon_dns.py zones
python3 /root/bots/maestro/scripts/cdmon_dns.py list example.com
python3 /root/bots/maestro/scripts/cdmon_dns.py list example.com --host @ --type A
```

### Create A (dry-run first)

```bash
python3 /root/bots/maestro/scripts/cdmon_dns.py add example.com \
  --host www --type A --destination 203.0.113.10 --ttl 900 --dry-run
```

Live create only after Luipy explicitly asks for a live mutation (omit `--dry-run`).

### Change A IP (unambiguous)

```bash
python3 /root/bots/maestro/scripts/cdmon_dns.py update example.com \
  --host www --type A --destination 203.0.113.20 --dry-run
```

If several records share the same host+type, pass `--match-destination <current>` so the CLI does not pick the first match.

### TXT verification (dry-run)

```bash
python3 /root/bots/maestro/scripts/cdmon_dns.py add example.com \
  --host _acme-challenge --type TXT \
  --destination 'challenge-token-here' --ttl 300 --dry-run
```

## Host naming (apex vs subdomain)

- Apex / root of the zone → host **`@`** (cdmon convention in API examples).
- Subdomain → relative label only (`www`, `_dmarc`, `mail`), **not** the FQDN, unless Luipy’s verified docs say otherwise for a specific call.
- Do not silently rewrite `@` ↔ empty ↔ bare domain.

## Safety rules

1. **Read before write.** Always `list` (or dry-run, which lists first) before mutating.
2. **Dry-run by default** in agent proposals. Live create/update only on explicit operator request.
3. **No silent first-match.** If host+type is ambiguous, show candidates and stop.
4. **Preserve unrelated records.** Scope updates to one identified record.
5. **No blind mutation retries** on rate-limit / validation / auth errors.
6. **No secrets on Discord.** Never echo `CDMON_API_KEY`.
7. **No live DNS mutations** during skill install / self-tests. Mock or read-only only.
8. **Do not spam the API.** Minimum calls: `zones` once, then `list` only for the target domain(s). Stop when the answer is found. Never fan-out list/create across every zone “just in case”. No polling loops. No retry storms.

## Verification after a live change

1. API read-back: `list <domain> --host … --type …`
2. Authoritative DNS (when useful):

```bash
dig +short A www.example.com @ns1.cdmon.net
dig +short TXT _acme-challenge.example.com @ns1.cdmon.net
```

Propagation can lag TTL; report both API and dig results.

## Troubleshooting

| Symptom | Likely cause | Action |
|---------|--------------|--------|
| Missing key exit | `CDMON_API_KEY` unset | Ask Luipy where to place the key (host `.env`); never request it in Discord |
| HTTP 403 / status ko auth | Bad/revoked key | Confirm key active in cdmon panel; regenerate only if Luipy asks |
| Validation / type rejected | Unsupported type or bad host/TTL | Stick to A/CNAME/TXT; check apex `@` |
| Ambiguous update exit 5 | Several same host+type | Pass `--match-destination` |
| Transport / timeout | Network or cdmon outage | `status getdnsrecords`; do not retry mutations blindly |
| Docs incomplete | Apiary down / type unclear | Ask Luipy for sanitized examples or Blueprint export — never invent endpoints |

## Missing documentation

If authentication, identifiers, pagination, rate limits, or type-specific fields are unclear:

- Ask Luipy for the **missing doc section** or a sanitized request/response example.
- Distinguish **confirmed** (this skill + Blueprint) from **unresolved**.
- Never ask for the raw API key in Discord.

## Related

- Overview: https://www.cdmon.com/en/domains/api
- Technical docs (may 502): https://apidedominios.docs.apiary.io/
- Activation: https://helpdesk.cdmon.com/portal/en/kb/articles/domains-api-and-dns
- Redmine Maestro hub for product notes: `#8066`

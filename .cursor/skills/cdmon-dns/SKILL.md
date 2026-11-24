---
name: cdmon-dns
description: >-
  Manage Luipy DNS across multiple registrar accounts (cdmon ×2 ready; joker.com
  stub) via Maestro CLI. Use when Luipy asks to list domains/zones, list or change
  DNS records (A/CNAME/TXT), dry-run a DNS change, verify a record, pick a DNS
  account, or operate CDMON / joker DNS from Maestro.
---

# Multi-account DNS (cdmon + joker stub)

Not an MCP server. **Maestro skill + helper CLI** on lu-zero.

| Layer | Role |
|-------|------|
| Skill + `reference.md` | When/how agents operate DNS safely |
| `config/dns/providers.json` | Provider adapters (cdmon ready, joker stub) — no secrets |
| `config/dns/accounts.json` | Account instances (id, provider, env var name) — no secrets |
| `scripts/cdmon_dns.py` | List accounts/zones/records, add, update, dry-run |
| `.env` per-account keys | Secrets (never Discord) |

**Layout choice (B):** providers and accounts are **separate files**. Secrets stay in `.env` only (env var name pointed from each account).

## Ownership (hard rule — never mix)

| Account | Owner | Use for | Never for |
|---------|-------|---------|-----------|
| `cdmon-1` (aliases: `luipy`, `1`) | **Luipy** | Luipy personal / Luipy-project DNS | AMVARA domains, AMVARA tickets, AMVARA hosts |
| `cdmon-2` (aliases: `amvara`, `2`) | **AMVARA** | AMVARA domains / AMVARA-project DNS | Luipy personal zones |
| `joker-1` | pending | stub | live ops |

**NEVER mix.** Do not list, create, or update a Luipy zone with `--account cdmon-2` / `amvara`, and do not touch AMVARA zones with `--account cdmon-1` / `luipy`. If unsure which account owns a domain: ask Luipy, or run `zones` on the **matching** account only (not both “just in case”).

Default account remains `cdmon-1` (Luipy). For AMVARA work, agents **must** pass `--account cdmon-2` or `-a amvara`.

## When to use

- Luipy asks about **cdmon**, **CDMON**, **joker**, **DNS** accounts/zones/records, apex/`@`, TXT verification, or changing an A/CNAME target.
- Need a **dry-run** of a DNS create/update before a live mutation.
- Need to know **which account** holds a domain (`accounts` then `zones` per account).

Do **not** invent endpoints. joker is a **stub** until Luipy supplies docs + credentials. If docs are incomplete, ask Luipy for the missing section (never for the API key in chat).

## Credentials (host only)

| Env var | Account id | Owner |
|---------|------------|-------|
| `CDMON_API_KEY` | `cdmon-1` (default) | Luipy |
| `CDMON_API_KEY_2` | `cdmon-2` | AMVARA |
| `JOKER_API_KEY` (+ optional `JOKER_USERNAME` / `JOKER_PASSWORD`) | `joker-1` | pending (stub) |

Load from process env or `/root/bots/maestro/.env`. **Never** print, log, commit, or post keys to Discord.

After a new key is placed: set the env var, set `"active": true` on that account in `accounts.json` if needed, re-run `accounts` to confirm `key_present`.

cdmon activation guide: https://helpdesk.cdmon.com/portal/en/kb/articles/domains-api-and-dns

## Verified API contract — cdmon only (do not guess)

| Item | Value |
|------|--------|
| Base URL | `https://api-domains.cdmon.services/api-domains/` |
| Auth | HTTP header `apikey: <key>` (not Bearer) |
| Style | **POST** only; body `{"data": {…}}`; JSON |
| Zone list | `POST domains/list` |
| Record list | `POST getDnsRecords` with `domain` |
| Create | `POST dnsrecords/create` — **A, CNAME, TXT** |
| Edit | `POST dnsrecords/edit` — `current` `{host,type}` + `new` fields |
| Delete | `POST dnsrecords/delete` — not wired in CLI by default |

Marketing pages mentioning `Authorization: Bearer` / `https://api.cdmon.com/v1/…` are **not** the Domains API used here.

**AAAA / MX / SRV / CAA:** listing may show various types; official create/edit/delete text only documents **A, CNAME, TXT**. Do not claim write support for other types unless Luipy supplies confirming docs.

**joker.com:** no live calls until adapter + docs land. CLI refuses with a clear stub message.

Details + examples: `reference.md` in this skill directory.

## CLI (preferred)

```bash
python3 /root/bots/maestro/scripts/cdmon_dns.py accounts
python3 /root/bots/maestro/scripts/cdmon_dns.py --account cdmon-1 status getdnsrecords
python3 /root/bots/maestro/scripts/cdmon_dns.py --account cdmon-1 zones
python3 /root/bots/maestro/scripts/cdmon_dns.py -a cdmon2 zones
python3 /root/bots/maestro/scripts/cdmon_dns.py list example.com
python3 /root/bots/maestro/scripts/cdmon_dns.py list example.com --host @ --type A
```

`--account` / `-a` accepts **id or alias** (`cdmon`, `cdmon1`, `1`, `cdmon2`, `2`, `joker`, …). Omit → `default_account` from `accounts.json` (`cdmon-1`).

### Create A (dry-run first)

```bash
python3 /root/bots/maestro/scripts/cdmon_dns.py --account cdmon-1 add example.com \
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

1. **Pick the account by owner first** (Luipy → `cdmon-1`, AMVARA → `cdmon-2`). Never fan-out across both accounts. Never mix owners.
2. **Read before write.** Always `list` (or dry-run, which lists first) before mutating.
3. **Dry-run by default** in agent proposals. Live create/update only on explicit operator request.
4. **No silent first-match.** If host+type is ambiguous, show candidates and stop.
5. **Preserve unrelated records.** Scope updates to one identified record.
6. **No blind mutation retries** on rate-limit / validation / auth errors.
7. **No secrets on Discord.** Never echo API keys or `.env` values.
8. **No live DNS mutations** during skill install / self-tests. Mock or read-only only.
9. **Do not spam the API.** Minimum calls. Stop when the answer is found. No polling loops. No retry storms.
10. **Do not call joker** until the stub is replaced with a verified adapter.

## Verification after a live change

1. API read-back: `list <domain> --host … --type …` (same `--account`)
2. Authoritative DNS (when useful):

```bash
dig +short A www.example.com @ns1.cdmon.net
dig +short TXT _acme-challenge.example.com @ns1.cdmon.net
```

Propagation can lag TTL; report both API and dig results.

## Troubleshooting

| Symptom | Likely cause | Action |
|---------|--------------|--------|
| Missing key exit | Env var for that account unset | Ask Luipy to place the key in host `.env`; never request it in Discord |
| Unknown account | Bad `--account` | `accounts` and use id/alias |
| Provider stub exit | joker (or other) not wired | Wait for docs + credentials; do not invent API |
| HTTP 403 / status ko auth | Bad/revoked key | Confirm key in registrar panel; regenerate only if Luipy asks |
| Validation / type rejected | Unsupported type or bad host/TTL | Stick to A/CNAME/TXT; check apex `@` |
| Ambiguous update exit 5 | Several same host+type | Pass `--match-destination` |
| Transport / timeout | Network or registrar outage | `status getdnsrecords`; do not retry mutations blindly |
| Docs incomplete | Apiary down / type unclear | Ask Luipy for sanitized examples — never invent endpoints |

## Missing documentation

If authentication, identifiers, pagination, rate limits, or type-specific fields are unclear:

- Ask Luipy for the **missing doc section** or a sanitized request/response example.
- Distinguish **confirmed** (cdmon Blueprint + this skill) from **unresolved** (joker).
- Never ask for the raw API key in Discord.

## Related

- Overview: https://www.cdmon.com/en/domains/api
- Technical docs (may 502): https://apidedominios.docs.apiary.io/
- Activation: https://helpdesk.cdmon.com/portal/en/kb/articles/domains-api-and-dns
- Redmine Maestro hub for product notes: `#8066`

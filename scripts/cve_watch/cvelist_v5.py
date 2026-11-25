"""CVE List V5 HTTP client (official JSON distribution)."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

DELTA_URL = (
    "https://raw.githubusercontent.com/CVEProject/cvelistV5/main/cves/delta.json"
)
DELTA_LOG_URL = (
    "https://raw.githubusercontent.com/CVEProject/cvelistV5/main/cves/deltaLog.json"
)

CVE_ID_RE = re.compile(r"^CVE-[0-9]{4}-[0-9]{4,}$")
SOURCE = "cvelistV5"


@dataclass
class DeltaItem:
    cve_id: str
    github_link: str
    cve_org_link: str | None
    date_updated: str | None
    bucket: str  # new | updated | error


@dataclass
class CveRecord:
    cve_id: str
    state: str
    date_published: str | None
    date_updated: str | None
    source_url: str
    payload: dict[str, Any]
    assigner: str | None = None


def normalize_cve_id(raw: str | None) -> str | None:
    if not raw:
        return None
    value = str(raw).strip().upper()
    if not CVE_ID_RE.fullmatch(value):
        return None
    return value


def http_get_json(
    url: str,
    *,
    etag: str | None = None,
    timeout_s: float = 60.0,
    max_retries: int = 4,
) -> tuple[Any | None, dict[str, str]]:
    """GET JSON. Returns (None, headers) on HTTP 304."""
    headers = {
        "User-Agent": "MaestroCveWatchPhaseA/0.1 (+lu-zero)",
        "Accept": "application/json",
    }
    if etag:
        headers["If-None-Match"] = etag

    last_err: Exception | None = None
    for attempt in range(max_retries):
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                raw = resp.read()
                out_headers = {
                    k.lower(): v for k, v in dict(resp.headers).items()
                }
                if resp.status == 304:
                    return None, out_headers
                return json.loads(raw.decode("utf-8")), out_headers
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return None, {k.lower(): v for k, v in dict(e.headers).items()}
            retry_after = e.headers.get("Retry-After") if e.headers else None
            if e.code in {429, 500, 502, 503, 504} and attempt + 1 < max_retries:
                delay = float(retry_after) if retry_after and str(retry_after).isdigit() else 2 ** attempt
                time.sleep(min(60.0, delay))
                last_err = e
                continue
            raise
        except (TimeoutError, urllib.error.URLError, OSError) as e:
            if attempt + 1 < max_retries:
                time.sleep(2 ** attempt)
                last_err = e
                continue
            raise
    if last_err:
        raise last_err
    raise RuntimeError(f"GET failed: {url}")


def parse_delta_items(delta: dict[str, Any]) -> list[DeltaItem]:
    items: list[DeltaItem] = []
    for bucket in ("new", "updated", "error"):
        for raw in delta.get(bucket) or []:
            if not isinstance(raw, dict):
                continue
            cve_id = normalize_cve_id(raw.get("cveId"))
            link = (raw.get("githubLink") or "").strip()
            if not cve_id or not link:
                continue
            items.append(
                DeltaItem(
                    cve_id=cve_id,
                    github_link=link,
                    cve_org_link=(raw.get("cveOrgLink") or None),
                    date_updated=(raw.get("dateUpdated") or None),
                    bucket=bucket,
                )
            )
    return items


def fetch_delta(
    *, etag: str | None = None
) -> tuple[dict[str, Any] | None, str | None]:
    data, headers = http_get_json(DELTA_URL, etag=etag)
    return data, headers.get("etag")


def fetch_delta_log() -> list[dict[str, Any]]:
    data, _ = http_get_json(DELTA_LOG_URL, timeout_s=120.0)
    if not isinstance(data, list):
        raise ValueError("deltaLog.json is not a list")
    return data


def fetch_cve_record(item: DeltaItem) -> CveRecord:
    payload, _ = http_get_json(item.github_link, timeout_s=30.0)
    if not isinstance(payload, dict):
        raise ValueError(f"CVE JSON not an object: {item.github_link}")
    meta = payload.get("cveMetadata")
    if not isinstance(meta, dict):
        raise ValueError(f"missing cveMetadata: {item.cve_id}")
    cve_id = normalize_cve_id(meta.get("cveId") or item.cve_id)
    if not cve_id:
        raise ValueError(f"invalid cveMetadata.cveId for {item.cve_id}")
    state = str(meta.get("state") or "").strip().upper() or "UNKNOWN"
    assigner = str(meta.get("assignerShortName") or "").strip() or None
    return CveRecord(
        cve_id=cve_id,
        state=state,
        date_published=(meta.get("datePublished") or None),
        date_updated=(meta.get("dateUpdated") or item.date_updated),
        source_url=item.github_link,
        payload=payload,
        assigner=assigner,
    )


def parse_iso(ts: str | None) -> float | None:
    if not ts:
        return None
    text = str(ts).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        from datetime import datetime

        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None

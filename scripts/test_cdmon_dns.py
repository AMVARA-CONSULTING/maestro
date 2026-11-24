#!/usr/bin/env python3
"""Offline unit checks for cdmon_dns helpers (no live API calls)."""

from __future__ import annotations

import json
import unittest
from unittest import mock

import cdmon_dns as m


SAMPLE_RECORDS = [
    {"type": "A", "host": "@", "ttl": 900, "destination": "203.0.113.1"},
    {"type": "A", "host": "www", "ttl": 900, "destination": "203.0.113.2"},
    {"type": "A", "host": "www", "ttl": 900, "destination": "203.0.113.3"},
    {"type": "TXT", "host": "_acme-challenge", "ttl": 300, "value": "old-token"},
]


class MatchTests(unittest.TestCase):
    def test_apex_normalize(self) -> None:
        self.assertEqual(m.normalize_host(""), "@")
        self.assertEqual(m.normalize_host("@"), "@")
        self.assertEqual(m.normalize_host("www."), "www")

    def test_match_requires_destination_when_dupes(self) -> None:
        both = m.match_records(SAMPLE_RECORDS, host="www", type_="A")
        self.assertEqual(len(both), 2)
        one = m.match_records(
            SAMPLE_RECORDS, host="www", type_="A", destination="203.0.113.3"
        )
        self.assertEqual(len(one), 1)
        self.assertEqual(m.record_value(one[0]), "203.0.113.3")

    def test_build_create_txt_uses_value(self) -> None:
        fields = m.build_create_fields(
            host="_acme-challenge",
            type_="TXT",
            destination="tok",
            ttl=300,
        )
        self.assertEqual(fields["type"], "TXT")
        self.assertEqual(fields["value"], "tok")
        self.assertNotIn("destination", fields)

    def test_reject_aaaa(self) -> None:
        with self.assertRaises(SystemExit):
            m.require_mutable_type("AAAA")


class AccountRegistryTests(unittest.TestCase):
    def test_resolve_default_and_alias(self) -> None:
        reg = {
            "default_account": "cdmon-1",
            "accounts": [
                {
                    "id": "cdmon-1",
                    "provider": "cdmon",
                    "env_api_key": "CDMON_API_KEY",
                    "aliases": ["cdmon", "1"],
                    "active": True,
                },
                {
                    "id": "cdmon-2",
                    "provider": "cdmon",
                    "env_api_key": "CDMON_API_KEY_2",
                    "aliases": ["cdmon2", "2"],
                    "active": False,
                },
            ],
        }
        self.assertEqual(m.resolve_account(None, registry=reg)["id"], "cdmon-1")
        self.assertEqual(m.resolve_account("2", registry=reg)["id"], "cdmon-2")
        self.assertEqual(m.resolve_account("cdmon2", registry=reg)["id"], "cdmon-2")

    def test_joker_stub_blocks_ops(self) -> None:
        account = {"id": "joker-1", "provider": "joker"}
        provider = {"id": "joker", "kind": "joker_dmapi", "status": "stub"}
        with self.assertRaises(SystemExit):
            m.ensure_provider_ready(account, provider)

    def test_soft_deleted_hidden(self) -> None:
        reg = {
            "default_account": "cdmon-1",
            "accounts": [
                {
                    "id": "cdmon-1",
                    "provider": "cdmon",
                    "env_api_key": "CDMON_API_KEY",
                    "aliases": ["1"],
                    "active": True,
                },
                {
                    "id": "joker-1",
                    "provider": "joker",
                    "env_api_key": "JOKER_API_KEY",
                    "aliases": [],
                    "active": False,
                    "soft_deleted": True,
                },
            ],
        }
        live = m.list_account_entries(reg, include_deleted=False)
        self.assertEqual([a["id"] for a in live], ["cdmon-1"])
        with self.assertRaises(SystemExit):
            m.resolve_account("joker-1", registry=reg)

    def test_owner_aliases(self) -> None:
        reg = {
            "default_account": "cdmon-1",
            "accounts": [
                {
                    "id": "cdmon-1",
                    "provider": "cdmon",
                    "owner": "luipy",
                    "scope": "luipy_only",
                    "env_api_key": "CDMON_API_KEY",
                    "aliases": ["luipy", "1"],
                    "active": True,
                },
                {
                    "id": "cdmon-2",
                    "provider": "cdmon",
                    "owner": "amvara",
                    "scope": "amvara_only",
                    "env_api_key": "CDMON_API_KEY_2",
                    "aliases": ["amvara", "2"],
                    "active": True,
                },
            ],
        }
        self.assertEqual(m.resolve_account("luipy", registry=reg)["owner"], "luipy")
        self.assertEqual(m.resolve_account("amvara", registry=reg)["owner"], "amvara")


class DryRunTests(unittest.TestCase):
    def test_update_dry_run_ambiguous(self) -> None:
        payload = {
            "status": "ok",
            "data": {"msg": "x", "result": SAMPLE_RECORDS},
        }

        def fake_post(endpoint, data, **kwargs):  # noqa: ANN001
            self.assertEqual(endpoint, "getDnsRecords")
            return payload

        ns = mock.Mock(
            domain="example.com",
            host="www",
            type="A",
            destination="203.0.113.9",
            ttl=None,
            match_destination=None,
            dry_run=True,
            base_url=m.DEFAULT_BASE_URL,
        )
        with mock.patch.object(m, "api_post", side_effect=fake_post):
            code = m.cmd_update(ns, api_key="test-key-not-real")
        self.assertEqual(code, 5)

    def test_update_dry_run_unique(self) -> None:
        payload = {
            "status": "ok",
            "data": {"msg": "x", "result": SAMPLE_RECORDS},
        }
        captured: list[tuple] = []

        def fake_post(endpoint, data, **kwargs):  # noqa: ANN001
            captured.append((endpoint, data))
            return payload

        ns = mock.Mock(
            domain="example.com",
            host="@",
            type="A",
            destination="203.0.113.50",
            ttl=600,
            match_destination=None,
            dry_run=True,
            base_url=m.DEFAULT_BASE_URL,
        )
        with mock.patch.object(m, "api_post", side_effect=fake_post):
            with mock.patch("builtins.print") as pr:
                code = m.cmd_update(ns, api_key="test-key-not-real")
                body = json.loads(pr.call_args[0][0])
        self.assertEqual(code, 0)
        self.assertEqual(captured, [("getDnsRecords", {"domain": "example.com"})])
        self.assertTrue(body.get("dry_run"))
        self.assertEqual(body["intended_request"]["new"]["destination"], "203.0.113.50")

    def test_add_dry_run_builds_request(self) -> None:
        payload = {
            "status": "ok",
            "data": {"msg": "x", "result": SAMPLE_RECORDS},
        }

        def fake_post(endpoint, data, **kwargs):  # noqa: ANN001
            self.assertEqual(endpoint, "getDnsRecords")
            return payload

        ns = mock.Mock(
            domain="example.com",
            host="api",
            type="A",
            destination="203.0.113.8",
            ttl=900,
            allow_duplicate=False,
            dry_run=True,
            base_url=m.DEFAULT_BASE_URL,
        )
        with mock.patch.object(m, "api_post", side_effect=fake_post):
            with mock.patch("builtins.print") as pr:
                code = m.cmd_add(ns, api_key="test-key-not-real")
                body = json.loads(pr.call_args[0][0])
        self.assertEqual(code, 0)
        self.assertTrue(body["dry_run"])
        self.assertEqual(body["action"], "dnsrecords/create")
        self.assertEqual(body["intended"]["host"], "api")
        self.assertEqual(body["intended"]["destination"], "203.0.113.8")


if __name__ == "__main__":
    unittest.main()

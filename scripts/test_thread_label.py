#!/usr/bin/env python3
"""Unit tests for persist thread labels (unbound / soft-maestro → msg slug)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maestro.bot import (  # noqa: E402
    _looks_like_maestro_product,
    _slug_from_request,
    _slug_looks_secret,
    _thread_label,
    _thread_name,
    _thread_scope_label,
)


def test_bound_project_keeps_id() -> None:
    assert _thread_label("opencloud", "fix something about DNS") == "opencloud"
    assert _thread_label("howtocmdip", "CMDIP audit") == "howtocmdip"


def test_none_uses_slug() -> None:
    label = _thread_label("none", "fix the cdmon A record for ldeluipy.es please")
    assert "cdmon" in label.casefold()
    assert label.casefold() != "maestro"


def test_soft_maestro_uses_slug() -> None:
    label = _thread_label(
        "maestro",
        "Can you check the OpenCloud quota on amvara10?",
    )
    assert "opencloud" in label.casefold() or "quota" in label.casefold()
    assert label.casefold() != "maestro"


def test_explicit_maestro_keeps_maestro() -> None:
    assert (
        _thread_label(
            "maestro",
            "Fix maestro.service idle TTL in /root/bots/maestro",
        )
        == "maestro"
    )
    assert _looks_like_maestro_product(
        "please /restart_maestro after the patch"
    )


def test_empty_or_secret_slug_falls_back_unbound() -> None:
    assert _thread_label("none", "") == "unbound"
    assert _thread_label("none", "sk-abcDEF1234567890xyzSECRETTOKENVALUE") == "unbound"
    assert _slug_looks_secret("sk-abcDEF1234567890xyzSECRETTOKENVALUE")


def test_thread_name_shape() -> None:
    name = _thread_name(
        "none",
        "lu-zero",
        cursor_chat_id="3e3b58ff-910f-4aae-8b10-3065a70a6a91",
        text="Inspect HAProxy on amvara2",
    )
    assert name.startswith("Inspect HAProxy")
    assert " · ????? · 3e3b58ff" in name
    assert len(name) <= 100


def test_thread_scope_overrides() -> None:
    assert _thread_scope_label("none", "lu-zero") == "?????"
    assert _thread_scope_label("howtohome", "lu-zero") == "lu-zero"
    assert _thread_scope_label(
        "howtohome", "lu-zero", thread_host_label="lu-zero"
    ) == "lu-zero"
    assert _thread_scope_label(
        "howtocmdip", "lu-zero", thread_host_label="AMVARA"
    ) == "AMVARA"
    assert _thread_scope_label(
        "archify", "lu-zero", thread_host_label="SKILLs"
    ) == "SKILLs"
    assert _thread_scope_label("maestro", "lu-zero") == "lu-zero"


def test_slug_strips_ca_persist_prefix() -> None:
    assert _slug_from_request("/ca_persist check serra logs").startswith("check serra")


def main() -> int:
    test_bound_project_keeps_id()
    test_none_uses_slug()
    test_soft_maestro_uses_slug()
    test_explicit_maestro_keeps_maestro()
    test_empty_or_secret_slug_falls_back_unbound()
    test_thread_name_shape()
    test_thread_scope_overrides()
    test_slug_strips_ca_persist_prefix()
    print("OK thread_label")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

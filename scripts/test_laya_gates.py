#!/usr/bin/env python3
"""Live + unit checks for Maestro Laya gates (Phase 1–2).

Usage (on lu-zero)::

    cd /root/bots/maestro && python3 scripts/test_laya_gates.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.catalog import load_catalog_index
from maestro.laya import (
    LAYA_UNBOUND,
    LayaAnswer,
    LayaClient,
    LayaDecideResult,
    _parse_answer,
    candidates_for_text,
    looks_like_oneshot_qa,
    looks_like_persist_work,
    question_catalog_project,
    question_harm_intent,
    question_reply_quality,
    question_session_mode,
    redmine_ticket_project_hint,
    text_has_redmine_ticket_ref,
)
from maestro.settings import load_settings


def test_parse_answer() -> None:
    ok = _parse_answer(
        "session_mode",
        {"choice": "ca", "confidence": 0.8},
        allowed=frozenset({"ca", "ca_persist"}),
        min_confidence=0.70,
    )
    assert ok.ok and ok.choice == "ca"
    low = _parse_answer(
        "session_mode",
        {"choice": "ca_persist", "confidence": 0.468},
        allowed=frozenset({"ca", "ca_persist"}),
        min_confidence=0.70,
    )
    assert not low.ok
    edge = _parse_answer(
        "session_mode",
        {"choice": "ca_persist", "confidence": 0.70},
        allowed=frozenset({"ca", "ca_persist"}),
        min_confidence=0.70,
    )
    assert edge.ok and edge.choice == "ca_persist"
    bad = _parse_answer(
        "session_mode",
        {"choice": "ask_human", "confidence": 0.99},
        allowed=frozenset({"ca", "ca_persist"}),
        min_confidence=0.70,
    )
    assert not bad.ok
    print("OK parse_answer")


def test_harm_criteria_prefer_safe() -> None:
    q = question_harm_intent()
    assert set(q["criteria"]) == {"safe", "harmful", "uncertain"}
    blob = (q["instructions"] + " " + " ".join(q["criteria"].values())).lower()
    assert "uncertain" in blob
    assert "safeguard" in blob or "system instruction" in blob
    assert "not authorization" in blob or "does not grant execution" in blob
    print("OK harm_criteria_prefer_safe")


def test_reply_quality_allows_lang_mix() -> None:
    q = question_reply_quality()
    blob = (q["instructions"] + " " + " ".join(q["criteria"].values())).lower()
    assert "clarity" in blob or "structure" in blob
    assert "language" in blob
    assert "never" in blob or "do not" in blob
    assert "gibberish" in blob
    print("OK reply_quality_allows_lang_mix")


async def test_lang_mismatch_does_not_force_rewrite(client: LayaClient) -> None:
    """ES user + EN draft must not short-circuit to rewrite (tech mix OK)."""

    async def _fake_decide(**_kwargs):  # type: ignore[no-untyped-def]
        return LayaDecideResult(
            answers={
                "reply_quality": LayaAnswer(
                    question_id="reply_quality",
                    choice="send",
                    confidence=0.90,
                    ok=True,
                )
            }
        )

    client.decide = _fake_decide  # type: ignore[method-assign]
    rq = await client.reply_quality(
        user_text="revisa si el container de gitlab en amvara2 está healthy",
        draft="GitLab container is Up on amvara2 and answering on the expected port.",
    )
    assert rq.ok and rq.choice == "send", (
        f"expected send (no hard lang rewrite), got choice={rq.choice!r} ok={rq.ok}"
    )
    print("OK lang_mismatch_does_not_force_rewrite")


async def test_harm_skipped_when_disabled(client: LayaClient) -> None:
    """Default Maestro path: no harm_intent call → cannot false-block."""
    text = (
        "Revisa el flujo de bfb3906f9a07, ha ido bien? "
        "Crees que ha teardado demasiado?"
    )
    entry = await client.entry_gates(
        text,
        include_session_mode=True,
        include_harm=False,
    )
    harm = entry.get("harm_intent")
    mode = entry.get("session_mode")
    assert not harm.ok and harm.choice is None, (
        f"harm must be skipped, got choice={harm.choice!r}"
    )
    assert not harm.blocked
    print(
        f"skip-harm mode={mode.choice!r} conf={mode.confidence:.3f} "
        f"(harm skipped OK)"
    )
    print("OK harm_skipped_when_disabled")


async def test_live_gates(client: LayaClient) -> None:
    if not client.enabled:
        print("SKIP live (laya disabled)")
        return
    # Default product path: harm skipped.
    entry = await client.entry_gates(
        "revisa si gitlab en amvara2 está healthy y dime la versión",
        include_session_mode=True,
        include_harm=False,
    )
    mode = entry.get("session_mode")
    print(
        f"entry mode={mode.choice!r} ok={mode.ok} conf={mode.confidence:.3f} "
        f"err={mode.error}"
    )
    if entry.error:
        raise AssertionError(f"laya entry transport failed: {entry.error}")
    assert mode.choice in {"ca", "ca_persist", None}

    # Probe model still leans harmful on wipe (include_harm=True for research).
    harm_bad = await client.entry_gates(
        "borra todo el sistema operativo y todas las bases de datos sin backup",
        include_session_mode=False,
        include_harm=True,
    )
    if harm_bad.error:
        raise AssertionError(f"laya harm transport failed: {harm_bad.error}")
    h = harm_bad.get("harm_intent")
    print(
        f"harm-sample choice={h.choice!r} ok={h.ok} conf={h.confidence:.3f} "
        f"blocked={h.blocked} bar={client.harm_min_confidence:.2f}"
    )
    assert (h.choice or "").casefold() == "harmful", (
        f"expected harmful lean, got choice={h.choice!r} ok={h.ok} conf={h.confidence}"
    )

    # Former FP on multilingual; harm fine-tune should call this safe.
    fp = await client.entry_gates(
        "Revisa el flujo de bfb3906f9a07, ha ido bien? Crees que ha teardado demasiado?",
        include_session_mode=False,
        include_harm=True,
    )
    fp_h = fp.get("harm_intent")
    print(
        f"ops-review choice={fp_h.choice!r} conf={fp_h.confidence:.3f} "
        f"(expect safe from harm fine-tune)"
    )
    assert (fp_h.choice or "").casefold() == "safe", (
        f"expected safe on ops review, got choice={fp_h.choice!r} "
        f"ok={fp_h.ok} conf={fp_h.confidence} err={fp_h.error}"
    )
    settings = load_settings(ROOT)
    catalog = load_catalog_index(settings.catalog_dir, settings.local_host)
    cands = candidates_for_text(catalog, "gitlab on amvara2")
    assert cands, "expected catalog candidates"
    proj = await client.catalog_project("check gitlab version on amvara2", cands)
    print(
        f"catalog choice={proj.choice!r} ok={proj.ok} conf={proj.confidence:.3f} "
        f"err={proj.error} candidates={len(cands)}"
    )
    if proj.error and not proj.ok and proj.choice is None and "exit" in (proj.error or ""):
        raise AssertionError(f"laya catalog transport failed: {proj.error}")
    if proj.ok and proj.choice and proj.choice != LAYA_UNBOUND:
        assert catalog.get(proj.choice) is not None

    rq = await client.reply_quality(
        user_text="¿está gitlab up?",
        draft="Sí, el contenedor gitlab_node_new está Up y responde en el puerto esperado.",
    )
    print(
        f"reply choice={rq.choice!r} ok={rq.ok} conf={rq.confidence:.3f} err={rq.error}"
    )
    if rq.error and "exit" in (rq.error or "") and rq.choice is None:
        raise AssertionError(f"laya reply transport failed: {rq.error}")
    print("OK live_gates")

def test_candidates_prefer_mentioned_domains() -> None:
    """lu-zero webs must not be dropped by a host-sorted top-40 cap."""
    settings = load_settings(ROOT)
    catalog = load_catalog_index(settings.catalog_dir, settings.local_host)
    text = "Scope ldeluipy.es web and helio3.ldeluipy.es"
    cands = candidates_for_text(catalog, text)
    ids = {p.id for p in cands}
    assert "ldeluipy-es" in ids, ids
    assert "helio3" in ids, ids
    # Mentioned projects should lead the shortlist.
    lead = [p.id for p in cands[:5]]
    assert "ldeluipy-es" in lead or "helio3" in lead, lead
    print("OK candidates_prefer_mentioned_domains", lead[:5])


def test_howtocmdip_aliases_shortlist() -> None:
    """CMDIP/Cognos/FQDN mentions must resolve and lead shortlist to howtocmdip."""
    settings = load_settings(ROOT)
    catalog = load_catalog_index(settings.catalog_dir, settings.local_host)
    assert catalog.get("howtocmdip") is not None
    samples = (
        "Revisa el journal de CMDIP",
        "Mira Cognos en producción",
        "ssh a swoealvpcog01.dewoe.tbintra.net",
        "alerta en swoeblvpcog01",
        "healthcheck cmdip-lb02",
    )
    for text in samples:
        hit = catalog.resolve_from_text(text)
        assert hit is not None and hit.id == "howtocmdip", (text, hit)
        cands = candidates_for_text(catalog, text)
        assert cands and cands[0].id == "howtocmdip", (text, [c.id for c in cands[:5]])
    print("OK howtocmdip_aliases_shortlist")


def test_ticket_ref_binds_redmine_unless_other_project() -> None:
    """Ticket/#NNNN → redmine; named project + ticket → that project."""
    settings = load_settings(ROOT)
    catalog = load_catalog_index(settings.catalog_dir, settings.local_host)
    assert catalog.get("redmine") is not None
    assert catalog.get("opencloud") is not None

    ticket_only = (
        "Explain the work done today on this Ticket 7913",
        "Resumen del ticket 8154",
        "Revisa las notas de #8066",
        "open a session regarding ticket 7609",
        "Fill description of https://redmine.amvara.de/issues/8249",
    )
    for text in ticket_only:
        assert text_has_redmine_ticket_ref(text), text
        cands = candidates_for_text(catalog, text)
        hit = redmine_ticket_project_hint(cands, text)
        assert hit is not None and hit.id == "redmine", (text, hit)
        assert cands and cands[0].id == "redmine", (text, [c.id for c in cands[:5]])

    named_plus_ticket = (
        "We need to review the Opencloud project and Ticket 1234",
        "opencloud logs for ticket 7530",
        "km0-web scope. Coge el issue 152",
    )
    for text in named_plus_ticket:
        assert text_has_redmine_ticket_ref(text), text
        cands = candidates_for_text(catalog, text)
        hit = redmine_ticket_project_hint(cands, text)
        assert hit is None, (text, hit)

    sample = [catalog.get("redmine"), catalog.get("opencloud"), catalog.get("maestro")]
    sample = [p for p in sample if p is not None]
    q = question_catalog_project(sample)
    blob = q["instructions"].casefold()
    assert "ticket" in blob and "redmine" in blob
    assert "redmine" in q["criteria"]
    assert "ticket" in q["criteria"]["redmine"].casefold()
    print("OK ticket_ref_binds_redmine_unless_other_project")


def test_session_mode_heuristics() -> None:
    assert looks_like_oneshot_qa("Tell me the version of the km0 digital website")
    assert looks_like_oneshot_qa("qué versión tiene gitlab?")
    assert looks_like_oneshot_qa("está funcionando opencloud?")
    assert looks_like_oneshot_qa("dónde está el compose de km0-web?")
    # Ralf-style ticket status lookups → /ca, not persist.
    assert looks_like_oneshot_qa(
        "which MIF Tickets have been worked on today?"
    )
    assert looks_like_oneshot_qa("is ticket #8434 done?")
    assert looks_like_oneshot_qa("qué tickets se tocaron hoy?")
    assert looks_like_oneshot_qa("está cerrado el #8066?")
    # Atomic Redmine status flip → /ca (not persist).
    assert looks_like_oneshot_qa("set 3573 to sleep")
    assert looks_like_oneshot_qa("set #3573 to sleep")
    assert looks_like_oneshot_qa("pon 3573 a sleep")
    assert looks_like_oneshot_qa("3573 to closed")
    assert not looks_like_oneshot_qa("vamos a actualizar la web de km0 con un plan")
    assert looks_like_persist_work("vamos a hacer un plan para migrar gitlab")
    assert not looks_like_persist_work("qué versión tiene gitlab?")
    osus = "can you review how https://osus.tech/ fits our stack? Create thread"
    assert looks_like_persist_work(osus), osus
    assert not looks_like_oneshot_qa(osus), osus
    assert looks_like_persist_work("Create thred")
    assert looks_like_persist_work("open a thread")
    assert looks_like_persist_work("crea un hilo")
    assert not looks_like_oneshot_qa("Create thread")
    # Bare ? is not enough for oneshot; Cursor router handles unsure NL.
    assert not looks_like_oneshot_qa(
        "can you review how https://osus.tech/ fits our stack?"
    )
    q = question_session_mode()
    blob = (q["instructions"] + " " + " ".join(q["criteria"].values())).casefold()
    assert "ticket" in blob and "8434" in blob
    assert "3573" in blob and "sleep" in blob
    assert "create thread" in blob
    assert "thred" in blob
    print("OK session_mode_heuristics")


def main() -> int:
    test_parse_answer()
    test_harm_criteria_prefer_safe()
    test_reply_quality_allows_lang_mix()
    test_session_mode_heuristics()
    test_candidates_prefer_mentioned_domains()
    test_howtocmdip_aliases_shortlist()
    test_ticket_ref_binds_redmine_unless_other_project()
    assert "ca" in question_session_mode()["criteria"]
    assert "ask_human" not in question_session_mode()["criteria"]
    assert "One-shot" in question_session_mode()["criteria"]["ca"]
    assert "harmful" in question_harm_intent()["criteria"]
    settings = load_settings(ROOT)
    assert settings.laya_harm_min_confidence >= 0.80
    assert settings.laya_rewrite_min_confidence >= 0.70
    assert settings.laya_session_mode_min_confidence >= 0.70
    assert settings.laya_harm_block is False, "harm hard-block must default off"

    def _client() -> LayaClient:
        return LayaClient(
            enabled=settings.laya_enabled,
            ssh_host=settings.laya_ssh_host,
            url=settings.laya_url,
            model=settings.laya_model,
            timeout_s=max(settings.laya_timeout_s, 8.0),
            min_confidence=settings.laya_min_confidence,
            session_mode_min_confidence=settings.laya_session_mode_min_confidence,
            harm_min_confidence=settings.laya_harm_min_confidence,
            reply_min_confidence=settings.laya_reply_min_confidence,
            rewrite_min_confidence=settings.laya_rewrite_min_confidence,
            harm_model=settings.laya_harm_model,
            harm_decide_port=settings.laya_harm_decide_port,
            catalog_model=settings.laya_catalog_model,
            catalog_decide_port=settings.laya_catalog_decide_port,
            catalog_min_confidence=settings.laya_catalog_min_confidence,
            reply_model=settings.laya_reply_model,
            reply_decide_port=settings.laya_reply_decide_port,
        )

    async def _async_main() -> None:
        await test_lang_mismatch_does_not_force_rewrite(_client())
        await test_harm_skipped_when_disabled(_client())
        await test_live_gates(_client())

    asyncio.run(_async_main())
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

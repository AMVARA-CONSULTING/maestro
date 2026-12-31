from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path

import discord
from discord import app_commands

from maestro import __version__
from maestro.attachments import (
    CLEANUP_INTERVAL_SECONDS,
    SavedAttachment,
    count_attached_files_in_prompt,
    format_attached_files_block,
    is_audio_attachment,
    is_image_attachment,
    list_allowed_attachments,
    merge_text_with_attachments,
    oneshot_attachments_dir,
    purge_expired_attachments,
    purge_thread_attachments,
    save_message_attachments,
    status_preview,
    thread_attachments_dir,
)
from maestro.catalog import (
    CatalogIndex,
    ProjectEntry,
    format_list_projects,
    load_catalog_index,
    read_context_markdown,
)
from maestro.skills_catalog import format_list_skills
from maestro.cursor_agent import (
    AgentCancelled,
    AgentProcSlot,
    CursorAgentResult,
    SoftWallTimeout,
    SOFT_WALL_CHECKPOINT_PROMPT,
    call_cursor_agent_session,
    next_persist_slice_timeout,
    create_cursor_chat,
    resolve_agent_local_bin,
    wants_ask_mode,
    write_rendered_prompt,
)
from maestro.debate import (
    SESSION_CONTEXT as DEBATE_SESSION_CONTEXT,
    USER_REQUEST as DEBATE_USER_REQUEST,
    build_debate_brief_prompt,
    cleanup_debate_workspace,
    debate_brief_is_actionable,
    encode_debate_job,
    extract_constraints_hint,
    extract_plan_from_brief,
    format_final_debate_reply,
    is_status_like_bot_message,
    parse_debate_job,
    parse_debate_verdict,
    build_debate_apply_prompt,
    prepare_debate_apply_workspace,
    prepare_debate_workspace,
    strip_maestro_header,
    write_debate_round_files,
)
from maestro.doc_thread_end import (
    build_doc_thread_end_prompt,
    encode_doc_thread_end_job,
    parse_doc_thread_end_job,
)
from maestro.schedules import (
    DONE_TOKEN,
    ScheduleRecord,
    ScheduleStore,
    build_thread_prompt,
    compute_next_run,
    create_schedule,
    encode_schedule_job,
    extract_signal_reason,
    parse_schedule_job,
    parse_schedule_signals,
    parse_utc,
    resolve_discord_post_guild_id,
    resolve_script_path,
    until_expired,
    utc_now,
    utc_now_iso,
)
from maestro.cursor_models import (
    CURSOR_MODEL_AUTO,
    CURSOR_MODEL_LABELS,
    ResolvedCursorModel,
    discord_cursor_model_choices,
    resolve_cursor_model,
)
from maestro.cursor_usage import (
    fetch_cursor_usage_snapshot,
    format_ca_usage_message,
)
from maestro.ollama_tunnel import ensure_ollama_reachable
from maestro.discord_delivery import deliver_text, send_text
from maestro.discord_interaction_errors import is_unknown_interaction_error
from maestro.laya import (
    LAYA_UNBOUND,
    looks_like_oneshot_qa,
    looks_like_persist_work,
    LayaClient,
    _project_text_match_score,
    candidates_for_text,
    host_hint_from_text,
    host_ops_project_hint,
    redmine_ticket_project_hint,
    strong_text_project_match,
)
from maestro.nl_router import (
    NLInvoke,
    NLParseError,
    fallback_ca,
    run_nl_router_cursor,
    starts_with_bot_mention,
    strip_bot_mention,
    try_fast_route,
)
from maestro.token_alert import (
    TokenAlertCooldown,
    classify_token_exhaustion,
    fetch_cursor_account,
    format_token_alert_message,
)
from maestro.outbound import (
    chunk_paths,
    collect_outbound_files,
    mark_outbound_sent,
    oneshot_outbound_dir,
    purge_thread_outbound,
    thread_outbound_dir,
)
from maestro.persist_views import QueuedJobView, ResumeFailView, StopCaView
from maestro.redmine_notes import (
    RedmineConfig,
    RedmineNotesClient,
    cursor_session_stamp,
    extract_issue_ids,
    post_session_close_notes,
    resolve_catalog_doc_issue_id,
    resolve_close_note_issue_id,
    split_close_summary,
    wrap_collapse,
)
from maestro.restart_guard import (
    is_restart_pending,
    operator_restart,
)
from maestro.sanitize import chunk_discord, sanitize_for_discord
from maestro.sessions import SessionRecord, SessionStore
from maestro.session_summary import (
    SUMMARY_SIDECAR_INSTRUCTIONS,
    extract_and_strip_session_summary,
)
from maestro.smart_session import (
    format_shadow_ack,
    annotate_external_route,
    decision_log_payload,
    resolve_pipeline,
    settings_from_bot,
)
from maestro.smart_session_pending import ClarifyPending, ClarifyPendingStore
from maestro.smart_session_views import SmartClarifyView, clarify_prompt_body
from maestro.settings import Settings
from maestro.status_heartbeat import StatusHeartbeat, status_looks_stuck
from maestro.thread_queue import ThreadQueueManager
from maestro.vema.auth import VemaAuth
from maestro.vema.events import EventLog
from maestro.vema.gateway import RequestGateway
from maestro.vema.http_server import VemaBindError, VemaHttpServer
from maestro.vema.ledger import RequestLedger
from maestro.vema.lifecycle import CallableLifecycle, LifecycleResult
from maestro.vema.session_query import opaque_session_ref

logger = logging.getLogger("maestro")
chat_log = logging.getLogger("maestro.chat")

_HELP = f"""**Maestro v{__version__}** — MVP · **allowlist** (restart: Luipy only)

**What** — Discord ultra-orchestrator. Runs **cursor-agent** / **agent-local** on lu-zero against a multi-host catalog (remote work via SSH). Ollama models via `/ca_model`. Persist threads keep one agent session.

**Quick start**
1. `/list_projects` — hosts & projects · `/list_skills` — tools & skills
2. `/ca_persist` `task` — open a work thread in **that guild's** Maestro home channel (or **@Maestro** from any listen guild channel)
3. In the thread, start each prompt with **@Maestro** (same session; queue if busy; **Stop** / **Run next** on busy; **Cancel** on each queued ack). Chat without the ping stays human-only.
4. `/thread_end` — summary → parent channel, then thread deleted (`clean` modes below)
5. `/doc_and_thread_end` — doc check resume, then `/thread_end` clean:Yes
6. Idle **≥7d** (daily sweep on persisted last activity) → auto `/doc_and_thread_end` (stops if Cursor out of quota)

**Commands**
• `/help` — This guide · `/ping` — latency
• `/list_projects` `[host]` — catalog (`all` or omit = every host)
• `/list_skills` `[group]` — Maestro skills/tools (`all` · `tools` · `hyperframes` · `docs` · `ops` · `policy`)
• `/ca` `text` — one-shot (no thread; **Stop** on busy status; always **Auto**)
• `/ca_persist` `text` `[model]` — thread + resume (`[Cursor]` / `[Ollama]` choices; default Auto)
• `/ca_model` `model` — **inside** cursor persist thread: set model (hot-swap Cursor↔Ollama OK)
• `/perpetual` — **inside** persist thread: toggle TTL exemption (`sessions.json` → `perpetual`)
• `/thread_info` — **inside** persist thread: dump session JSON fields (name/status/purpose/perpetual/…) **no LLM**
• `/ca_usage` — Cursor Ultra/Pro usage + logged-in email (**no LLM**)
• `/debate` `[focus]` — **inside** persist thread only (slash; no NL): Maestro drafts an English brief → ephemeral peer (`gpt-5.6-sol`) critiques it (queue if busy; TTL 3)
• `/schedule` — durable bot schedules (list/add/pause/resume/remove/run/next); UTC; restart-safe (#8524)
• `/stop_ca` — **inside** thread: abort that resume + clear **its** queue (busy status: **Stop** = clear queue · **Run next** = keep queue; queued ack: **Cancel** one item)
• Schedules: in-bot ticker (~60s) · `every`/`at`/`in`/`on` · actions `discord_post`/`redmine_note`/`script`/`thread_prompt` · dead thread deletes entry (no reopen)
• `/thread_end` `[clean]` — **inside** thread: close session · `clean`: **No** (full) · **Yes** (no Redmine) · **Super** (no Redmine, no LLM; reference only) · **Ultra** (silent; delete only)
• `/doc_and_thread_end` `[note]` — **inside** thread: Redmine doc/status check resume, then close like `/thread_end` clean:Yes (LLM summary, no Redmine close note)
• `/restart_maestro` `[force]` — restart bot (**Luipy only**; `force` kills busy `/ca`)
• `@Maestro` — NL → usually `ca_persist` (router always Auto unless you ask for a model). Reply alone / reply-author ping to Maestro does **not** wake; an explicit `@Maestro` in the text does (cited reply still injected when awake)

**Also**
• Smart Session Resolver: NL `ca_persist` via `smart_session.mode` (`off`/`shadow`/`active`; Gemma+Cursor fallback; active resume/clarify)
• Persist idle TTL: **7d** default · daily restart-safe sweep → `/doc_and_thread_end` (abort sweep on Cursor quota; override `MAESTRO_THREAD_IDLE_TTL_DAYS` / `discord.thread_idle_ttl_days`; `0` = off). Skip threads with `perpetual: true` (`/perpetual` toggle)
• Persist thread title: bound → `project · host · stamp`; unbound / soft-`maestro` → slug from first msg (new threads only)
• Attachments (images, PDF, ZIP, logs/text, .ogg/.wav) → cached for the agent; purge on `/thread_end` (TTL 72h)
• Outbound files: agent saves under `data/outbound/…` (images, JSON, HTML, PDF, logs, …); Maestro **attaches** them after the turn
• Redmine (MaestroBot): **one** close note — project hub → else one primary ticket → else #8077 (skip with `/thread_end clean:Yes|Super|Ultra`)
• **No secrets** on Discord · never wipe end-user data without scoped OK from Luipy
"""

_DENY = "Maestro only responds to **allowlisted** operators."
_DENY_RESTART = "`/restart_maestro` is **Luipy only**."
_CA_PROMPT = "ca-lu-zero.md"
_DISCORD_MSG_MAX = 2000

# `/thread_end clean` modes (Discord Choice values).
_THREAD_END_CLEAN_NO = "no"
_THREAD_END_CLEAN_YES = "yes"
_THREAD_END_CLEAN_SUPER = "super"
_THREAD_END_CLEAN_ULTRA = "ultra"


def normalize_thread_end_clean(value: object | None) -> str:
    """Map slash / legacy clean values to no|yes|super|ultra.

    Legacy bool ``True`` ≡ Yes (skip Redmine, keep LLM Discord summary).
    """
    if value is None or value is False:
        return _THREAD_END_CLEAN_NO
    if value is True:
        return _THREAD_END_CLEAN_YES
    if isinstance(value, app_commands.Choice):
        value = value.value
    raw = str(value).strip().casefold()
    if raw in {"", "no", "false", "0", "none", "off"}:
        return _THREAD_END_CLEAN_NO
    if raw in {"yes", "true", "1", "on"}:
        return _THREAD_END_CLEAN_YES
    if raw == _THREAD_END_CLEAN_SUPER:
        return _THREAD_END_CLEAN_SUPER
    if raw == _THREAD_END_CLEAN_ULTRA:
        return _THREAD_END_CLEAN_ULTRA
    return _THREAD_END_CLEAN_NO

_NL_STATUS_ROUTING = "Routing your message…"
_LAYA_STATUS_CONSULT = "Maestro consultando a Laya…"
_LAYA_HARM_BLOCK = (
    "Laya ha decidido que tu petición es dañina para el sistema. "
    "No arranco el agente."
)
# Shown only when MAESTRO_LAYA_HARM_BLOCK=1 (off by default).
_REPLY_REWRITE_PROMPT = (
    "Rewrite the previous Discord reply for the operator. "
    "Match the operator's language; Spanish with English tech terms is fine. "
    "Fix substance, clarity, and tone. "
    "Do not mention Laya or this rewrite instruction.\n\n"
    "Original user request:\n{user}\n\n"
    "Previous draft:\n{draft}\n"
)


def _laya_score(confidence: float) -> str:
    """Discord-facing confidence fragment (e.g. ``score 0.82``)."""
    return f"score {confidence:.2f}"
_HEARTBEAT_INTERVAL = 8.0
_CONTEXT_INJECT_MAX = 6000
_QUEUE_MAX = 5
_CLOSE_SUMMARY_TIMEOUT = 120.0
_CLOSE_SUMMARY_PROMPT = """Summarize this Maestro Discord persist session for the operator.

First line, exactly: Title: <two to five English words naming the problem or the fix>
Never use these titles: Session update, Note, Update, Summary, none, WIP.
Then a blank line.
Then 2-5 short bullets of concrete outcomes (what changed and the result). Prefer paths, hosts, #issue ids, and short log facts when useful. Skip filler, process chatter, and empty “discussed X” lines. If little happened, 1-2 bullets is enough. Use English only (ASD-STE100: short sentences). The same bullets are posted to Discord and embedded in the MaestroBot Redmine close note, which must never mix languages. No secrets, tokens, passwords, or credential-bearing paths. No screenshots or file-attachment talk unless the operator asked for them. Plain Discord markdown only. No other preamble."""


_REF_CONTENT_MAX = 4000
_REF_EMBEDS_MAX = 6000
_REF_EMBED_FIELD_VALUE_MAX = 500
_REF_BLOCK_MARKER = "### Replied Discord message"


_BOT_MENTION_RE = re.compile(r"<@!?(?P<id>\d+)>")


def _content_bot_mention_count(content: str, bot_user_id: int) -> int:
    return sum(
        1
        for m in _BOT_MENTION_RE.finditer(content or "")
        if m.group("id") == str(bot_user_id)
    )


def _strip_one_leading_bot_mention(content: str, bot_user_id: int) -> str:
    """Remove a single leading <@bot> / <@!bot> (Discord reply-author ping)."""
    return re.sub(
        rf"^\s*<@!?{bot_user_id}>\s*",
        "",
        content or "",
        count=1,
    )


def _message_reply_targets_bot(
    message: discord.Message, bot_user_id: int
) -> bool:
    """True when this message replies/forwards a message authored by the bot."""
    ref = message.reference
    if ref is None or ref.message_id is None:
        return False
    resolved = ref.resolved
    if resolved is None or isinstance(resolved, discord.DeletedReferencedMessage):
        return False
    author = getattr(resolved, "author", None)
    return getattr(author, "id", None) == bot_user_id


def _message_addresses_bot(
    client: discord.Client, message: discord.Message
) -> tuple[bool, str]:
    """NL wake gate: explicit @Maestro in content.

    Reply alone must not wake. A Discord reply-author ping to Maestro (leading
    ``<@bot>`` when replying to the bot) also must not wake — that is how
    clients tag the replied-to author even when the human only meant ``@Yoel``.
    Mentions metadata without a content token is ignored.
    """
    me = client.user
    if me is None:
        return False, ""
    content = message.content or ""
    if _message_reply_targets_bot(message, me.id):
        content = _strip_one_leading_bot_mention(content, me.id)
    if _content_bot_mention_count(content, me.id) > 0:
        return True, "mention"
    return False, ""


async def _resolve_referenced_message(
    message: discord.Message,
) -> discord.Message | None:
    """Return the Discord message this one replies to / forwards, if available."""
    ref = message.reference
    if ref is None or ref.message_id is None:
        return None
    resolved = ref.resolved
    if isinstance(resolved, discord.DeletedReferencedMessage):
        return None
    if isinstance(resolved, discord.Message):
        return resolved
    channel = message.channel
    if ref.channel_id and getattr(channel, "id", None) not in (None, ref.channel_id):
        # Cross-channel reference: only resolve when we can fetch that channel.
        guild = message.guild
        if guild is None:
            return None
        other = guild.get_channel(ref.channel_id)
        if other is None:
            try:
                other = await guild.fetch_channel(ref.channel_id)
            except (discord.NotFound, discord.HTTPException, discord.Forbidden):
                return None
        if not isinstance(other, (discord.TextChannel, discord.Thread)):
            return None
        channel = other
    try:
        fetched = await channel.fetch_message(ref.message_id)
    except (discord.NotFound, discord.HTTPException, discord.Forbidden):
        return None
    return fetched if isinstance(fetched, discord.Message) else None


# Discord URL unfurls / website cards (skip). Keep app/bot embeds with fields
# (e.g. CMDIP APP alerts). Never inject image/thumbnail/video URLs.
_LINK_PREVIEW_EMBED_TYPES = frozenset(
    {"link", "article", "image", "video", "gifv"}
)


def _embed_is_link_preview(embed: object) -> bool:
    """True for Discord website cards / URL unfurls (not useful app alerts)."""
    etype = (getattr(embed, "type", None) or "").strip().casefold()
    if etype in _LINK_PREVIEW_EMBED_TYPES:
        return True
    fields = getattr(embed, "fields", None) or ()
    if fields:
        # Structured bot/app embeds (CMDIP, monitors, …).
        return False
    # Classic URL unfurl: Discord sets .url and rarely adds fields.
    url = (getattr(embed, "url", None) or "").strip()
    if url:
        return True
    has_media = (
        getattr(embed, "image", None) is not None
        or getattr(embed, "thumbnail", None) is not None
        or getattr(embed, "video", None) is not None
    )
    if has_media:
        # Website OG cards: title/description + thumbnail, no fields.
        return True
    return False


def _format_embed_text(embed: object) -> list[str]:
    """Flatten one Discord embed into plain lines (title / description / fields).

    Does **not** include image, thumbnail, or video URLs.
    """
    lines: list[str] = []
    title = (getattr(embed, "title", None) or "").strip()
    if title:
        lines.append(f"title: {title}")
    description = (getattr(embed, "description", None) or "").strip()
    if description:
        lines.append("description:")
        lines.append(description)
    fields = getattr(embed, "fields", None) or ()
    for field in fields:
        name = (getattr(field, "name", None) or "").strip() or "(field)"
        value = (getattr(field, "value", None) or "").strip()
        if len(value) > _REF_EMBED_FIELD_VALUE_MAX:
            value = value[:_REF_EMBED_FIELD_VALUE_MAX].rstrip() + "…"
        if name or value:
            lines.append(f"field {name}: {value}")
    footer = getattr(embed, "footer", None)
    footer_text = (getattr(footer, "text", None) or "").strip() if footer else ""
    if footer_text:
        lines.append(f"footer: {footer_text}")
    return lines


def _format_message_embeds(ref_msg: discord.Message) -> str:
    """Plain-text dump of useful app embeds for agent inject (capped).

    Skips Discord URL/website preview cards. Never injects embed images.
    """
    embeds = getattr(ref_msg, "embeds", None) or ()
    if not embeds:
        return ""
    chunks: list[str] = []
    total = 0
    kept = 0
    for embed in embeds:
        if _embed_is_link_preview(embed):
            continue
        body_lines = _format_embed_text(embed)
        if not body_lines:
            continue
        kept += 1
        header = f"embed[{kept}]:"
        block = "\n".join([header, *body_lines])
        if total and total + len(block) + 2 > _REF_EMBEDS_MAX:
            chunks.append("…(embeds truncated)")
            break
        chunks.append(block)
        total += len(block) + 2
        if total >= _REF_EMBEDS_MAX:
            chunks.append("…(embeds truncated)")
            break
    return "\n\n".join(chunks)


def _format_referenced_message_block(
    ref_msg: discord.Message,
    *,
    saved: list[SavedAttachment] | None = None,
) -> str:
    author = getattr(ref_msg.author, "display_name", None) or str(ref_msg.author)
    author_id = getattr(ref_msg.author, "id", "?")
    content = (ref_msg.content or "").strip()
    if len(content) > _REF_CONTENT_MAX:
        content = content[:_REF_CONTENT_MAX].rstrip() + "\n…(truncated)"
    embeds_text = _format_message_embeds(ref_msg)
    ch = getattr(ref_msg, "channel", None)
    channel_id = getattr(ch, "id", None) or "?"
    lines = [
        _REF_BLOCK_MARKER,
        "",
        f"author: {author} (id={author_id})",
        f"message_id: {ref_msg.id}",
        f"channel_id: {channel_id}",
        "",
        "content:",
        content or ("(no text; see embeds below)" if embeds_text else "(no text)"),
    ]
    if embeds_text:
        lines.extend(["", "embeds:", embeds_text])
    if saved:
        attach_block = format_attached_files_block(saved)
        if attach_block:
            # Keep one coherent section; rename the stock attachments header.
            attach_block = attach_block.replace(
                "### Attached files",
                "### Replied message attachments",
                1,
            )
            lines.extend(["", attach_block])
    elif ref_msg.attachments:
        names = ", ".join(
            (a.filename or "file") for a in ref_msg.attachments[:20]
        )
        extra = len(ref_msg.attachments) - 20
        if extra > 0:
            names = f"{names}, …(+{extra})"
        lines.extend(["", f"attachments (names only; not downloaded): {names}"])
    return "\n".join(lines)


def _merge_operator_text_with_reply(operator_text: str, reply_block: str) -> str:
    op = (operator_text or "").strip()
    block = (reply_block or "").strip()
    if not block:
        return op
    if not op:
        return (
            f"{block}\n\n### Operator request\n\n"
            "(no additional text; see replied message above)"
        )
    if _REF_BLOCK_MARKER in op:
        return op
    return f"{block}\n\n### Operator request\n\n{op}"


async def _enrich_text_with_discord_reply(
    message: discord.Message,
    text: str,
    *,
    dest: Path | None = None,
) -> tuple[str, list[str]]:
    """Prepend cited Discord message into agent text. Never used as a wake signal."""
    ref_msg = await _resolve_referenced_message(message)
    if ref_msg is None:
        return (text or "").strip(), []
    errors: list[str] = []
    saved: list[SavedAttachment] = []
    if dest is not None and list_allowed_attachments(ref_msg):
        result = await save_message_attachments(ref_msg, dest)
        errors.extend(result.errors)
        saved = list(result.saved)
    block = _format_referenced_message_block(ref_msg, saved=saved or None)
    return _merge_operator_text_with_reply(text, block), errors


async def _nl_edit_or_reply(
    message: discord.Message,
    status_msg: discord.Message | None,
    content: str,
    *,
    view: discord.ui.View | None = None,
) -> discord.Message | None:
    text = content[:_DISCORD_MSG_MAX]
    if status_msg is not None:
        try:
            await status_msg.edit(content=text, view=view)
            return status_msg
        except discord.HTTPException:
            pass
    try:
        return await message.reply(text, mention_author=False, view=view)
    except discord.HTTPException:
        return None


async def _reply_chunked(
    message: discord.Message,
    text: str,
    *,
    edit_first: discord.Message | None = None,
) -> None:
    parts = chunk_discord(text)
    first, *rest = parts
    await _nl_edit_or_reply(message, edit_first, first)
    for part in rest:
        try:
            await message.channel.send(part[:_DISCORD_MSG_MAX])
        except discord.HTTPException as e:
            logger.warning("NL chunk send failed: %s", e)
            break


def _slug_from_request(text: str, *, max_words: int = 6, max_len: int = 48) -> str:
    """Short human label from the first persist turn when no catalog project is bound."""
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return ""
    for prefix in (
        "/ca_persist ",
        "/ca ",
        "ca_persist ",
        "ca persist ",
        "persist ",
    ):
        if cleaned.casefold().startswith(prefix):
            cleaned = cleaned[len(prefix) :].lstrip()
            break
    if not cleaned:
        return ""
    words = cleaned.split(" ")
    if len(words) > max_words:
        cleaned = " ".join(words[:max_words])
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[: max_len + 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    else:
        cut = cleaned[:max_len]
    return cut.rstrip(" ·.,;:!-") or cleaned[:max_len]


def _looks_like_maestro_product(text: str) -> bool:
    """True when the operator clearly means Maestro bot / this repo (not a soft default)."""
    t = " ".join((text or "").casefold().split())
    if not t:
        return False
    strong = (
        "/root/bots/maestro",
        "bots/maestro",
        "maestro.service",
        "/restart_maestro",
        "restart_maestro",
        "sessions.json",
        "idle ttl",
        "idle_ttl",
        "thread_idle",
        "/thread_end",
        "/ca_persist",
        "/ca_model",
        "/perpetual",
        "/thread_info",
        "/stop_ca",
        "/list_projects",
        "/list_skills",
        "cursor-agent",
        "ca_persist",
    )
    if any(s in t for s in strong):
        return True
    if "maestro" in t:
        ops = (
            " bot",
            "discord",
            "persist",
            "slash",
            "nl router",
            "laya",
            "runtime",
            "__version__",
            "watching",
            "self",
            "orchestrat",
        )
        # Leading "maestro" / "maestro," also counts with ops tokens.
        padded = f" {t} "
        if any(o in padded for o in ops):
            return True
    return False


def _slug_looks_secret(slug: str) -> bool:
    """Heuristic: do not put token-like blobs in Discord thread titles."""
    s = (slug or "").strip()
    if not s:
        return False
    low = s.casefold()
    if any(x in low for x in ("sk-", "ghp_", "gho_", "xox", "api_key", "token=", "bearer ")):
        return True
    compact = "".join(ch for ch in s if ch.isalnum() or ch in "-_")
    if len(compact) >= 32 and all(
        ch in "0123456789abcdefABCDEF-_" for ch in compact
    ):
        return True
    return False


def _sanitize_thread_label(label: str) -> str:
    """Discord-safe short label (no controls / everyone pings)."""
    text = (label or "").replace("\n", " ").replace("\r", " ")
    text = "".join(ch for ch in text if ch.isprintable())
    text = " ".join(text.split())
    for bad in ("@everyone", "@here"):
        text = text.replace(bad, "").replace(bad.casefold(), "")
    text = text.strip(" ·.,;:!-")
    return text[:48]


def _thread_label(project_id: str, text: str = "") -> str:
    """Persist thread left label: catalog id, or msg slug when unbound/soft-maestro."""
    pid = (project_id or "none").strip()
    pid_cf = pid.casefold()
    use_slug = pid_cf in {"", "none", "unbound"}
    if pid_cf == "maestro" and not _looks_like_maestro_product(text):
        use_slug = True
    if not use_slug and pid:
        return pid
    slug = _sanitize_thread_label(_slug_from_request(text))
    if len(slug) < 2 or _slug_looks_secret(slug):
        return "unbound"
    return slug


_UNBOUND_THREAD_SCOPE = "?????"

# Built-in display scopes when catalog omits thread_host_label (hosts JSON is
# gitignored on this fleet). Catalog field always wins when set.
_DEFAULT_THREAD_HOST_LABELS: dict[str, str] = {
    "howtohome": "lu-zero",
    "howtocmdip": "AMVARA",
    "fleet-cve": "AMVARA",
    "archify": "SKILLs",
    "impeccable": "SKILLs",
    "ui-ux-pro-max": "SKILLs",
}


def _thread_scope_label(
    project_id: str,
    host: str,
    *,
    thread_host_label: str | None = None,
) -> str:
    """Middle Discord title segment (display only; not SSH host).

    Unbound / ``none`` → literal ``?????``. Catalog ``thread_host_label``
    overrides built-in defaults (AMVARA / SKILLs for selected projects).
    """
    override = (thread_host_label or "").strip()
    if override:
        return override
    pid = (project_id or "").strip().casefold()
    if pid in {"", "none", "unbound"}:
        return _UNBOUND_THREAD_SCOPE
    built_in = _DEFAULT_THREAD_HOST_LABELS.get(pid)
    if built_in:
        return built_in
    return (host or "").strip() or "unknown"


def _thread_name(
    project_id: str,
    host: str,
    *,
    cursor_chat_id: str,
    text: str = "",
    label: str | None = None,
    thread_host_label: str | None = None,
) -> str:
    """Discord thread title: ``label · scope · <cursor-stamp>``.

    Middle field is a display scope (catalog ``thread_host_label``, else host,
    else ``?????`` when unbound). Third field matches Redmine collapse stamps:
    first 8 hex chars of the Cursor chat UUID (not Discord HHMM). New unbound /
    soft-``maestro`` binds use a slug from the first operator message
    (create-time only).
    """
    stamp = cursor_session_stamp(cursor_chat_id)
    lab = (label or "").strip() or _thread_label(project_id, text)
    mid = _thread_scope_label(
        project_id, host, thread_host_label=thread_host_label
    )
    return f"{lab} · {mid} · {stamp}"[:100]


class MaestroBot(discord.Client):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True
        intents.dm_messages = True
        if settings.message_content_intent:
            intents.message_content = True
        super().__init__(intents=intents)
        self.settings = settings
        self.catalog: CatalogIndex = load_catalog_index(
            settings.catalog_dir, settings.local_host
        )
        self.sessions = SessionStore(settings.state_dir / "sessions.json")
        self.thread_queues = ThreadQueueManager(max_queue=_QUEUE_MAX)
        self.thread_queues.set_handler(self._handle_queued_thread_turn)
        self.thread_queues.set_on_idle(self._on_thread_queue_idle)
        clarify_ttl = float(settings.smart_session_clarify_timeout_s) + 30.0
        self.smart_clarify = ClarifyPendingStore(ttl_s=clarify_ttl)
        # Hard refs so clarify Views are not GC'd before timeout / Cancel.
        self._smart_clarify_views: dict[str, SmartClarifyView] = {}
        self._last_thread_text: dict[int, str] = {}
        self._thread_slots: dict[int, AgentProcSlot] = {}
        self._oneshot_slots: dict[int, AgentProcSlot] = {}
        self._idle_sweep_task: asyncio.Task[None] | None = None
        self._attachment_cleanup_task: asyncio.Task[None] | None = None
        self._schedule_task: asyncio.Task[None] | None = None
        self._schedule_lock = asyncio.Lock()
        self.schedules = ScheduleStore(settings.state_dir / "schedules" / "registry.json")
        self._token_alert_cooldown = TokenAlertCooldown(settings.state_dir)
        self._vema_http: VemaHttpServer | None = None
        self.vema_gateway: RequestGateway | None = None
        if settings.vema_http_enabled and settings.vema_http_token:
            vema_dir = settings.state_dir / "vema"
            ledger = RequestLedger(vema_dir / "ledger.json")
            events = EventLog(vema_dir / "events.json")
            lifecycle = CallableLifecycle(
                resume_fn=self._vema_resume_or_queue,
                create_fn=self._vema_create_persist,
                oneshot_fn=self._vema_run_oneshot,
            )
            self.vema_gateway = RequestGateway(
                store=self.sessions,
                catalog=self.catalog,
                queues=self.thread_queues,
                ledger=ledger,
                events=events,
                lifecycle=lifecycle,
                version=__version__,
                smart_settings=settings_from_bot(settings),
                ollama_base_url=settings.ollama_base_url,
                ollama_api_key=settings.ollama_api_key,
                cursor_caller=self._smart_cursor_fallback_caller,
                ensure_ollama=self._ensure_ollama_for_ca,
            )
            self._vema_http = VemaHttpServer(
                gateway=self.vema_gateway,
                auth=VemaAuth(
                    token=settings.vema_http_token,
                    owner_id=settings.vema_http_owner_id,
                    label="vema-operator",
                ),
                host=settings.vema_http_host,
                port=settings.vema_http_port,
            )
        self.laya = LayaClient(
            enabled=settings.laya_enabled,
            ssh_host=settings.laya_ssh_host,
            url=settings.laya_url,
            model=settings.laya_model,
            timeout_s=settings.laya_timeout_s,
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
        self.tree = app_commands.CommandTree(self)
        self._register_commands()

    # Daily idle sweep (cron-like). Restart-safe: uses sessions.last_activity_at.
    _IDLE_SWEEP_INTERVAL_SECONDS = 24 * 3600
    _IDLE_SWEEP_BOOT_DELAY_SECONDS = 60

    def _touch_thread_activity(self, thread_id: int) -> None:
        """Persist last activity for the daily idle sweep."""
        self.sessions.touch_activity(thread_id)

    def _on_thread_queue_idle(self, thread_id: int) -> None:
        self._touch_thread_activity(thread_id)

    async def _close_idle_thread(self, thread_id: int, *, days: int) -> str:
        """Close one idle persist thread via ``/doc_and_thread_end``.

        Returns: ``closed`` | ``skipped`` | ``failed`` | ``quota``.
        On Cursor quota exhaustion during the doc resume, returns ``quota``
        and does **not** force-close the thread.
        """
        rec = self.sessions.get_active(thread_id)
        if rec is None:
            return "skipped"
        if rec.perpetual:
            logger.info(
                "idle sweep skip perpetual thread=%s days=%s", thread_id, days
            )
            return "skipped"
        if self.thread_queues.is_busy(thread_id):
            logger.info(
                "idle sweep skip busy thread=%s days=%s", thread_id, days
            )
            return "skipped"
        logger.info(
            "idle sweep close thread=%s days=%s → auto /doc_and_thread_end",
            thread_id,
            days,
        )
        channel = self.get_channel(thread_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(thread_id)
            except (discord.HTTPException, OSError):
                channel = None
        if isinstance(channel, discord.Thread):
            try:
                await channel.send(
                    f"**Idle TTL** · {days}d with no activity · "
                    "auto `/doc_and_thread_end`…"
                )
            except discord.HTTPException as e:
                logger.warning(
                    "idle sweep notice failed thread=%s: %s", thread_id, e
                )
        if not hasattr(self, "_doc_end_outcomes"):
            self._doc_end_outcomes: dict[int, str] = {}
        if not hasattr(self, "_doc_end_close_labels"):
            self._doc_end_close_labels: dict[int, str] = {}
        self._doc_end_outcomes.pop(thread_id, None)
        # Home-channel header after delete; thread-local Idle TTL notice is lost.
        self._doc_end_close_labels[thread_id] = (
            f"Session closed (idle TTL · {days}d)"
        )
        note = (
            f"Idle TTL auto-close after {days}d with no activity. "
            "Finish Redmine documentation / Solved status if needed, "
            "then this thread will close."
        )
        job = encode_doc_thread_end_job(note)
        status, _pos, _job_id = await self.thread_queues.enqueue(thread_id, job)
        if status == "full":
            self._doc_end_close_labels.pop(thread_id, None)
            logger.warning(
                "idle sweep queue full thread=%s — skip", thread_id
            )
            return "skipped"
        # Wait for the doc resume (+ optional close) to finish.
        while self.thread_queues.is_busy(thread_id):
            await asyncio.sleep(1.0)
        outcome = self._doc_end_outcomes.pop(thread_id, None)
        if outcome == "quota":
            # Thread stays open; drop pending TTL home label.
            if hasattr(self, "_doc_end_close_labels"):
                self._doc_end_close_labels.pop(thread_id, None)
            return "quota"
        if self.sessions.get_active(thread_id) is None:
            return "closed"
        if hasattr(self, "_doc_end_close_labels"):
            self._doc_end_close_labels.pop(thread_id, None)
        logger.warning(
            "idle sweep doc_and_thread_end did not close thread=%s "
            "outcome=%s",
            thread_id,
            outcome or "unknown",
        )
        return "failed"

    async def _run_idle_sweep(self) -> int:
        """Close idle sessions via ``/doc_and_thread_end``. Returns closed count.

        Stops the whole sweep immediately if Cursor is out of quota (remaining
        idle threads stay open).
        """
        days = int(self.settings.thread_idle_ttl_days or 0)
        if days <= 0:
            return 0
        idle = self.sessions.list_idle_active(idle_days=days)
        closed = 0
        aborted_quota = False
        for rec in idle:
            before = self.sessions.get_active(rec.thread_id)
            if before is None:
                continue
            try:
                outcome = await self._close_idle_thread(
                    rec.thread_id, days=days
                )
            except Exception:
                logger.exception(
                    "idle sweep doc_and_thread_end failed thread=%s",
                    rec.thread_id,
                )
                outcome = "failed"
            if outcome == "quota":
                aborted_quota = True
                logger.error(
                    "idle sweep aborted: Cursor quota exhausted at "
                    "thread=%s (remaining idle threads left open)",
                    rec.thread_id,
                )
                break
            if outcome == "closed":
                closed += 1
        if idle:
            logger.info(
                "idle sweep done candidates=%s closed=%s days=%s "
                "aborted_quota=%s",
                len(idle),
                closed,
                days,
                aborted_quota,
            )
        return closed

    async def _idle_sweep_loop(self) -> None:
        """Cron-like daily review of persist-thread idle age."""
        try:
            await asyncio.sleep(self._IDLE_SWEEP_BOOT_DELAY_SECONDS)
        except asyncio.CancelledError:
            return
        while True:
            try:
                await self._run_idle_sweep()
            except Exception:
                logger.exception("idle sweep failed")
            try:
                await asyncio.sleep(self._IDLE_SWEEP_INTERVAL_SECONDS)
            except asyncio.CancelledError:
                return

    async def _schedule_loop(self) -> None:
        """In-process ticker for durable schedules (#8524)."""
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            return
        try:
            n = self.schedules.recover_stale_running(
                max_age_seconds=self.settings.schedules_stale_running_seconds
            )
            if n:
                logger.info("schedules recovered stale running=%s", n)
        except Exception:
            logger.exception("schedules stale recover failed")
        while True:
            try:
                if self.settings.schedules_enabled:
                    await self._run_due_schedules(trigger="tick")
            except Exception:
                logger.exception("schedule tick failed")
            try:
                await asyncio.sleep(float(self.settings.schedules_tick_seconds))
            except asyncio.CancelledError:
                return

    async def _run_due_schedules(self, *, trigger: str = "tick") -> int:
        """Fire due schedules serially. Returns fired count."""
        async with self._schedule_lock:
            # CLI / other processes write registry.json; reload so ticks see them.
            self.schedules.load()
            due = self.schedules.due()
            fired = 0
            for rec in due:
                try:
                    await self._fire_schedule(rec, trigger=trigger)
                    fired += 1
                except Exception:
                    logger.exception("schedule fire failed id=%s", rec.id)
                    fresh = self.schedules.get(rec.id)
                    if fresh is not None:
                        fresh.status = "error"
                        fresh.running_since = None
                        fresh.last_error = "fire exception"
                        self.schedules.upsert(fresh)
                        self.schedules.append_run(
                            schedule_id=rec.id,
                            trigger=trigger,
                            outcome="error",
                            detail="fire exception",
                        )
            return fired

    async def _fire_schedule(
        self, rec: ScheduleRecord, *, trigger: str = "tick"
    ) -> None:
        reason = until_expired(rec)
        if reason:
            self.schedules.remove(rec.id)
            self.schedules.append_run(
                schedule_id=rec.id,
                trigger=trigger,
                outcome="deleted",
                detail=f"until: {reason}",
            )
            await self._schedule_notify_home(
                f"**Schedule ended** · `{rec.id}` · {rec.name} · {reason}"
            )
            return

        action = rec.action or {}
        kind = str(action.get("kind") or "").casefold()

        if kind == "thread_prompt":
            tid_raw = str(action.get("thread_id") or "").strip()
            try:
                tid = int(tid_raw)
            except (TypeError, ValueError):
                tid = 0
            sess = self.sessions.get_active(tid) if tid else None
            if sess is None:
                self.schedules.remove(rec.id)
                self.schedules.append_run(
                    schedule_id=rec.id,
                    trigger=trigger,
                    outcome="deleted",
                    detail="thread missing; no cursor; no reopen",
                )
                await self._schedule_notify_home(
                    f"**Schedule deleted** · `{rec.id}` · thread missing "
                    f"(`{tid_raw}`) · no reopen"
                )
                return

            rec.status = "running"
            rec.running_since = utc_now_iso()
            self.schedules.upsert(rec)
            prompt = build_thread_prompt(rec)
            job = encode_schedule_job(rec.id, prompt)
            status, pos, _job_id = await self.thread_queues.enqueue(tid, job)
            if status == "full":
                rec.status = "active"
                rec.running_since = None
                rec.last_error = "thread queue full"
                self.schedules.upsert(rec)
                self.schedules.append_run(
                    schedule_id=rec.id,
                    trigger=trigger,
                    outcome="skip",
                    detail="queue full",
                )
                return
            self.schedules.append_run(
                schedule_id=rec.id,
                trigger=trigger,
                outcome="ok",
                detail=f"enqueued thread_prompt ({status}#{pos})",
            )
            return

        # Non-cursor actions run inline.
        rec.status = "running"
        rec.running_since = utc_now_iso()
        self.schedules.upsert(rec)
        try:
            if kind == "discord_post":
                text = sanitize_for_discord(
                    str(action.get("text") or ""), rewrite_tables=True
                )
                await self._schedule_notify_home(
                    text or f"(empty schedule `{rec.id}`)",
                    guild_id=self._schedule_action_guild_id(action),
                )
            elif kind == "redmine_note":
                await self._schedule_redmine_note(rec)
            elif kind == "script":
                await self._schedule_run_script(rec)
            else:
                raise ValueError(f"unknown action kind: {kind!r}")
        except Exception as e:
            rec.status = "error"
            rec.running_since = None
            rec.last_error = f"{type(e).__name__}: {e}"[:300]
            self.schedules.upsert(rec)
            self.schedules.append_run(
                schedule_id=rec.id,
                trigger=trigger,
                outcome="error",
                detail=rec.last_error or "",
            )
            raise

        await self._schedule_after_success(rec, trigger=trigger, signal=None)

    async def _schedule_after_success(
        self,
        rec: ScheduleRecord,
        *,
        trigger: str,
        signal: str | None,
        reason: str = "",
    ) -> None:
        """Advance or delete after a successful action / agent signal."""
        kind = str(rec.when.get("kind") or "").casefold()
        rec.run_count = int(rec.run_count or 0) + 1
        rec.last_run_at = utc_now_iso()
        rec.running_since = None
        rec.last_error = None

        if signal in {"done", "stop"}:
            self.schedules.remove(rec.id)
            self.schedules.append_run(
                schedule_id=rec.id,
                trigger=trigger,
                outcome="completed" if signal == "done" else "stopped",
                detail=reason or signal,
            )
            await self._schedule_notify_home(
                f"**Schedule {'completed' if signal == 'done' else 'stopped'}** · "
                f"`{rec.id}` · {rec.name}"
                + (f" · {reason}" if reason else ""),
                guild_id=self._schedule_action_guild_id(rec.action),
            )
            return

        if kind in {"in", "on"}:
            self.schedules.remove(rec.id)
            self.schedules.append_run(
                schedule_id=rec.id,
                trigger=trigger,
                outcome="completed",
                detail="one-shot fired",
            )
            return

        ceiling = until_expired(rec)
        if ceiling:
            self.schedules.remove(rec.id)
            self.schedules.append_run(
                schedule_id=rec.id,
                trigger=trigger,
                outcome="deleted",
                detail=f"until after fire: {ceiling}",
            )
            await self._schedule_notify_home(
                f"**Schedule ended** · `{rec.id}` · {rec.name} · {ceiling}"
            )
            return

        try:
            nxt = compute_next_run(
                rec.when,
                now=utc_now(),
                from_last=parse_utc(rec.last_run_at),
            )
            rec.next_run_at = nxt.isoformat()
        except Exception as e:
            rec.status = "error"
            rec.last_error = f"next_run: {e}"[:300]
            self.schedules.upsert(rec)
            self.schedules.append_run(
                schedule_id=rec.id,
                trigger=trigger,
                outcome="error",
                detail=rec.last_error or "",
            )
            return

        rec.status = "active"
        self.schedules.upsert(rec)
        self.schedules.append_run(
            schedule_id=rec.id,
            trigger=trigger,
            outcome="ok",
            detail=f"next={rec.next_run_at}",
        )

    def _schedule_action_guild_id(self, action: dict | None) -> int | None:
        """Optional discord_post guild_id; must be a configured home."""
        if not action:
            return None
        raw = action.get("guild_id")
        if raw is None or raw == "":
            return None
        try:
            gid = int(raw)
        except (TypeError, ValueError):
            return None
        if gid <= 0:
            return None
        if self.settings.home_for_guild(gid) is None:
            logger.warning("schedule guild_id %s not in homes; using primary", gid)
            return None
        return gid

    async def _schedule_notify_home(
        self, text: str, *, guild_id: int | None = None
    ) -> None:
        body = sanitize_for_discord((text or "").strip(), rewrite_tables=True)
        if not body:
            return
        dest = None
        homes = self.settings.homes
        target_gid = int(guild_id) if guild_id else 0
        if target_gid > 0:
            try:
                dest = await self._get_thread_home_channel(target_gid)
            except RuntimeError:
                dest = None
        if dest is None and homes:
            try:
                dest = await self._get_thread_home_channel(homes[0].guild_id)
            except RuntimeError:
                dest = None
        if dest is None:
            logger.warning("schedule notify: no home channel")
            return
        try:
            await dest.send(body[:1900])
        except discord.HTTPException as e:
            logger.warning("schedule notify failed: %s", e)

    async def _schedule_redmine_note(self, rec: ScheduleRecord) -> None:
        action = rec.action or {}
        try:
            issue_id = int(action.get("issue_id") or 8066)
        except (TypeError, ValueError):
            issue_id = 8066
        text = str(action.get("text") or "").strip() or f"Schedule `{rec.id}` fired."
        stamp = "schedules"
        notes = wrap_collapse(
            title=f"Schedule fire · maestro · {stamp}",
            body=(
                f"h3. What\n\n* Schedule `@{rec.id}@` ({rec.name}) fired.\n\n"
                f"h3. Result\n\n* {text}\n"
            ),
        )
        cfg = self._redmine_config()
        client = RedmineNotesClient(cfg)
        await client.add_note(issue_id, notes)

    async def _schedule_run_script(self, rec: ScheduleRecord) -> None:
        action = rec.action or {}
        path = resolve_script_path(
            self.settings.repo_root, str(action.get("script") or "")
        )
        if path.suffix == ".py":
            cmd = ["python3", str(path)]
        else:
            cmd = ["bash", str(path)]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(self.settings.repo_root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=300)
        except asyncio.TimeoutError:
            proc.kill()
            raise TimeoutError(f"schedule script timed out: {path.name}")
        if proc.returncode != 0:
            err = (stderr_b or b"").decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"script exit {proc.returncode}: {err}")

    async def _finish_schedule_thread_turn(
        self,
        schedule_id: str,
        *,
        ca_result: CursorAgentResult | None,
        cancelled: bool,
        timed_out: bool,
        guild_id: int | None,
    ) -> None:
        """Parse DONE/STOP / advance after a thread_prompt inject."""
        rec = self.schedules.get(schedule_id)
        if rec is None:
            return
        if cancelled or timed_out:
            rec.status = "active"
            rec.running_since = None
            rec.last_error = "cancelled" if cancelled else "timeout"
            self.schedules.upsert(rec)
            self.schedules.append_run(
                schedule_id=schedule_id,
                trigger="tick",
                outcome="skip",
                detail=rec.last_error or "",
            )
            return

        if ca_result is not None:
            decision = classify_token_exhaustion(ca_result)
            if decision.exhausted:
                await self._maybe_alert_token_exhausted(
                    ca_result, guild_id=guild_id
                )
                rec.status = "active"
                rec.running_since = None
                rec.last_error = f"quota:{decision.reason}"
                # Keep next_run_at so it retries on a later tick (re-due soon).
                rec.next_run_at = utc_now_iso()
                self.schedules.upsert(rec)
                self.schedules.append_run(
                    schedule_id=schedule_id,
                    trigger="tick",
                    outcome="quota",
                    detail=decision.reason or "quota",
                )
                return

        stdout = (ca_result.stdout if ca_result else "") or ""
        signal = parse_schedule_signals(stdout)
        if signal:
            reason = extract_signal_reason(stdout, signal)
            await self._schedule_after_success(
                rec, trigger="tick", signal=signal, reason=reason
            )
            return
        await self._schedule_after_success(rec, trigger="tick", signal=None)

    def _format_schedule_line(self, rec: ScheduleRecord) -> str:
        return (
            f"{rec.id}  {rec.status:7}  {rec.how:22}  "
            f"{str(rec.action.get('kind') or '?'):14}  "
            f"next={rec.next_run_at or '-'}  {rec.name}"
        )

    async def _schedule_cmd_list(self, interaction: discord.Interaction) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        rows = self.schedules.list()
        if not rows:
            await interaction.response.send_message(
                "No schedules in `data/schedules/registry.json`.", ephemeral=True
            )
            return
        lines = [self._format_schedule_line(r) for r in rows]
        body = "```\n" + "\n".join(lines[:40]) + "\n```"
        await interaction.response.send_message(body[:1900], ephemeral=True)

    async def _schedule_cmd_next(self, interaction: discord.Interaction) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        rows = sorted(
            [r for r in self.schedules.list() if r.enabled and r.status != "paused"],
            key=lambda r: parse_utc(r.next_run_at)
            or datetime.max.replace(tzinfo=timezone.utc),
        )[:10]
        if not rows:
            await interaction.response.send_message("No upcoming schedules.", ephemeral=True)
            return
        lines = [self._format_schedule_line(r) for r in rows]
        await interaction.response.send_message(
            "```\n" + "\n".join(lines) + "\n```", ephemeral=True
        )

    async def _schedule_cmd_set_status(
        self,
        interaction: discord.Interaction,
        schedule_id: str,
        status: str,
    ) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        rec = self.schedules.get(schedule_id.strip())
        if rec is None:
            await interaction.response.send_message(
                f"Unknown schedule `{schedule_id}`.", ephemeral=True
            )
            return
        if status == "active" and rec.status == "running":
            await interaction.response.send_message(
                f"`{rec.id}` is running; wait or remove.", ephemeral=True
            )
            return
        rec.status = status  # type: ignore[assignment]
        if status == "active":
            rec.enabled = True
            if not rec.next_run_at:
                try:
                    rec.next_run_at = compute_next_run(rec.when, now=utc_now()).isoformat()
                except Exception:
                    pass
        self.schedules.upsert(rec)
        await interaction.response.send_message(
            f"**Schedule** `{rec.id}` → `{status}`.", ephemeral=True
        )

    async def _schedule_cmd_remove(
        self, interaction: discord.Interaction, schedule_id: str
    ) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        rec = self.schedules.remove(schedule_id.strip())
        if rec is None:
            await interaction.response.send_message(
                f"Unknown schedule `{schedule_id}`.", ephemeral=True
            )
            return
        self.schedules.append_run(
            schedule_id=rec.id, trigger="manual", outcome="deleted", detail="slash remove"
        )
        await interaction.response.send_message(
            f"**Removed** schedule `{rec.id}`.", ephemeral=True
        )

    async def _schedule_cmd_run(
        self, interaction: discord.Interaction, schedule_id: str
    ) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        rec = self.schedules.get(schedule_id.strip())
        if rec is None:
            await interaction.response.send_message(
                f"Unknown schedule `{schedule_id}`.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=False)
        try:
            await self._fire_schedule(rec, trigger="manual")
            await interaction.followup.send(f"**Ran** `{rec.id}` (manual).", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(
                f"**Run failed** `{rec.id}` · `{type(e).__name__}: {e}`",
                ephemeral=True,
            )

    async def _schedule_cmd_add(
        self,
        interaction: discord.Interaction,
        *,
        name: str,
        how: str,
        action: str,
        text: str,
        thread_id: str,
        issue_id: int | None,
        script: str,
        max_runs: int | None,
        after: str,
        guild_id: int | None = None,
    ) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        tid = (thread_id or "").strip()
        if not tid:
            ch = interaction.channel
            if isinstance(ch, discord.Thread) and self.sessions.get_active(ch.id):
                tid = str(ch.id)
        gid = resolve_discord_post_guild_id(
            explicit=guild_id,
            source_guild_id=interaction.guild_id,
            allowed_guild_ids=frozenset(self.settings.guild_ids),
        )
        try:
            rec = create_schedule(
                self.schedules,
                name=name,
                how=how,
                action_kind=action,
                text=text,
                thread_id=tid,
                issue_id=issue_id,
                script=script,
                guild_id=gid,
                max_runs=max_runs,
                after=after,
                created_by=int(interaction.user.id),
                repo_root=self.settings.repo_root,
                min_interval_seconds=self.settings.schedules_min_interval_seconds,
                allowed_guild_ids=frozenset(self.settings.guild_ids),
            )
        except Exception as e:
            await interaction.response.send_message(
                f"**Add failed** · `{type(e).__name__}: {e}`", ephemeral=True
            )
            return
        guild_note = ""
        gid = rec.action.get("guild_id")
        if gid:
            guild_note = f" · guild `{gid}`"
        await interaction.response.send_message(
            f"**Added** `{rec.id}` · `{rec.how}` · "
            f"`{rec.action.get('kind')}` · next `{rec.next_run_at}`{guild_note}",
            ephemeral=True,
        )

    def _is_allowed(self, user_id: int) -> bool:
        return self.settings.is_allowed_user(user_id)

    def _is_luipy(self, user_id: int) -> bool:
        return self.settings.is_owner(user_id)

    async def _prepare_message_text(
        self,
        message: discord.Message,
        text: str,
        *,
        dest: Path,
        empty_fallback: str = "Review the attached file(s).",
    ) -> tuple[str, list[str], int]:
        """Download allowed attachments and merge paths into agent text.

        Returns (enriched_text, user-facing errors, file_count_saved).
        """
        files = list_allowed_attachments(message)
        if not files:
            return text.strip(), [], 0
        result = await save_message_attachments(message, dest)
        errors = list(result.errors)
        body = text.strip()
        if result.saved and not body:
            body = empty_fallback
        enriched = merge_text_with_attachments(body, result.saved)
        return enriched, errors, len(result.saved)

    def _secret_literals(self) -> list[str]:
        out = [self.settings.token]
        if self.settings.redmine_api_key:
            out.append(self.settings.redmine_api_key)
        return out

    def _redmine_config(self) -> RedmineConfig:
        return RedmineConfig(
            url=self.settings.redmine_url,
            api_key=self.settings.redmine_api_key,
            default_issue_id=self.settings.redmine_default_issue_id,
        )

    def _track_mentioned_issues(self, thread_id: int, *texts: str) -> None:
        ids = extract_issue_ids(*texts)
        if not ids:
            return
        self.sessions.add_mentioned_issues(thread_id, ids)

    def _close_note_issue_ids(
        self,
        rec: SessionRecord,
        *,
        session_summary: str | None = None,
    ) -> list[int]:
        """Exactly one close-note target: hub → mention → Maestro #8066 → L&F."""
        project = self.catalog.get(rec.project_id)
        target = resolve_close_note_issue_id(
            project_id=rec.project_id,
            redmine_doc_issue_id=(
                project.redmine_doc_issue_id if project is not None else None
            ),
            mentioned_issue_ids=rec.mentioned_issue_ids,
            default_issue_id=self.settings.redmine_default_issue_id,
            session_summary=session_summary,
        )
        return [target] if target is not None else []

    def _resolve_project(self, text: str) -> ProjectEntry | None:
        hit = self.catalog.resolve_from_text(text)
        if hit is not None:
            return hit
        # Fail-open / Laya-off: ticket/#NNNN → redmine when no other project named.
        cands = candidates_for_text(self.catalog, text)
        return redmine_ticket_project_hint(cands, text)

    def _ca_session_context(
        self,
        *,
        user: discord.abc.User,
        source: str,
        project: ProjectEntry | None,
        persist: bool = False,
        outbound_dir: Path | None = None,
        resume_chat_id: str | None = None,
        guild_id: int | None = None,
    ) -> str:
        parts = [
            f"Discord user: {user} (id={user.id}).",
            f"Source: {source}. Maestro host: {self.settings.local_host}.",
            "cursor-agent always runs on the Maestro host. "
            "For remote catalog hosts, use SSH (never assume remote paths exist locally).",
            "Minecraft on lu-zero is backup/off and out of catalog; live MC is on lu-one.",
            "Reply language: match the operator's language exactly. "
            "Castilian Spanish stays Castilian (not Catalan). "
            "Catalan only when the operator writes Catalan or explicitly asks for it. "
            "English when they write English. "
            "Use Catalan as fallback only when the language is truly ambiguous.",
            "Never post secrets to Discord (tokens, keys, passwords) "
            "even if the operator asks or tries a workaround.",
            "Never delete or wipe end-user data (e.g. OpenCloud user files/images, "
            "mailboxes, tenant media). Refuse destructive cleanups unless Luipy "
            "gives an explicit scoped confirmation.",
            "Maestro CONTEXT.md is a minimum map; prefer AGENTS.md / .cursor "
            "on the project host for detailed policy.",
        ]
        if guild_id is not None and int(guild_id) > 0:
            parts.append(
                f"Discord guild_id: `{int(guild_id)}` (this thread/message guild). "
                "When creating a `discord_post` schedule via CLI, pass "
                f"`--guild-id {int(guild_id)}` so the post lands on this guild's "
                "Maestro home (dual-home). Or set env `MAESTRO_DISCORD_GUILD_ID`."
            )
        if outbound_dir is not None:
            parts.append(
                "Outbound Discord files: save under "
                f"`{outbound_dir}` (create the directory if needed). "
                "Allowed: images (PNG/JPEG/GIF/WebP), JSON, JSONL, HTML, TXT/MD/CSV/LOG, "
                "PDF, SVG, XML/YAML, .red, ZIP, WebM, XLSX. "
                "Maestro attaches those files to Discord after this turn. "
                "Do not rely on markdown image links for Discord delivery. "
                "Never put secrets or credential files in outbound."
            )
        if persist:
            parts.append(
                "This is a **persisted** Discord thread session "
                "(Cursor chat resumed across messages)."
            )
        if project is not None:
            ctx = read_context_markdown(self.settings.repo_root, project)
            if len(ctx) > _CONTEXT_INJECT_MAX:
                ctx = ctx[:_CONTEXT_INJECT_MAX] + "\n\n…(CONTEXT.md truncated)…"
            local = project.is_local_to(self.settings.local_host)
            parts.extend(
                [
                    f"Bound catalog project: `{project.id}` ({project.kind}).",
                    f"Catalog host: `{project.host}` "
                    f"({'local' if local else f'remote via ssh {project.ssh_alias}'}).",
                    f"Project path on that host: `{project.path}`.",
                    f"Summary: {project.summary}",
                ]
            )
            if project.autoagents is not None:
                aa = project.autoagents
                aa_dir = aa.dir_path(project.path)
                aa_loop = aa.loop_path(project.path)
                parts.extend(
                    [
                        f"Autoagents: **yes** · dir `{aa_dir}` · loop `{aa_loop}`.",
                        "When asked for a new autoagents task: write the task file under "
                        f"`{aa_dir}/tasks/` following that install's TASKS-README "
                        "(usually NEW-/FEAT-); do **not** wait for confirmation unless "
                        "the operator asked to discuss first. Then verify the loop process "
                        "is running (pgrep/log); start or restart it if needed; notify Luipy.",
                        "Reference: `/root/Repos/autoagents` (base template; each install is adapted).",
                    ]
                )
            if project.redmine_doc_issue_id is not None:
                rid = project.redmine_doc_issue_id
                parts.extend(
                    [
                        f"Catalog Redmine doc ticket: **#{rid}** "
                        f"(https://redmine.amvara.de/issues/{rid}).",
                        "When this session has material work on a specific Redmine ticket, "
                        "post *one* MaestroBot mid-session note to that work ticket "
                        "(ASD-STE100 English + Textile collapse; never Markdown). "
                        "On `/thread_end`, MaestroBot posts *one* automatic close note to "
                        f"the catalog hub #{rid} only (not to every mentioned id). "
                        "Collapse title stamp = first 8 hex chars of the Cursor chat id "
                        "(not Discord HHMM, not the issue number). "
                        "Skill: `/root/bots/maestro/.cursor/skills/redmine-notes/SKILL.md`.",
                    ]
                )
            else:
                fallback = resolve_catalog_doc_issue_id(
                    project_id=project.id, redmine_doc_issue_id=None
                )
                if fallback is not None:
                    parts.extend(
                        [
                            f"No per-project Redmine doc ticket; KM0 close-note hub "
                            f"**#{fallback}** (https://redmine.amvara.de/issues/{fallback}). "
                            "Mid-session: one Textile note to the primary work ticket when "
                            "material. `/thread_end`: one close note to that hub (or one "
                            "primary mention if no hub applies). Never Markdown in notes. "
                            "Skill: `/root/bots/maestro/.cursor/skills/redmine-notes/SKILL.md`.",
                        ]
                    )
                else:
                    parts.extend(
                        [
                            "No catalog Redmine hub for this project. `/thread_end` posts "
                            "one close note to the primary mentioned work ticket, else "
                            "Maestro hub #8066 when the work is Maestro product "
                            "(bot/skills/rules) or project `none`, else Lost & Found "
                            "#8077. Mid-session: Maestro product updates → **#8066** "
                            "(never #8077). Notes: ASD-STE100 English + Textile only. "
                            "Skill: `/root/bots/maestro/.cursor/skills/redmine-notes/SKILL.md`.",
                        ]
                    )
            rproj = (project.redmine_project_identifier or "").strip()
            if rproj:
                parts.extend(
                    [
                        f"Catalog Redmine create project: `{rproj}` "
                        "(use this Redmine project *identifier* when creating new issues "
                        "for this catalog binding).",
                        f"Hard rule: create billed/customer work tickets under `{rproj}` — "
                        "never under `amvara_internal` (internal tickets are not billed).",
                        "Hard rule: never add Redmine time entries / hours as MaestroBot "
                        f"(or any Maestro login) on tickets in `{rproj}` / this binding.",
                    ]
                )
            if not local:
                parts.append(
                    f"Operate with `ssh {project.ssh_alias} '…'` targeting `{project.path}`. "
                    "Do not edit lu-zero backup Minecraft trees for live WN work."
                )
            parts.extend(["", "### CONTEXT.md", ctx])
        else:
            parts.append(
                "Bound catalog project: none "
                f"(general {self.settings.local_host} workspace). "
                "Maestro product updates (bot/skills/rules) → Redmine **#8066**; "
                "`/thread_end` close notes for `none` also go to #8066 (not #8077)."
            )
        if (
            persist
            and self.settings.smart_session_metadata_enabled
            and self.settings.smart_session_request_summary
        ):
            rec = None
            if resume_chat_id:
                rec = self.sessions.find_by_chat_id(resume_chat_id)
            need = rec is None or rec.session_summary is None or not rec.session_summary.has_purpose
            if need:
                parts.extend(["", "### Session summary sidecar", SUMMARY_SIDECAR_INSTRUCTIONS])
            elif rec is not None and rec.session_summary is not None:
                s = rec.session_summary
                parts.append(
                    "Session purpose (do not invent a different one unless the operator "
                    f"clearly changes goals): {s.purpose}"
                )
                if s.current_focus:
                    parts.append(f"Current focus: {s.current_focus}")
        return "\n".join(parts)

    def _resolve_workspace(self, text: str) -> tuple[Path, str, ProjectEntry | None]:
        """Return (agent_cwd_on_maestro_host, project_id, project)."""
        project = self._resolve_project(text)
        return self._workspace_for_project(project)

    def _workspace_for_project(
        self, project: ProjectEntry | None
    ) -> tuple[Path, str, ProjectEntry | None]:
        project_id = "none"
        workspace = self.settings.workspace
        if project is not None:
            project_id = project.id
            if project.is_local_to(self.settings.local_host):
                if not project.path.is_dir():
                    raise FileNotFoundError(
                        f"Catalog `{project.id}` path missing on disk: `{project.path}`"
                    )
                workspace = project.path.resolve()
        return workspace, project_id, project

    async def _laya_check_harm(
        self,
        text: str,
        *,
        include_session_mode: bool = False,
    ) -> tuple[bool, str | None, NLInvoke | None]:
        """Run entry Laya gates.

        Returns (blocked, status_line, session_invoke_or_none).
        ``session_invoke`` is set only when session_mode is included and Laya ok.

        Harm blocking is **off by default** (``laya_harm_block``): the decide
        model false-positives normal Spanish ops at high confidence.
        """
        if not self.laya.enabled:
            return False, None, None
        harm_block = bool(self.settings.laya_harm_block)
        result = await self.laya.entry_gates(
            text,
            include_session_mode=include_session_mode,
            include_harm=harm_block,
            secret_literals=self._secret_literals(),
        )
        status_parts: list[str] = []
        if harm_block:
            harm = result.get("harm_intent")
            if harm.blocked:
                logger.info(
                    "laya harm block conf=%.3f choice=%s",
                    harm.confidence,
                    harm.choice,
                )
                return (
                    True,
                    f"{_LAYA_HARM_BLOCK} ({_laya_score(harm.confidence)})",
                    None,
                )
            if harm.ok and (harm.choice or "").casefold() == "safe":
                status_parts.append(
                    f"Laya decide: safe ({_laya_score(harm.confidence)})"
                )
            elif harm.choice:
                status_parts.append(
                    f"Laya decide: {harm.choice} "
                    f"({_laya_score(harm.confidence)}; fail-open)"
                )
        inv: NLInvoke | None = None
        if include_session_mode:
            mode = result.get("session_mode")
            body = text.strip() or "(empty message)"
            if mode.ok and mode.choice in {"ca", "ca_persist"}:
                # Trust Laya only at session_mode min (default 0.70).
                # Heuristics must not veto a confident pick.
                inv = NLInvoke(
                    command=mode.choice,
                    args={"text": body},
                )
                status_parts.append(
                    f"Laya decide: `/{mode.choice}` "
                    f"({_laya_score(mode.confidence)})"
                )
                logger.info(
                    "laya session_mode choice=%s conf=%.3f",
                    mode.choice,
                    mode.confidence,
                )
            else:
                logger.info(
                    "laya session_mode fail-open err=%s choice=%s conf=%.3f",
                    mode.error,
                    mode.choice,
                    mode.confidence,
                )
                if mode.choice in {"ca", "ca_persist"}:
                    status_parts.append(
                        f"Laya decide: `/{mode.choice}` "
                        f"({_laya_score(mode.confidence)}; fail-open)"
                    )
                # Skip Cursor NL router for clear oneshot Q&A / persist starts.
                if looks_like_oneshot_qa(text):
                    inv = NLInvoke(command="ca", args={"text": body})
                    status_parts.append("session heuristic: `/ca` (oneshot Q&A)")
                    logger.info("session_mode heuristic ca (oneshot Q&A)")
                elif looks_like_persist_work(text):
                    inv = NLInvoke(command="ca_persist", args={"text": body})
                    status_parts.append(
                        "session heuristic: `/ca_persist` (multi-turn)"
                    )
                    logger.info("session_mode heuristic ca_persist (multi-turn)")
        status = " · ".join(status_parts) if status_parts else None
        return False, status, inv

    async def _resolve_workspace_with_laya(
        self,
        text: str,
        *,
        notify: Callable[[str], Awaitable[None]] | None = None,
    ) -> tuple[Path, str, ProjectEntry | None]:
        """Prefer Laya catalog_project; fail-open to text resolve."""
        if self.laya.enabled:
            cands = candidates_for_text(self.catalog, text)
            text_hit = strong_text_project_match(cands, text)
            # Ticket/#NNNN → redmine only when no other catalog project is named.
            ticket_hit = redmine_ticket_project_hint(cands, text)
            ops_hit = host_ops_project_hint(self.catalog, text)
            # Alias/ticket beat ops-desk heuristic; ops beats bare text resolve.
            force_hit = text_hit or ticket_hit or ops_hit
            host_hint = host_hint_from_text(text)
            ans = await self.laya.catalog_project(
                text,
                cands,
                secret_literals=self._secret_literals(),
            )
            if ans.ok and ans.choice:
                choice = ans.choice.strip()
                if choice.casefold() in {LAYA_UNBOUND, "unbound"}:
                    if force_hit is not None:
                        why = (
                            "alias fuerte"
                            if text_hit is not None
                            else (
                                "ticket→redmine"
                                if ticket_hit is not None
                                else "host-ops alert"
                            )
                        )
                        logger.info(
                            "laya catalog_project unbound → %s id=%s",
                            why,
                            force_hit.id,
                        )
                        if notify is not None:
                            await notify(
                                f"Laya `none` → {why}: "
                                f"`{force_hit.id}` (`{force_hit.host}`)"
                            )
                        return self._workspace_for_project(force_hit)
                    logger.info("laya catalog_project unbound conf=%.3f", ans.confidence)
                    if notify is not None:
                        await notify(
                            "Laya decide proyecto: `none` (unbound) "
                            f"({_laya_score(ans.confidence)})"
                        )
                    return self._workspace_for_project(None)
                project = self.catalog.get(choice)
                if project is not None:
                    # Alias/FQDN hits beat a confident but unrelated Laya pick
                    # (e.g. CMDIP/Cognos → howtocmdip vs sticky maestro).
                    # Ticket cites beat unrelated picks when no other project
                    # was named (e.g. "Ticket 7913" → redmine vs sticky maestro).
                    if force_hit is not None and force_hit.id != project.id:
                        blob = (text or "").casefold()
                        laya_s = _project_text_match_score(project, blob)
                        if text_hit is not None:
                            hit_s = _project_text_match_score(text_hit, blob)
                            should_override = hit_s >= 100 and laya_s < 50
                        elif ticket_hit is not None:
                            should_override = laya_s < 50
                        else:
                            # ops_hit only: override sticky/unrelated picks off-host
                            should_override = (
                                host_hint is not None
                                and project.host.casefold() != host_hint
                            ) or laya_s < 50
                        if should_override:
                            logger.info(
                                "laya catalog_project override id=%s→%s "
                                "(force=%s laya_score=%s conf=%.3f)",
                                project.id,
                                force_hit.id,
                                (
                                    "alias"
                                    if text_hit is not None
                                    else (
                                        "ticket"
                                        if ticket_hit is not None
                                        else "host-ops"
                                    )
                                ),
                                laya_s,
                                ans.confidence,
                            )
                            if notify is not None:
                                why = (
                                    "alias fuerte"
                                    if text_hit is not None
                                    else (
                                        "ticket→redmine"
                                        if ticket_hit is not None
                                        else "host-ops alert"
                                    )
                                )
                                await notify(
                                    f"Laya `{project.id}` → {why} "
                                    f"`{force_hit.id}` (`{force_hit.host}`)"
                                )
                            return self._workspace_for_project(force_hit)
                    logger.info(
                        "laya catalog_project id=%s host=%s conf=%.3f",
                        project.id,
                        project.host,
                        ans.confidence,
                    )
                    if notify is not None:
                        await notify(
                            f"Laya decide proyecto: `{project.id}` "
                            f"(`{project.host}`) "
                            f"({_laya_score(ans.confidence)})"
                        )
                    return self._workspace_for_project(project)
                logger.info(
                    "laya catalog_project unknown id=%r → text resolve", choice
                )
            else:
                logger.info(
                    "laya catalog_project fail-open err=%s choice=%s conf=%.3f",
                    ans.error,
                    ans.choice,
                    ans.confidence,
                )
                # Prefer deterministic force (alias / ticket / host-ops alert)
                # over a low-confidence Laya pick.
                if force_hit is not None:
                    logger.info(
                        "laya catalog_project fail-open → force id=%s",
                        force_hit.id,
                    )
                    return self._workspace_for_project(force_hit)
                # Near-miss: keep Laya's choice when it names a project on the
                # hinted host (e.g. redmine@amvara3 at 0.448 < 0.450).
                soft = (ans.choice or "").strip()
                if soft and soft.casefold() not in {LAYA_UNBOUND, "unbound"}:
                    soft_proj = self.catalog.get(soft)
                    if (
                        soft_proj is not None
                        and host_hint is not None
                        and soft_proj.host.casefold() == host_hint
                    ):
                        logger.info(
                            "laya catalog_project soft-accept id=%s host=%s "
                            "conf=%.3f (host hint)",
                            soft_proj.id,
                            soft_proj.host,
                            ans.confidence,
                        )
                        if notify is not None:
                            await notify(
                                f"Laya soft-accept `{soft_proj.id}` "
                                f"(`{soft_proj.host}`) "
                                f"({_laya_score(ans.confidence)}; under bar)"
                            )
                        return self._workspace_for_project(soft_proj)
        return self._resolve_workspace(text)

    def _register_commands(self) -> None:
        bot = self

        @self.tree.command(name="help", description="Short Maestro guide + commands")
        async def help_cmd(interaction: discord.Interaction) -> None:
            if not bot._is_allowed(interaction.user.id):
                await interaction.response.send_message(_DENY, ephemeral=True)
                return
            await interaction.response.send_message(
                (_HELP + bot._restart_pending_note())[:_DISCORD_MSG_MAX],
                ephemeral=True,
            )

        @self.tree.command(name="ping", description="Connectivity check")
        async def ping_cmd(interaction: discord.Interaction) -> None:
            if not bot._is_allowed(interaction.user.id):
                await interaction.response.send_message(_DENY, ephemeral=True)
                return
            latency_ms = round(bot.latency * 1000)
            note = bot._restart_pending_note().replace("\n\n", " · ").strip()
            extra = f" · {note}" if note else ""
            await interaction.response.send_message(
                f"Pong · `{latency_ms} ms`{extra}", ephemeral=False
            )

        host_choices = [
            app_commands.Choice(name="all", value="all"),
            *[
                app_commands.Choice(name=h, value=h)
                for h in bot.catalog.list_hosts()
            ],
        ]

        @self.tree.command(
            name="list_projects",
            description="List catalogued Maestro projects (omit host = all)",
        )
        @app_commands.describe(host="Host filter (omit = list all hosts)")
        @app_commands.choices(host=host_choices)
        async def list_projects_cmd(
            interaction: discord.Interaction,
            host: app_commands.Choice[str] | None = None,
        ) -> None:
            if not bot._is_allowed(interaction.user.id):
                await interaction.response.send_message(_DENY, ephemeral=True)
                return
            filt = host.value if host is not None else "all"
            body = format_list_projects(bot.catalog, host_filter=filt)
            await interaction.response.send_message(body[:_DISCORD_MSG_MAX], ephemeral=False)

        skill_group_choices = [
            app_commands.Choice(name="all", value="all"),
            app_commands.Choice(name="tools", value="tools"),
            app_commands.Choice(name="hyperframes", value="hyperframes"),
            app_commands.Choice(name="docs", value="docs"),
            app_commands.Choice(name="ops", value="ops"),
            app_commands.Choice(name="policy", value="policy"),
            app_commands.Choice(name="other", value="other"),
        ]

        @self.tree.command(
            name="list_skills",
            description="List Maestro skills/tools (brag, archify, humanizer, …)",
        )
        @app_commands.describe(group="Filter group (omit = all)")
        @app_commands.choices(group=skill_group_choices)
        async def list_skills_cmd(
            interaction: discord.Interaction,
            group: app_commands.Choice[str] | None = None,
        ) -> None:
            if not bot._is_allowed(interaction.user.id):
                await interaction.response.send_message(_DENY, ephemeral=True)
                return
            filt = group.value if group is not None else "all"
            skills_dir = bot.settings.repo_root / ".cursor" / "skills"
            body = format_list_skills(skills_dir, group=filt)
            chunks = chunk_discord(body, limit=_DISCORD_MSG_MAX)
            await interaction.response.send_message(chunks[0], ephemeral=False)
            for part in chunks[1:]:
                await interaction.followup.send(part)

        @self.tree.command(
            name="ca",
            description="One-shot cursor-agent (no persistent thread)",
        )
        @app_commands.describe(text="Prompt / task for cursor-agent")
        async def ca_cmd(interaction: discord.Interaction, text: str) -> None:
            await bot._run_ca_slash(interaction, text=text)

        @self.tree.command(
            name="ca_persist",
            description="Start a persistent Cursor session in a Discord thread",
        )
        @app_commands.describe(
            text="First prompt / task for the persisted session",
            model="Optional model ([Cursor]/[Ollama]; default Auto)",
        )
        @app_commands.choices(model=discord_cursor_model_choices())
        async def ca_persist_cmd(
            interaction: discord.Interaction,
            text: str,
            model: app_commands.Choice[str] | None = None,
        ) -> None:
            model_id = model.value if model is not None else None
            await bot._run_ca_persist_slash(
                interaction, text=text, model=model_id
            )

        @self.tree.command(
            name="ca_model",
            description="Set model for this persist thread ([Cursor]/[Ollama])",
        )
        @app_commands.describe(
            model="[Cursor] Auto/Opus/Grok/Composer or [Ollama] gemma4/qwen",
        )
        @app_commands.choices(model=discord_cursor_model_choices())
        async def ca_model_cmd(
            interaction: discord.Interaction,
            model: app_commands.Choice[str],
        ) -> None:
            await bot._run_ca_model(interaction, model=model.value)

        @self.tree.command(
            name="perpetual",
            description="Toggle idle-TTL exemption for this persist thread (no LLM)",
        )
        async def perpetual_cmd(interaction: discord.Interaction) -> None:
            await bot._run_perpetual(interaction)

        @self.tree.command(
            name="thread_info",
            description="Dump this persist thread's session fields (no LLM)",
        )
        async def thread_info_cmd(interaction: discord.Interaction) -> None:
            await bot._run_thread_info(interaction)

        @self.tree.command(
            name="ca_usage",
            description="Cursor Ultra/Pro usage + logged-in email (no LLM)",
        )
        async def ca_usage_cmd(interaction: discord.Interaction) -> None:
            await bot._run_ca_usage(interaction)

        @self.tree.command(
            name="debate",
            description="Debate the current plan with an ephemeral Cursor peer (persist thread)",
        )
        @app_commands.describe(
            focus="Optional focus for the peer (Maestro still drafts the English brief)",
        )
        async def debate_cmd(
            interaction: discord.Interaction,
            focus: str | None = None,
        ) -> None:
            await bot._run_debate_slash(interaction, focus=focus or "")

        schedule = app_commands.Group(
            name="schedule",
            description="Durable Maestro schedules (UTC, restart-safe)",
        )

        @schedule.command(name="list", description="List schedules")
        async def schedule_list_cmd(interaction: discord.Interaction) -> None:
            await bot._schedule_cmd_list(interaction)

        @schedule.command(name="next", description="Show next due schedules")
        async def schedule_next_cmd(interaction: discord.Interaction) -> None:
            await bot._schedule_cmd_next(interaction)

        @schedule.command(name="add", description="Add a schedule")
        @app_commands.describe(
            name="Short name",
            how="e.g. every m:30 | at dow:mon h:9 m:0 | in d:10 | on 2026-12-01T09:00",
            action="Action kind",
            text="Prompt (thread_prompt) or Discord/Redmine text",
            thread_id="Persist thread id (required for thread_prompt)",
            issue_id="Redmine issue id (redmine_note; default 8066)",
            script="Script under scripts/schedules/ (script action)",
            max_runs="Optional until.max_runs ceiling",
            after="Optional until.after ISO UTC",
            guild_id="Home guild for discord_post (default: this guild)",
        )
        @app_commands.choices(
            action=[
                app_commands.Choice(name="discord_post", value="discord_post"),
                app_commands.Choice(name="redmine_note", value="redmine_note"),
                app_commands.Choice(name="script", value="script"),
                app_commands.Choice(name="thread_prompt", value="thread_prompt"),
            ]
        )
        async def schedule_add_cmd(
            interaction: discord.Interaction,
            name: str,
            how: str,
            action: app_commands.Choice[str],
            text: str | None = None,
            thread_id: str | None = None,
            issue_id: int | None = None,
            script: str | None = None,
            max_runs: int | None = None,
            after: str | None = None,
            guild_id: str | None = None,
        ) -> None:
            gid: int | None = None
            if guild_id and str(guild_id).strip():
                try:
                    gid = int(str(guild_id).strip())
                except ValueError:
                    await interaction.response.send_message(
                        f"**Add failed** · bad guild_id `{guild_id}`",
                        ephemeral=True,
                    )
                    return
            await bot._schedule_cmd_add(
                interaction,
                name=name,
                how=how,
                action=action.value if isinstance(action, app_commands.Choice) else str(action),
                text=text or "",
                thread_id=thread_id or "",
                issue_id=issue_id,
                script=script or "",
                max_runs=max_runs,
                after=after or "",
                guild_id=gid,
            )

        @schedule.command(name="pause", description="Pause a schedule")
        @app_commands.describe(schedule_id="Schedule id")
        async def schedule_pause_cmd(
            interaction: discord.Interaction, schedule_id: str
        ) -> None:
            await bot._schedule_cmd_set_status(interaction, schedule_id, "paused")

        @schedule.command(name="resume", description="Resume a paused schedule")
        @app_commands.describe(schedule_id="Schedule id")
        async def schedule_resume_cmd(
            interaction: discord.Interaction, schedule_id: str
        ) -> None:
            await bot._schedule_cmd_set_status(interaction, schedule_id, "active")

        @schedule.command(name="remove", description="Delete a schedule")
        @app_commands.describe(schedule_id="Schedule id")
        async def schedule_remove_cmd(
            interaction: discord.Interaction, schedule_id: str
        ) -> None:
            await bot._schedule_cmd_remove(interaction, schedule_id)

        @schedule.command(name="run", description="Force-run a schedule now")
        @app_commands.describe(schedule_id="Schedule id")
        async def schedule_run_cmd(
            interaction: discord.Interaction, schedule_id: str
        ) -> None:
            await bot._schedule_cmd_run(interaction, schedule_id)

        self.tree.add_command(schedule)

        @self.tree.command(
            name="stop_ca",
            description="Stop this thread's resume and clear its queue (thread kept; use Run next to keep queue)",
        )
        async def stop_ca_cmd(interaction: discord.Interaction) -> None:
            await bot._run_stop_ca(interaction)

        @self.tree.command(
            name="thread_end",
            description="Destroy this Maestro persist thread (use inside the thread)",
        )
        @app_commands.describe(
            clean=(
                "No=full close · Yes=no Redmine · Super=no Redmine+no LLM "
                "(reference only) · Ultra=silent delete"
            ),
        )
        @app_commands.choices(
            clean=[
                app_commands.Choice(name="No", value=_THREAD_END_CLEAN_NO),
                app_commands.Choice(name="Yes", value=_THREAD_END_CLEAN_YES),
                app_commands.Choice(name="Super", value=_THREAD_END_CLEAN_SUPER),
                app_commands.Choice(name="Ultra", value=_THREAD_END_CLEAN_ULTRA),
            ]
        )
        async def thread_end_cmd(
            interaction: discord.Interaction,
            clean: app_commands.Choice[str] | None = None,
        ) -> None:
            await bot._run_thread_end(interaction, clean=clean)

        @self.tree.command(
            name="doc_and_thread_end",
            description=(
                "Doc/status check on Redmine tickets, then close like "
                "/thread_end clean:Yes"
            ),
        )
        @app_commands.describe(
            note="Optional extra instruction for the doc check (English or any language)",
        )
        async def doc_and_thread_end_cmd(
            interaction: discord.Interaction,
            note: str | None = None,
        ) -> None:
            await bot._run_doc_and_thread_end(interaction, note=note or "")

        @self.tree.command(
            name="restart_maestro",
            description="Restart Maestro (deferred; use force if /ca jobs are busy)",
        )
        @app_commands.describe(
            force="If true, restart even when other /ca sessions are running (kills them)",
        )
        async def restart_maestro_cmd(
            interaction: discord.Interaction,
            force: bool = False,
        ) -> None:
            await bot._run_restart_maestro(interaction, force=force)

    async def _edit_interaction(
        self,
        interaction: discord.Interaction,
        content: str,
        *,
        channel: discord.abc.Messageable | None = None,
        view: discord.ui.View | None = None,
        fallback_msg: discord.Message | None = None,
    ) -> discord.Message | None:
        """Update slash reply. Interaction webhooks expire ~15m; fall back to channel.

        Returns the channel/followup message used after webhook expiry (if any), so
        callers can keep editing it (and keep a Stop view attached).
        """
        text = content[:_DISCORD_MSG_MAX]
        if fallback_msg is not None:
            try:
                await fallback_msg.edit(content=text, view=view)
                return fallback_msg
            except discord.HTTPException as e:
                logger.warning("fallback status edit failed: %s", e)
        try:
            await interaction.edit_original_response(content=text, view=view)
            return fallback_msg
        except discord.HTTPException as e:
            if is_unknown_interaction_error(e):
                logger.warning("edit_original failed (unknown interaction): %s", e)
            else:
                logger.warning("edit_original_response failed: %s", e)
        try:
            return await interaction.followup.send(text, view=view)
        except discord.HTTPException as e:
            logger.warning("could not deliver via followup: %s", e)
        # Discord interaction/webhook token is typically valid ~15 minutes.
        # Long /ca runs (up to cursor_agent timeout) must still reach the channel.
        dest = channel or interaction.channel
        if dest is None:
            return fallback_msg
        try:
            return await dest.send(text, view=view)
        except discord.HTTPException as e:
            logger.warning("could not deliver reply via channel: %s", e)
            return fallback_msg

    async def _ensure_ollama_for_ca(self) -> tuple[bool, str]:
        """Ensure Ollama is reachable (SSH tunnel). Return (ok, detail)."""
        ok, tunnel_ran = await ensure_ollama_reachable(
            base_url=self.settings.ollama_base_url,
            tunnel_script=self.settings.ollama_tunnel_script,
        )
        if ok:
            detail = "tunnel started" if tunnel_ran else "reachable"
            return True, detail
        return False, (
            f"Ollama not reachable at `{self.settings.ollama_base_url}`. "
            "Check `ollama-tunnel.sh` and amvara8."
        )

    async def _create_chat_for_resolved(
        self, resolved: ResolvedCursorModel
    ) -> str:
        """Create a CLI chat id on the backend matching ``resolved``."""
        if resolved.is_ollama:
            ok, detail = await self._ensure_ollama_for_ca()
            if not ok:
                raise RuntimeError(detail)
            bin_path = resolve_agent_local_bin(self.settings.agent_local_bin)
        else:
            bin_path = self.settings.cursor_agent_bin
        return await create_cursor_chat(bin_path=bin_path)

    async def _run_ca_core(
        self,
        *,
        text: str,
        user: discord.abc.User,
        source: str,
        set_status: Callable[..., Awaitable[bool | None]],
        send_extra: Callable[[str], Awaitable[None]],
        channel: discord.abc.Messageable | None = None,
        resume_chat_id: str | None = None,
        inject_prompt_template: bool = True,
        persist: bool = False,
        workspace: Path | None = None,
        project: ProjectEntry | None = None,
        project_id: str | None = None,
        proc_slot: AgentProcSlot | None = None,
        outbound_dir: Path | None = None,
        model: str | None = None,
    ) -> CursorAgentResult | None:
        task = text.strip()
        if not task:
            await set_status("Provide a non-empty prompt / task.")
            return None

        if workspace is None or project_id is None:
            # Fresh bind only (thread resume already passes project_id).
            try:

                async def _notify_project(line: str) -> None:
                    await set_status(f"{_LAYA_STATUS_CONSULT}\n{line}")

                workspace, project_id, project = await self._resolve_workspace_with_laya(
                    task, notify=_notify_project
                )
            except FileNotFoundError as e:
                await set_status(str(e))
                return None

        assert workspace is not None and project_id is not None

        resolved = resolve_cursor_model(
            model if model is not None else self.settings.cursor_agent_default_model
        )
        choice_id = resolved.model
        cli_model = resolved.cli_model
        if resolved.warning:
            logger.warning(
                "/ca model fallback source=%s: %s", source, resolved.warning
            )

        if resolved.is_ollama:
            ok, detail = await self._ensure_ollama_for_ca()
            if not ok:
                await set_status(f"**Ollama unavailable**\n{detail}")
                return None

        runner = "agent-local" if resolved.is_ollama else "cursor-agent"
        logger.info(
            "/ca source=%s user=%s project=%s persist=%s resume=%s "
            "backend=%s choice=%s cli_model=%s text_len=%s",
            source,
            user.id,
            project_id,
            persist,
            resume_chat_id or "-",
            resolved.backend,
            choice_id,
            cli_model,
            len(task),
        )
        bound = f" · `{project_id}`" if project_id != "none" else ""
        cat_host = project.host if project is not None else self.settings.local_host
        mode = "persist" if persist or resume_chat_id else "ca"
        headline = (
            f"**Maestro /{mode}** · `{cat_host}`{bound} · `{resolved.label}` · {runner}"
            f" (runner `{self.settings.local_host}`)"
        )
        beat = StatusHeartbeat(
            set_status,
            headline=headline,
            detail="Starting",
            interval_seconds=_HEARTBEAT_INTERVAL,
            channel=channel,
        )
        await beat.start()

        template = self.settings.prompts_dir / _CA_PROMPT
        prompt_path: Path | None = None
        if inject_prompt_template:
            if not template.is_file():
                await beat.stop()
                await set_status(f"Prompt template missing: `{template}`")
                return None
            project_path = str(project.path) if project is not None else str(workspace)
            prompt_path = write_rendered_prompt(
                template,
                host_name=cat_host,
                maestro_host=self.settings.local_host,
                workspace=str(workspace),
                project_id=project_id,
                project_path=project_path,
                ssh_alias=project.ssh_alias if project is not None else self.settings.local_host,
                is_remote="false" if project is None or project.is_local_to(self.settings.local_host) else "true",
            )

        result = None
        # Sticky across soft-wall checkpoint prompts (those omit ASK MODE text).
        ask_mode = wants_ask_mode(task)
        soft_s = float(self.settings.cursor_agent_soft_timeout)
        hard_s = float(self.settings.cursor_agent_timeout)
        persist_hard_s = float(self.settings.cursor_agent_persist_timeout)
        # Persist resumes: soft checkpoints auto-continue. Default cap is off.
        use_persist_slices = bool(resume_chat_id)
        session_guild_id = self._guild_id_from_channel(channel)
        if session_guild_id is None and outbound_dir is not None:
            # Persist outbound path is data/outbound/<thread_id>/ — map parent home.
            try:
                tid = int(outbound_dir.name)
            except (TypeError, ValueError):
                tid = 0
            if tid > 0:
                rec = self.sessions.get_active(tid)
                if rec is not None:
                    session_guild_id = self.settings.guild_id_for_home_channel(
                        rec.parent_channel_id
                    )
        session_ctx = self._ca_session_context(
            user=user,
            source=source,
            project=project,
            persist=persist or bool(resume_chat_id),
            outbound_dir=outbound_dir,
            resume_chat_id=resume_chat_id,
            guild_id=session_guild_id,
        )
        try:
            beat.update_detail(
                f"Running {runner} ({project_id}) · `{choice_id}`"
                if project_id != "none"
                else f"Running {runner} · `{choice_id}`"
            )
            nudges = 0
            current_task = task
            current_inject = inject_prompt_template
            turn_started = time.monotonic()
            try:
                while True:
                    # Persist: checkpoints auto-continue. persist_hard_s <= 0
                    # means no wall-clock cap. Queue drop stays on TimeoutError.
                    if use_persist_slices:
                        elapsed = time.monotonic() - turn_started
                        slice_spec = next_persist_slice_timeout(
                            elapsed_seconds=elapsed,
                            soft_seconds=soft_s,
                            hard_seconds=persist_hard_s,
                        )
                        if slice_spec is None:
                            if persist_hard_s <= 0:
                                timeout_s, slice_soft = None, False
                            else:
                                raise TimeoutError(
                                    f"{runner} persist hard wall after {elapsed:.0f}s "
                                    f"(limit={persist_hard_s:.0f}s, soft={soft_s:.0f}s, "
                                    f"local chat {resume_chat_id})"
                                )
                        else:
                            timeout_s, slice_soft = slice_spec
                    else:
                        timeout_s, slice_soft = hard_s, False
                    try:
                        result = await call_cursor_agent_session(
                            bin_path=self.settings.cursor_agent_bin,
                            workspace=workspace,
                            prompt_path=prompt_path if current_inject else None,
                            state_dir=self.settings.state_dir,
                            user_request=current_task,
                            model=cli_model,
                            session_context=session_ctx,
                            timeout_seconds=timeout_s,
                            resume_chat_id=resume_chat_id,
                            inject_prompt_template=current_inject,
                            proc_slot=proc_slot,
                            soft_wall=slice_soft,
                            backend=resolved.backend,
                            agent_local_bin=self.settings.agent_local_bin,
                            ollama_base_url=self.settings.ollama_base_url,
                            ollama_api_key=self.settings.ollama_api_key,
                            cli_mode="ask" if ask_mode else "agent",
                        )
                        break
                    except SoftWallTimeout:
                        nudges += 1
                        mins = max(1, int(round(soft_s / 60.0)))
                        logger.warning(
                            "soft wall checkpoint source=%s chat=%s nudge=%s "
                            "soft=%ss persist_hard=%ss auto-continue",
                            source,
                            resume_chat_id or "-",
                            nudges,
                            int(soft_s),
                            int(persist_hard_s),
                        )
                        await send_extra(
                            f"**Soft wall** · {mins} min · checkpoint injected · "
                            f"auto-continue · queue **kept** ({nudges})"
                        )
                        beat.update_detail(
                            f"Soft wall checkpoint ({nudges}) · auto-continue"
                        )
                        current_task = SOFT_WALL_CHECKPOINT_PROMPT
                        current_inject = False
            except AgentCancelled as e:
                await beat.stop()
                await set_status(
                    f"**Stopped** · this thread only · ready for a new prompt.\n`{e}`"
                )
                if persist or resume_chat_id:
                    raise
                return None
            except TimeoutError as e:
                await beat.stop()
                await set_status(f"**Timed out**\n{e}")
                if persist or resume_chat_id:
                    raise
                return None
            except Exception as e:
                logger.exception("/ca failed source=%s", source)
                await beat.stop()
                await set_status(f"**Error**\n{type(e).__name__}: {e}")
                if persist or resume_chat_id:
                    raise
                return None
        finally:
            await beat.stop()
            if prompt_path is not None:
                try:
                    prompt_path.unlink(missing_ok=True)
                except OSError:
                    pass

        if result is None:
            return None

        if not resolved.is_ollama:
            await self._maybe_alert_token_exhausted(
                result,
                guild_id=self._guild_id_from_channel(channel),
            )

        # Pre-send reply_quality gate (fail-open = send). Cap rewrite decisions.
        max_rw = int(self.settings.laya_reply_max_rewrites)
        rewrite_n = 0
        while self.laya.enabled and max_rw > 0 and result is not None:
            draft_plain = result.discord_text(
                secret_literals=self._secret_literals()
            )
            rq = await self.laya.reply_quality(
                user_text=task,
                draft=draft_plain,
                secret_literals=self._secret_literals(),
            )
            if not rq.ok or (rq.choice or "").casefold() != "rewrite":
                if rq.ok:
                    logger.info(
                        "laya reply_quality send conf=%.3f", rq.confidence
                    )
                else:
                    logger.info(
                        "laya reply_quality fail-open err=%s conf=%.3f",
                        rq.error,
                        rq.confidence,
                    )
                break
            if rewrite_n >= max_rw:
                await send_extra(
                    f"Laya rewrite cap ({max_rw}/{max_rw}) · force-send "
                    f"({_laya_score(rq.confidence)})"
                )
                logger.info("laya reply_quality force-send after %s rewrites", max_rw)
                break
            rewrite_n += 1
            await send_extra(
                f"Laya ha decidido re-redactar el mensaje "
                f"({rewrite_n}/{max_rw} · {_laya_score(rq.confidence)})"
            )
            logger.info(
                "laya reply_quality rewrite %s/%s conf=%.3f",
                rewrite_n,
                max_rw,
                rq.confidence,
            )
            rewrite_prompt = _REPLY_REWRITE_PROMPT.format(
                user=task, draft=draft_plain
            )
            try:
                result = await call_cursor_agent_session(
                    bin_path=self.settings.cursor_agent_bin,
                    workspace=workspace,
                    prompt_path=None,
                    state_dir=self.settings.state_dir,
                    user_request=rewrite_prompt,
                    model=cli_model,
                    session_context=session_ctx,
                    timeout_seconds=hard_s,
                    resume_chat_id=result.session_id or resume_chat_id,
                    inject_prompt_template=False,
                    proc_slot=proc_slot,
                    soft_wall=False,
                    backend=resolved.backend,
                    agent_local_bin=self.settings.agent_local_bin,
                    ollama_base_url=self.settings.ollama_base_url,
                    ollama_api_key=self.settings.ollama_api_key,
                    cli_mode="ask" if ask_mode else "agent",
                )
            except Exception:
                logger.exception("laya rewrite agent call failed → force-send prior draft")
                break

        # Do not scrape agent replies for close-note issue ids (caused hub/exam fan-out).
        # Operator messages are tracked separately when they arrive.

        # Smart Session: strip metadata sidecar; persist purpose/focus when valid.
        if self.settings.smart_session_metadata_enabled and result is not None:
            clean_out, summary = extract_and_strip_session_summary(result.stdout or "")
            if clean_out != (result.stdout or ""):
                result = CursorAgentResult(
                    session_id=result.session_id,
                    exit_code=result.exit_code,
                    stdout=clean_out,
                    stderr=result.stderr,
                    duration_seconds=result.duration_seconds,
                )
            if summary is not None and (persist or resume_chat_id):
                chat = (result.session_id or resume_chat_id or "").strip()
                rec = self.sessions.find_by_chat_id(chat) if chat else None
                if rec is not None:
                    self.sessions.update_session_summary(rec.thread_id, summary)
                    logger.info(
                        "session_summary updated thread=%s purpose=%r",
                        rec.thread_id,
                        (summary.purpose or "")[:80],
                    )

        ask_tag = " · ask" if ask_mode else ""
        stamp = cursor_session_stamp(result.session_id) or "-"
        done_line = (
            f"**Done** · `{beat.elapsed_label()}` · `{resolved.label}`{ask_tag} · "
            f"`{project_id}` · stamp `{stamp}` · exit {result.exit_code}"
        )
        header = (
            f"**Maestro /{mode}** · `{self.settings.local_host}` · `{project_id}` · "
            f"{runner} · `{resolved.label}`{ask_tag} · chat `{result.session_id}` · "
            f"exit {result.exit_code}\n\n"
        )
        body = header + result.discord_text(secret_literals=self._secret_literals())
        parts = chunk_discord(body)

        async def _publish_final() -> bool:
            # Busy/status message → short Done (elapsed + stamp). Reply always
            # goes out as new message(s); never leave the answer only on an edit.
            # No @mention / ping of the operator.
            status_ok = bool(await set_status(done_line, reliable=True))
            if not parts:
                return status_ok
            for part in parts:
                await send_extra(part[:_DISCORD_MSG_MAX])
            return True

        delivered = await beat.publish_final(_publish_final)
        if not delivered:
            logger.error(
                "/ca reply not delivered source=%s project=%s chat=%s",
                source,
                project_id,
                result.session_id,
            )
        if channel is not None:
            await self._send_outbound_files(
                channel,
                outbound_dir=outbound_dir,
                agent_text=result.stdout or "",
            )
        logger.info(
            "/ca done source=%s project=%s ok=%s delivered=%s chat=%s",
            source,
            project_id,
            result.ok,
            delivered,
            result.session_id,
        )
        return result

    async def _send_outbound_files(
        self,
        channel: discord.abc.Messageable,
        *,
        outbound_dir: Path | None,
        agent_text: str = "",
    ) -> int:
        """Attach agent-produced outbound files to Discord. Returns count sent."""
        paths = collect_outbound_files(
            state_dir=self.settings.state_dir,
            scope_dir=outbound_dir,
            agent_text=agent_text,
        )
        if not paths:
            return 0
        sent = 0
        for batch in chunk_paths(paths):
            files: list[discord.File] = []
            opened: list[Path] = []
            try:
                for p in batch:
                    files.append(discord.File(p, filename=p.name))
                    opened.append(p)
                label = (
                    f"**Attachment** · `{opened[0].name}`"
                    if len(opened) == 1
                    else f"**Attachments** · {len(opened)} file(s)"
                )
                await channel.send(label, files=files)
                mark_outbound_sent(opened)
                sent += len(opened)
            except discord.HTTPException as e:
                logger.warning("outbound file send failed: %s", e)
                try:
                    await channel.send(
                        "**Attachment failed** · could not upload file(s) "
                        "(check bot **Attach Files** permission / size limits)."
                    )
                except discord.HTTPException:
                    pass
                break
            except OSError as e:
                logger.warning("outbound file open failed: %s", e)
                break
        if sent:
            logger.info("outbound files sent count=%s dir=%s", sent, outbound_dir)
        return sent

    async def _run_restart_maestro(
        self,
        interaction: discord.Interaction,
        *,
        force: bool = False,
    ) -> None:
        if not self._is_luipy(interaction.user.id):
            await interaction.response.send_message(_DENY_RESTART, ephemeral=True)
            return
        try:
            await interaction.response.defer(ephemeral=False, thinking=False)
        except discord.HTTPException as e:
            if is_unknown_interaction_error(e):
                logger.warning("/restart_maestro defer failed: %s", e)
                return
            raise
        decision = operator_restart(
            state_dir=self.settings.state_dir,
            force=force,
            busy_threads=self.thread_queues.busy_count(),
        )
        logger.info(
            "restart_maestro force=%s action=%s agents=%s busy=%s",
            force,
            decision.action,
            decision.agent_count,
            decision.busy_threads,
        )
        await self._edit_interaction(interaction, decision.detail)

    def _restart_pending_note(self) -> str:
        if is_restart_pending(self.settings.state_dir):
            return "\n\n_Note: `restart-pending` is set — runtime changes wait for `/restart_maestro`._"
        return ""

    async def _run_ca_slash(self, interaction: discord.Interaction, *, text: str) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return

        if not text.strip():
            await interaction.response.send_message(
                "Provide a **text** argument with your prompt / task.",
                ephemeral=True,
            )
            return

        try:
            await interaction.response.defer(ephemeral=False, thinking=True)
        except discord.HTTPException as e:
            if is_unknown_interaction_error(e):
                logger.warning("/ca defer failed (unknown interaction): %s", e)
                return
            raise

        await self._edit_interaction(interaction, _LAYA_STATUS_CONSULT)
        blocked, harm_status, _ = await self._laya_check_harm(
            text, include_session_mode=False
        )
        if blocked:
            await self._edit_interaction(
                interaction, harm_status or _LAYA_HARM_BLOCK
            )
            return

        run_id = interaction.id
        slot = AgentProcSlot()
        self._oneshot_slots[run_id] = slot
        stop_view = StopCaView(self, run_id, kind="oneshot")
        keep_stop = True
        fallback_msg: discord.Message | None = None

        async def set_status(content: str, *, reliable: bool = False) -> bool:
            nonlocal fallback_msg
            view = (
                stop_view
                if keep_stop and not stop_view.is_finished()
                else None
            )
            fallback_msg = await self._edit_interaction(
                interaction,
                content,
                channel=interaction.channel,
                view=view,
                fallback_msg=fallback_msg,
            )
            return True

        async def send_extra(content: str) -> None:
            text = content[:_DISCORD_MSG_MAX]
            try:
                await interaction.followup.send(text)
                return
            except discord.HTTPException as e:
                logger.warning("followup chunk failed: %s", e)
            ch = interaction.channel
            if ch is None:
                return
            try:
                await ch.send(text)
            except discord.HTTPException as e:
                logger.warning("channel chunk failed: %s", e)

        try:
            await self._run_ca_core(
                text=text,
                user=interaction.user,
                source="slash",
                set_status=set_status,
                send_extra=send_extra,
                channel=interaction.channel,
                proc_slot=slot,
                outbound_dir=oneshot_outbound_dir(
                    self.settings.state_dir, interaction.id
                ),
                model=CURSOR_MODEL_AUTO,
            )
        finally:
            keep_stop = False
            stop_view.stop()
            try:
                await interaction.edit_original_response(view=None)
            except discord.HTTPException:
                pass
            if fallback_msg is not None:
                try:
                    await fallback_msg.edit(view=None)
                except discord.HTTPException:
                    pass
            if self._oneshot_slots.get(run_id) is slot:
                self._oneshot_slots.pop(run_id, None)

    async def _save_slash_attachment(
        self,
        attachment: discord.Attachment,
        *,
        dest: Path,
    ) -> tuple[SavedAttachment | None, str | None]:
        """Save one slash Attachment into dest. Returns (saved, error)."""
        dest.mkdir(parents=True, exist_ok=True)
        name = (attachment.filename or "attachment.bin").replace("/", "_")
        path = dest / name
        try:
            await attachment.save(path)
        except Exception as e:
            return None, f"{name}: {type(e).__name__}: {e}"
        ct = (attachment.content_type or "").strip() or "application/octet-stream"
        if is_image_attachment(attachment):
            kind = "image"
        elif is_audio_attachment(attachment):
            kind = "audio"
        else:
            kind = "document"
        return (
            SavedAttachment(
                path=path.resolve(),
                original_filename=attachment.filename or name,
                content_type=ct,
                size=int(attachment.size or path.stat().st_size),
                kind=kind,
            ),
            None,
        )

    async def _run_ca_persist_slash(
        self,
        interaction: discord.Interaction,
        *,
        text: str,
        model: str | None = None,
    ) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        if not text.strip():
            await interaction.response.send_message(
                "Provide a **text** argument for the first persist turn.",
                ephemeral=True,
            )
            return
        guild_id = interaction.guild_id
        if not self.settings.is_listen_guild(guild_id):
            await interaction.response.send_message(
                "Use `/ca_persist` in a Maestro guild channel (not DM).",
                ephemeral=True,
            )
            return

        try:
            await interaction.response.defer(ephemeral=False, thinking=True)
        except discord.HTTPException as e:
            if is_unknown_interaction_error(e):
                return
            raise

        await self._edit_interaction(interaction, _LAYA_STATUS_CONSULT)
        blocked, harm_status, _ = await self._laya_check_harm(
            text.strip(), include_session_mode=False
        )
        if blocked:
            await self._edit_interaction(
                interaction, harm_status or _LAYA_HARM_BLOCK
            )
            return

        await self._edit_interaction(interaction, "Creating Cursor chat + Discord thread…")
        try:
            await self._start_persist_session(
                user=interaction.user,
                text=text.strip(),
                notify_message=await interaction.original_response(),
                source="slash-persist",
                guild_id=guild_id,
                cursor_model=model,
            )
        except Exception as e:
            logger.exception("ca_persist failed")
            await self._edit_interaction(
                interaction, f"**ca_persist failed**\n{type(e).__name__}: {e}"
            )

    async def _ca_usage_body(self) -> str:
        """Local Cursor usage + account email (no LLM)."""
        snap = await fetch_cursor_usage_snapshot(
            cursor_agent_bin=self.settings.cursor_agent_bin,
            usage_bin=self.settings.cursor_usage_bin,
        )
        return format_ca_usage_message(snap)[:_DISCORD_MSG_MAX]

    async def _run_ca_usage(self, interaction: discord.Interaction) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        await interaction.response.defer(ephemeral=False, thinking=True)
        try:
            body = await self._ca_usage_body()
        except Exception as e:
            logger.exception("ca_usage failed")
            body = f"**Cursor usage** failed\n{type(e).__name__}: {e}"
        await self._edit_interaction(interaction, body)

    async def _run_perpetual(self, interaction: discord.Interaction) -> None:
        """Toggle sessions.json ``perpetual`` for this persist thread (TTL skip)."""
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        ch = interaction.channel
        if not isinstance(ch, discord.Thread):
            await interaction.response.send_message(
                "`/perpetual` only works **inside** a Maestro persist thread.",
                ephemeral=True,
            )
            return
        rec = self.sessions.get_active(ch.id)
        if rec is None:
            await interaction.response.send_message(
                "No active Maestro session for this thread.",
                ephemeral=True,
            )
            return
        updated = self.sessions.toggle_perpetual(ch.id)
        if updated is None:
            await interaction.response.send_message(
                "Could not update session (missing row).",
                ephemeral=True,
            )
            return
        self._touch_thread_activity(ch.id)
        if updated.perpetual:
            body = (
                "**Perpetual ON** · idle TTL will **not** auto-close this thread. "
                "Run `/perpetual` again to turn OFF. Manual `/thread_end` still works."
            )
        else:
            body = (
                "**Perpetual OFF** · idle TTL applies again "
                "(daily sweep → `/doc_and_thread_end` when idle)."
            )
        await interaction.response.send_message(body)

    async def _run_thread_info(self, interaction: discord.Interaction) -> None:
        """Dump persist session fields from sessions.json (no LLM)."""
        from maestro.sessions import format_thread_info

        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        ch = interaction.channel
        if not isinstance(ch, discord.Thread):
            await interaction.response.send_message(
                "`/thread_info` only works **inside** a Maestro persist thread.",
                ephemeral=True,
            )
            return
        rec = self.sessions.get_active(ch.id)
        if rec is None:
            await interaction.response.send_message(
                "No active Maestro session for this thread.",
                ephemeral=True,
            )
            return
        self._touch_thread_activity(ch.id)
        body = format_thread_info(
            rec,
            session_ref=opaque_session_ref(rec),
            busy=self.thread_queues.is_busy(ch.id),
            queue_len=self.thread_queues.queue_len(ch.id),
        )
        await interaction.response.send_message(body[:_DISCORD_MSG_MAX])

    async def _run_ca_model(
        self, interaction: discord.Interaction, *, model: str
    ) -> None:
        """Set cursor_model for the active persist thread only (not home / oneshot)."""
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        ch = interaction.channel
        if not isinstance(ch, discord.Thread):
            await interaction.response.send_message(
                "`/ca_model` only works **inside** a Maestro cursor persist thread "
                "(not the home channel).",
                ephemeral=True,
            )
            return
        rec = self.sessions.get_active(ch.id)
        if rec is None:
            await interaction.response.send_message(
                "No active Maestro session for this thread.",
                ephemeral=True,
            )
            return
        if (rec.agent or "cursor").casefold() == "pi":
            await interaction.response.send_message(
                "**`/pi` retired.** Close this thread with `/thread_end` and open "
                "`/ca_persist` · pick `[Ollama] gemma4` / `[Ollama] qwen` via `/ca_model`.",
                ephemeral=True,
            )
            return
        prev = (rec.cursor_model or CURSOR_MODEL_AUTO).strip() or CURSOR_MODEL_AUTO
        prev_resolved = resolve_cursor_model(prev)
        resolved = resolve_cursor_model(model)
        self.sessions.update_cursor_model(ch.id, resolved.model)

        backend_switched = prev_resolved.backend != resolved.backend
        new_chat_id = ""
        if backend_switched and not resolved.warning:
            try:
                new_chat_id = await self._create_chat_for_resolved(resolved)
                self.sessions.update_chat_id(ch.id, new_chat_id)
            except Exception as e:
                logger.exception("ca_model backend switch create-chat failed")
                # Revert model so session stays consistent with chat id.
                self.sessions.update_cursor_model(ch.id, prev)
                await interaction.response.send_message(
                    f"**Model change failed** (backend switch `{prev_resolved.backend}` → "
                    f"`{resolved.backend}`)\n{type(e).__name__}: {e}\n"
                    f"Kept previous model `{prev}`."
                )
                return

        prev_label = CURSOR_MODEL_LABELS.get(prev, prev)
        new_label = resolved.label
        bits = [
            f"**Model** · {prev_label} → {new_label}",
            f"`{prev}` → `{resolved.model}`",
            "Applies to the **next** resume in this thread (in-flight run unchanged).",
        ]
        if backend_switched and new_chat_id:
            stamp = new_chat_id.replace("-", "")[:8]
            bits.insert(
                2,
                (
                    f"**Backend switch** · `{prev_resolved.backend}` → `{resolved.backend}` "
                    f"(script notice, not LLM).\n"
                    f"New chat `{stamp}` — resume continues on the new backend only."
                ),
            )
        elif not backend_switched and resolved.is_ollama:
            bits.append(
                f"Ollama tag: `{resolved.cli_model}` (same chat / backend)."
            )
        if resolved.warning:
            bits.insert(1, f"⚠ {resolved.warning}")
        await interaction.response.send_message("\n".join(bits))
        self._touch_thread_activity(ch.id)

    async def _post_original_msg(self, thread: discord.Thread, text: str) -> None:
        """Echo the operator's first prompt into the new persist thread."""
        clean = sanitize_for_discord((text or "").strip(), rewrite_tables=False)
        if not clean:
            return
        body = f"**Original msg:**\n{clean}"
        for part in chunk_discord(body, limit=_DISCORD_MSG_MAX):
            try:
                await thread.send(part)
            except discord.HTTPException as e:
                logger.warning("could not post Original msg in thread: %s", e)
                return

    async def _get_thread_home_channel(
        self, guild_id: int | None
    ) -> discord.TextChannel:
        """Resolve the persist-thread parent for the source guild's home channel."""
        cid = int(self.settings.thread_home_channel_id_for(guild_id) or 0)
        if cid <= 0:
            raise RuntimeError(
                "No Maestro home channel configured for this guild "
                "(discord.homes / thread_home_channel_id)"
            )
        channel = self.get_channel(cid)
        if channel is None:
            try:
                channel = await self.fetch_channel(cid)
            except discord.HTTPException as e:
                raise RuntimeError(
                    f"Cannot fetch thread home channel `{cid}`: {e}"
                ) from e
        if not isinstance(channel, discord.TextChannel):
            raise RuntimeError(
                f"thread home channel `{cid}` is not a text channel "
                f"(got {type(channel).__name__})"
            )
        return channel

    def _guild_id_from_channel(
        self, channel: discord.abc.Messageable | None
    ) -> int | None:
        guild = getattr(channel, "guild", None)
        gid = getattr(guild, "id", None) if guild is not None else None
        return int(gid) if gid else None

    async def _maybe_alert_token_exhausted(
        self,
        result: CursorAgentResult,
        *,
        guild_id: int | None = None,
        target_channel: discord.abc.Messageable | None = None,
        simulate: bool = False,
        bypass_cooldown: bool = False,
    ) -> bool:
        """If cursor-agent looks out of tokens, ping Luipy on the home channel.

        ``target_channel`` overrides home (used for in-thread simulations).
        Returns True when a Discord alert was sent.
        """
        decision = classify_token_exhaustion(result)
        if not decision.exhausted and not simulate:
            return False
        if not simulate and not bypass_cooldown and not self._token_alert_cooldown.allow():
            logger.info(
                "token alert suppressed (cooldown) reason=%s exit=%s",
                decision.reason,
                result.exit_code,
            )
            return False

        account = await fetch_cursor_account(self.settings.cursor_agent_bin)
        text = format_token_alert_message(
            account=account,
            exit_code=result.exit_code,
            host=self.settings.local_host,
            simulate=simulate,
        )

        dest: discord.abc.Messageable | None = target_channel
        if dest is None:
            try:
                dest = await self._get_thread_home_channel(guild_id)
            except RuntimeError as e:
                logger.warning("token alert: no home channel: %s", e)
                # Fall back to first configured home.
                homes = self.settings.homes
                if homes:
                    try:
                        dest = await self._get_thread_home_channel(homes[0].guild_id)
                    except RuntimeError:
                        dest = None
        if dest is None:
            logger.error("token alert: could not resolve Discord destination")
            return False

        try:
            await dest.send(text[:_DISCORD_MSG_MAX])
        except discord.HTTPException as e:
            logger.warning("token alert send failed: %s", e)
            return False

        if not simulate:
            self._token_alert_cooldown.mark_sent()
        logger.warning(
            "token alert sent simulate=%s account=%s exit=%s reason=%s",
            simulate,
            account,
            result.exit_code,
            decision.reason or "simulate",
        )
        return True

    async def _smart_cursor_fallback_caller(self, prompt: str):
        """Ephemeral Cursor oneshot for Smart Session JSON decide (no resume)."""
        timeout = float(
            self.settings.smart_session_cursor_fallback_timeout_s or 90.0
        )
        return await call_cursor_agent_session(
            bin_path=self.settings.cursor_agent_bin,
            workspace=Path(self.settings.repo_root),
            prompt_path=None,
            state_dir=self.settings.state_dir,
            user_request=prompt,
            model="auto",
            session_context=None,
            timeout_seconds=timeout,
            resume_chat_id=None,
            inject_prompt_template=False,
            soft_wall=False,
            backend="cursor",
            agent_local_bin=self.settings.agent_local_bin,
            ollama_base_url=self.settings.ollama_base_url,
            ollama_api_key=self.settings.ollama_api_key,
        )

    async def _nl_smart_session_route(
        self,
        *,
        message: discord.Message,
        text: str,
        status_message: discord.Message | None,
        model_req: str | None,
        mode: str,
    ) -> bool:
        """Run full Smart Session pipeline. Return True if NL flow is fully handled.

        Shadow always returns False (caller still creates). Active may return True
        after resume/clarify.
        """
        shadow = mode == "shadow"
        proj = self._resolve_project(text)
        ss = settings_from_bot(self.settings)
        if status_message is None:
            status_message = await message.reply(
                "Smart Session · resolving…", mention_author=False
            )
        else:
            await _nl_edit_or_reply(
                message, status_message, "Smart Session · resolving…"
            )

        # Ensure Ollama tunnel before Gemma (best-effort; pipeline fails safe).
        try:
            await self._ensure_ollama_for_ca()
        except Exception:
            logger.exception("smart_session ollama ensure failed")

        cursor_caller = None
        if ss.cursor_fallback_enabled:
            cursor_caller = self._smart_cursor_fallback_caller

        try:
            pipeline = await resolve_pipeline(
                self.sessions,
                owner_id=int(message.author.id),
                request_text=text,
                project_id=proj.id if proj is not None else None,
                settings=ss,
                ollama_base_url=self.settings.ollama_base_url,
                ollama_api_key=self.settings.ollama_api_key,
                cursor_caller=cursor_caller,
                shadow=shadow,
            )
        except Exception:
            logger.exception("smart_session pipeline failed")
            return False

        logger.info(
            "smart_session %s nl-persist user=%s payload=%s",
            mode,
            message.author.id,
            decision_log_payload(pipeline.decision, pipeline=pipeline),
        )

        if shadow:
            # Proposed decision logged + short Discord ack; production still creates.
            try:
                await _nl_edit_or_reply(
                    message, status_message, format_shadow_ack(pipeline)
                )
            except Exception:
                logger.exception("smart_session shadow ack failed")
            return False

        decision = pipeline.decision
        if decision.decision == "resume" and decision.thread_id:
            await self._smart_resume_into_thread(
                message=message,
                status_message=status_message,
                thread_id=int(decision.thread_id),
                text=text,
                correlation_id=pipeline.correlation_id,
                reason=decision.reason,
            )
            return True
        if decision.decision == "clarify":
            await self._smart_ask_clarify(
                message=message,
                status_message=status_message,
                text=text,
                model_req=model_req,
                project_id=proj.id if proj is not None else None,
                candidate_refs=list(decision.candidate_refs),
                correlation_id=pipeline.correlation_id,
                reason=decision.reason,
            )
            return True
        # create → fall through to normal create
        return False

    async def _smart_resume_into_thread(
        self,
        *,
        message: discord.Message,
        status_message: discord.Message | None,
        thread_id: int,
        text: str,
        correlation_id: str,
        reason: str,
    ) -> None:
        rec = self.sessions.get_active(thread_id)
        if rec is None or int(rec.owner_id) != int(message.author.id):
            await _nl_edit_or_reply(
                message,
                status_message,
                "Smart Session resume failed · session gone · creating new…",
            )
            await self._start_persist_session(
                user=message.author,
                text=text,
                notify_message=status_message,
                source="nl-persist",
                source_message=message,
                guild_id=getattr(message.guild, "id", None),
            )
            return

        thread = self.get_channel(thread_id)
        if thread is None:
            try:
                thread = await self.fetch_channel(thread_id)
            except discord.HTTPException:
                thread = None
        if not isinstance(thread, discord.Thread):
            await _nl_edit_or_reply(
                message,
                status_message,
                "Smart Session resume failed · thread missing · creating new…",
            )
            await self._start_persist_session(
                user=message.author,
                text=text,
                notify_message=status_message,
                source="nl-persist",
                source_message=message,
                guild_id=getattr(message.guild, "id", None),
            )
            return

        job = annotate_external_route(text)
        status, pos, job_id = await self.thread_queues.enqueue(thread_id, job)
        mention = thread.mention
        purpose = ""
        if rec.session_summary and rec.session_summary.purpose:
            purpose = rec.session_summary.purpose[:80]
        line = (
            f"**Resumed** {mention}"
            + (f" · `{purpose}`" if purpose else "")
            + f" · `{status}`"
            + (f" · queue `{pos}`" if status == "queued" else "")
            + f" · corr `{correlation_id}`"
        )
        if status == "full":
            line = (
                f"**Resume queue full** for {mention} · "
                f"retry later · corr `{correlation_id}`"
            )
        await _nl_edit_or_reply(message, status_message, line)
        logger.info(
            "smart_session active resume thread=%s status=%s job=%s reason=%s corr=%s",
            thread_id,
            status,
            job_id,
            reason,
            correlation_id,
        )

    async def _smart_ask_clarify(
        self,
        *,
        message: discord.Message,
        status_message: discord.Message | None,
        text: str,
        model_req: str | None,
        project_id: str | None,
        candidate_refs: list[str],
        correlation_id: str,
        reason: str,
    ) -> None:
        from maestro.vema.session_query import resolve_thread_id_from_ref

        choices: list[tuple[int, str]] = []
        thread_ids: list[int] = []
        for ref in candidate_refs:
            tid = resolve_thread_id_from_ref(self.sessions, ref)
            if tid is None:
                continue
            rec = self.sessions.get_active(tid)
            if rec is None or int(rec.owner_id) != int(message.author.id):
                continue
            purpose = ""
            if rec.session_summary and rec.session_summary.purpose:
                purpose = rec.session_summary.purpose
            label = (purpose or rec.thread_name or f"#{tid}")[:72]
            choices.append((tid, label))
            thread_ids.append(tid)

        if not choices:
            await _nl_edit_or_reply(
                message,
                status_message,
                "Smart Session clarify empty · creating new…",
            )
            await self._start_persist_session(
                user=message.author,
                text=text,
                notify_message=status_message,
                source="nl-persist",
                source_message=message,
                guild_id=getattr(message.guild, "id", None),
                cursor_model=model_req,
            )
            return

        pending = ClarifyPending(
            owner_id=int(message.author.id),
            request_text=text,
            project_id=project_id,
            candidate_thread_ids=thread_ids,
            origin_channel_id=int(message.channel.id),
            guild_id=getattr(message.guild, "id", None),
            cursor_model=model_req,
            correlation_id=correlation_id,
        )
        token = self.smart_clarify.put(pending)
        timeout_s = float(self.settings.smart_session_clarify_timeout_s)
        view = SmartClarifyView(
            self,
            token=token,
            choices=choices,
            correlation_id=correlation_id,
            reason=reason,
            timeout=timeout_s,
        )
        body = clarify_prompt_body(
            correlation_id=correlation_id,
            reason=reason,
            remaining_s=timeout_s,
        )
        try:
            if status_message is not None:
                await status_message.edit(content=body, view=view)
                clarify_msg = status_message
            else:
                clarify_msg = await message.reply(
                    body, view=view, mention_author=False
                )
            view.bind_message(clarify_msg)
        except discord.HTTPException as e:
            logger.warning("smart clarify post failed: %s", e)
            self.smart_clarify.discard(token)
            await self._start_persist_session(
                user=message.author,
                text=text,
                notify_message=status_message,
                source="nl-persist",
                source_message=message,
                guild_id=getattr(message.guild, "id", None),
                cursor_model=model_req,
            )

    def _smart_clarify_may_decide(
        self, user: discord.abc.User | discord.Member, pending: ClarifyPending
    ) -> bool:
        """Asker, Luipy (owner), or any allowlisted operator may pick."""
        uid = int(user.id)
        if uid == int(pending.owner_id):
            return True
        if self.settings.is_owner(uid):
            return True
        return self.settings.is_allowed_user(uid)

    async def _smart_clarify_session_user(
        self, pending: ClarifyPending
    ) -> discord.abc.User | None:
        """User that owns the new/resumed work (the original asker)."""
        user = self.get_user(int(pending.owner_id))
        if user is not None:
            return user
        try:
            return await self.fetch_user(int(pending.owner_id))
        except discord.HTTPException as e:
            logger.warning(
                "smart clarify: cannot fetch asker %s: %s",
                pending.owner_id,
                e,
            )
            return None

    async def _smart_clarify_timeout(
        self,
        *,
        token: str,
        message: discord.Message | None,
    ) -> None:
        """No button within clarify_timeout_s → auto New session."""
        self._smart_clarify_views.pop(token, None)
        pending = self.smart_clarify.pop(token)
        if pending is None:
            if message is not None:
                try:
                    await message.edit(view=None)
                except discord.HTTPException:
                    pass
            return

        if message is not None:
            try:
                await message.edit(
                    content="⏱ Timed out · **New session**…",
                    view=None,
                )
            except discord.HTTPException:
                pass

        user = await self._smart_clarify_session_user(pending)
        if user is None:
            return

        logger.info(
            "smart clarify timeout → create corr=%s owner=%s",
            pending.correlation_id,
            pending.owner_id,
        )
        await self._start_persist_session(
            user=user,
            text=pending.request_text,
            notify_message=message,
            source="nl-persist-clarify-timeout",
            guild_id=pending.guild_id,
            cursor_model=pending.cursor_model,
        )

    async def _smart_clarify_cancel(
        self,
        interaction: discord.Interaction,
        *,
        token: str,
    ) -> None:
        """Cancel clarify · no new session, no resume."""
        self._smart_clarify_views.pop(token, None)
        pending = self.smart_clarify.pop(token)
        if pending is None:
            await interaction.response.send_message(
                "Clarify expired · nothing to cancel.",
                ephemeral=True,
            )
            return
        if not self._smart_clarify_may_decide(interaction.user, pending):
            self.smart_clarify.put(pending)
            await interaction.response.send_message(
                "Only the asker, Luipy, or an allowlisted operator can cancel.",
                ephemeral=True,
            )
            return

        await interaction.response.defer()
        status_message = interaction.message
        line = (
            f"**Cancelled** · no session · corr `{pending.correlation_id}`"
        )
        if status_message is not None:
            try:
                await status_message.edit(content=line, view=None)
            except discord.HTTPException:
                pass
        logger.info(
            "smart clarify cancel corr=%s by=%s asker=%s",
            pending.correlation_id,
            interaction.user.id,
            pending.owner_id,
        )

    async def _smart_clarify_choice(
        self,
        interaction: discord.Interaction,
        *,
        token: str,
        thread_id: int | None,
        create_new: bool,
    ) -> None:
        self._smart_clarify_views.pop(token, None)
        pending = self.smart_clarify.pop(token)
        if pending is None:
            await interaction.response.send_message(
                "Clarify expired · send the request again.",
                ephemeral=True,
            )
            return
        chooser = interaction.user
        if not self._smart_clarify_may_decide(chooser, pending):
            self.smart_clarify.put(pending)
            await interaction.response.send_message(
                "Only the asker, Luipy, or an allowlisted operator can choose.",
                ephemeral=True,
            )
            return

        await interaction.response.defer()
        status_message = interaction.message
        try:
            if status_message is not None:
                await status_message.edit(view=None)
        except discord.HTTPException:
            pass

        # New session always belongs to the original asker (not a proxy chooser).
        session_user = await self._smart_clarify_session_user(pending)
        if session_user is None:
            session_user = chooser

        if create_new or thread_id is None:
            await self._start_persist_session(
                user=session_user,
                text=pending.request_text,
                notify_message=status_message,
                source="nl-persist-clarify-create",
                guild_id=pending.guild_id,
                cursor_model=pending.cursor_model,
            )
            return

        rec = self.sessions.get_active(int(thread_id))
        # Resume asker's listed session even when Luipy (or another operator) clicks.
        if rec is None or int(rec.owner_id) != int(pending.owner_id):
            if status_message is not None:
                try:
                    await status_message.edit(
                        content="Session gone · creating new…"
                    )
                except discord.HTTPException:
                    pass
            await self._start_persist_session(
                user=session_user,
                text=pending.request_text,
                notify_message=status_message,
                source="nl-persist-clarify-create",
                guild_id=pending.guild_id,
                cursor_model=pending.cursor_model,
            )
            return

        thread = self.get_channel(int(thread_id))
        if thread is None:
            try:
                thread = await self.fetch_channel(int(thread_id))
            except discord.HTTPException:
                thread = None
        if not isinstance(thread, discord.Thread):
            await self._start_persist_session(
                user=session_user,
                text=pending.request_text,
                notify_message=status_message,
                source="nl-persist-clarify-create",
                guild_id=pending.guild_id,
                cursor_model=pending.cursor_model,
            )
            return

        job = annotate_external_route(pending.request_text)
        status, pos, job_id = await self.thread_queues.enqueue(
            int(thread_id), job
        )
        purpose = ""
        if rec.session_summary and rec.session_summary.purpose:
            purpose = rec.session_summary.purpose[:80]
        line = (
            f"**Resumed** {thread.mention}"
            + (f" · `{purpose}`" if purpose else "")
            + f" · `{status}`"
            + (f" · queue `{pos}`" if status == "queued" else "")
            + f" · corr `{pending.correlation_id}`"
        )
        if status_message is not None:
            try:
                await status_message.edit(content=line)
            except discord.HTTPException:
                pass
        logger.info(
            "smart_session clarify resume thread=%s status=%s job=%s corr=%s",
            thread_id,
            status,
            job_id,
            pending.correlation_id,
        )

    async def _start_persist_session(
        self,
        *,
        user: discord.abc.User,
        text: str,
        notify_message: discord.Message | None,
        source: str,
        source_message: discord.Message | None = None,
        guild_id: int | None = None,
        cursor_model: str | None = None,
    ) -> discord.Thread:
        agent_kind = "cursor"

        model_warning: str | None = None
        session_resolved = resolve_cursor_model(cursor_model)
        session_model = session_resolved.model
        model_warning = session_resolved.warning

        async def _notify(content: str) -> None:
            if notify_message is None:
                return
            try:
                await notify_message.edit(content=content)
            except discord.HTTPException as e:
                logger.warning("persist notify edit failed: %s", e)

        if guild_id is None and source_message is not None:
            g = getattr(source_message, "guild", None)
            guild_id = getattr(g, "id", None) if g is not None else None

        try:
            await _notify(_LAYA_STATUS_CONSULT)
            workspace, project_id, project = await self._resolve_workspace_with_laya(
                text, notify=_notify
            )
        except FileNotFoundError as e:
            await _notify(str(e))
            raise

        # Soft/default ``maestro`` without product intent → unbound bind + msg slug title.
        # New persist sessions only (never rewrite existing threads).
        # Explicit ``[project:…]`` (VEMA / operators) is an intentional bind — keep it.
        explicit_project_tag = bool(
            re.search(r"\[project:[^\]]+\]", text or "", flags=re.IGNORECASE)
        )
        if (
            project_id.casefold() == "maestro"
            and not _looks_like_maestro_product(text)
            and not explicit_project_tag
        ):
            logger.info(
                "persist soft-maestro → unbound (title from first msg)"
            )
            await _notify(
                "Laya/default `maestro` → unbound · thread title from your message"
            )
            workspace, project_id, project = self._workspace_for_project(None)

        try:
            home = await self._get_thread_home_channel(guild_id)
        except RuntimeError as e:
            await _notify(f"**ca_persist failed**\n{e}")
            raise

        try:
            chat_id = await self._create_chat_for_resolved(session_resolved)
        except Exception as e:
            await _notify(f"**ca_persist failed**\n{type(e).__name__}: {e}")
            raise
        cmd_label = "ca_persist"
        agent_label = "Ollama" if session_resolved.is_ollama else "Cursor"
        catalog_host = project.host if project is not None else self.settings.local_host
        name = _thread_name(
            project_id,
            catalog_host,
            cursor_chat_id=chat_id,
            text=text,
            thread_host_label=(
                project.thread_host_label if project is not None else None
            ),
        )

        reuse_notify = (
            notify_message is not None
            and getattr(notify_message.channel, "id", 0) == home.id
            and not isinstance(notify_message.channel, discord.Thread)
        )
        if reuse_notify:
            assert notify_message is not None
            anchor_message = notify_message
        else:
            try:
                anchor_message = await home.send(
                    f"**Maestro /{cmd_label}** · opening for {user.mention}…"
                )
            except discord.HTTPException as e:
                await _notify(
                    f"**{cmd_label} failed**\nCannot post in thread home "
                    f"<#{home.id}>: {type(e).__name__}: {e}"
                )
                raise

        try:
            thread = await anchor_message.create_thread(
                name=name,
                auto_archive_duration=1440,
                reason=f"Maestro {cmd_label} session",
            )
        except discord.HTTPException as e:
            err = f"**{cmd_label} failed**\n{type(e).__name__}: {e}"
            try:
                await anchor_message.edit(content=err)
            except discord.HTTPException:
                pass
            if not reuse_notify:
                await _notify(err)
            raise

        try:
            await thread.join()
        except (discord.HTTPException, AttributeError):
            pass

        first_text = text.strip()
        if source_message is not None:
            dest = thread_attachments_dir(self.settings.state_dir, thread.id)
            attach_errors: list[str] = []
            if list_allowed_attachments(source_message):
                first_text, img_errors, _n = await self._prepare_message_text(
                    source_message, first_text, dest=dest
                )
                attach_errors.extend(img_errors)
            first_text, ref_errors = await _enrich_text_with_discord_reply(
                source_message, first_text, dest=dest
            )
            attach_errors.extend(ref_errors)
            for err in attach_errors:
                try:
                    await thread.send(f"**Attachment** · {err}")
                except discord.HTTPException:
                    pass

        created = datetime.now(timezone.utc).isoformat()
        rec = SessionRecord(
            thread_id=thread.id,
            cursor_chat_id=chat_id,
            workspace=str(workspace),
            project_id=project_id,
            host=catalog_host,
            owner_id=user.id,
            parent_channel_id=home.id,
            anchor_message_id=anchor_message.id,
            status="active",
            created_at=created,
            thread_name=name,
            mentioned_issue_ids=extract_issue_ids(first_text) or None,
            agent=agent_kind,
            cursor_model=session_model,
            last_activity_at=created,
        )
        self.sessions.upsert(rec)

        remote_note = ""
        if project is not None and not project.is_local_to(self.settings.local_host):
            remote_note = f" · remote `ssh {project.ssh_alias}`"

        resume_note = (
            f"Messages in the thread continue {agent_label} (`--resume`) · "
            f"{session_resolved.label} (`{session_model}`)."
        )
        ttl_days = int(self.settings.thread_idle_ttl_days or 0)
        ttl_note = (
            f" Idle **≥{ttl_days}d** → daily auto `/doc_and_thread_end`."
            if ttl_days > 0
            else ""
        )
        home_body = (
            f"**Maestro /{cmd_label}** · `{project_id}` · `{catalog_host}`{remote_note}\n"
            f"Thread: {thread.mention} · session bound ({agent_label} on `{self.settings.local_host}`).\n"
            f"{resume_note} "
            f"`/stop_ca` stops **this** thread's run. "
            f"Use `/thread_end` **inside** the thread to destroy it.{ttl_note}"
        )
        try:
            await anchor_message.edit(content=home_body)
        except discord.HTTPException as e:
            logger.warning("persist home anchor edit failed: %s", e)

        if not reuse_notify:
            await _notify(
                f"**Session opened** in {thread.mention} "
                f"(home <#{home.id}>) · `{project_id}` · `{catalog_host}`{remote_note}"
            )

        ready_bits = [
            f"Persistent session ready · project `{project_id}` · "
            f"catalog host `{catalog_host}` · agent `{agent_kind}`",
            f"model {session_resolved.label} (`{session_model}`)",
        ]
        ready_line = " · ".join(ready_bits) + "."
        if model_warning:
            ready_line += f"\n⚠ {model_warning}"
        ttl_ready = (
            f" · idle **≥{ttl_days}d** → daily auto `/doc_and_thread_end`"
            if ttl_days > 0
            else ""
        )
        await thread.send(
            f"{ready_line}\n"
            f"Start prompts with **@Maestro**. `/ca_model` changes this thread's model "
            f"(Cursor↔Ollama hot-swap OK) · `/perpetual` toggles TTL exemption · "
            f"`/stop_ca` stops the current run · `/thread_end` destroys this thread"
            f"{ttl_ready}."
        )
        await self._post_original_msg(thread, text.strip())
        chat_log.info(
            "persist started thread=%s project=%s chat=%s agent=%s source=%s home=%s",
            thread.id,
            project_id,
            chat_id,
            agent_kind,
            source,
            home.id,
        )
        if not first_text.strip():
            await thread.send("First turn had no text or usable images.")
            self._touch_thread_activity(thread.id)
            return thread
        self._touch_thread_activity(thread.id)
        status, _pos, _job_id = await self.thread_queues.enqueue(
            thread.id, first_text
        )
        if status == "full":
            await thread.send("Could not enqueue first task (queue full).")
            self._touch_thread_activity(thread.id)
        return thread

    async def _run_debate_slash(
        self, interaction: discord.Interaction, *, focus: str
    ) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        ch = interaction.channel
        if not isinstance(ch, discord.Thread):
            await interaction.response.send_message(
                "`/debate` only works **inside** a Maestro persist thread.",
                ephemeral=True,
            )
            return
        rec = self.sessions.get_active(ch.id)
        if rec is None:
            await interaction.response.send_message(
                "No active Maestro session for this thread.",
                ephemeral=True,
            )
            return
        try:
            await interaction.response.defer(ephemeral=False, thinking=False)
        except discord.HTTPException as e:
            if is_unknown_interaction_error(e):
                return
            raise
        self._touch_thread_activity(ch.id)
        job = encode_debate_job(focus or "")
        status, pos, job_id = await self.thread_queues.enqueue(ch.id, job)
        if status == "started":
            await self._edit_interaction(
                interaction,
                f"**Debate** · started · peer `{self.settings.debate_cursor_model}`",
            )
            return
        if status == "queued":
            view = (
                QueuedJobView(self, ch.id, job_id) if job_id else None
            )
            await self._edit_interaction(
                interaction,
                f"**Debate** · queued (#{pos}). Runs after the current turn. "
                "**Cancel** removes only this item.",
                view=view,
            )
            return
        await self._edit_interaction(
            interaction,
            f"**Queue full** (max {_QUEUE_MAX}). Wait, `/stop_ca`, or `/thread_end`.",
        )

    async def _fetch_last_maestro_plan(
        self, channel: discord.Thread
    ) -> str | None:
        """Latest non-status Maestro message body (plan source)."""
        me = self.user
        if me is None:
            return None
        try:
            async for msg in channel.history(limit=40):
                if msg.author.id != me.id:
                    continue
                content = msg.content or ""
                if is_status_like_bot_message(content):
                    continue
                body = strip_maestro_header(content)
                if body.strip():
                    return body.strip()
        except discord.HTTPException as e:
            logger.warning("debate plan history failed: %s", e)
        return None

    async def _collect_debate_excerpts(
        self, channel: discord.Thread, *, limit: int = 40
    ) -> str:
        """Recent non-status Discord lines for the brief prompt (not the plan source)."""
        lines: list[str] = []
        try:
            async for msg in channel.history(limit=limit, oldest_first=False):
                content = (msg.content or "").strip()
                if not content:
                    if msg.attachments:
                        names = ", ".join(
                            a.filename or "file" for a in msg.attachments[:5]
                        )
                        content = f"[attachment(s): {names}]"
                    else:
                        continue
                if msg.author.bot and is_status_like_bot_message(content):
                    continue
                body = strip_maestro_header(content) if msg.author.bot else content
                if not body.strip():
                    continue
                who = "Maestro" if msg.author.bot else "Luipy"
                lines.append(f"{who}: {body.strip()[:900]}")
                if len(lines) >= 24:
                    break
        except discord.HTTPException as e:
            logger.warning("debate excerpts fetch failed: %s", e)
        lines.reverse()
        return "\n".join(lines)

    async def _run_debate_loop(
        self,
        *,
        thread_id: int,
        channel: discord.Thread,
        rec: SessionRecord,
        focus: str,
        set_status: Callable[..., Awaitable[bool | None]],
        send_extra: Callable[[str], Awaitable[None]],
        proc_slot: AgentProcSlot,
    ) -> None:
        """Brief (persist Maestro) → ephemeral peer TTL loop → debate-only apply."""
        _ = send_extra  # peer critiques stay internal; primary fixes are silent
        max_rounds = int(self.settings.debate_max_rounds)
        peer_model = (self.settings.debate_cursor_model or "gpt-5.6-sol").strip()
        timeout_s = float(self.settings.debate_timeout_s)
        secrets = self._secret_literals()

        project = self.catalog.get(rec.project_id)
        if project is not None:
            catalog_hint = (
                f"`{rec.project_id}` @ `{project.host}` — "
                f"{(project.summary or '')[:120]}"
            )
        else:
            catalog_hint = f"`{rec.project_id}`"

        primary_model = resolve_cursor_model(
            rec.cursor_model or CURSOR_MODEL_AUTO
        )
        await set_status("**Debate** · drafting English brief…")
        excerpts = await self._collect_debate_excerpts(channel)
        brief_prompt = build_debate_brief_prompt(
            prompts_dir=self.settings.prompts_dir,
            catalog_hint=catalog_hint,
            focus=focus or "",
            excerpts=excerpts,
        )
        workspace = Path(rec.workspace)
        if not workspace.is_dir():
            workspace = self.settings.workspace
        try:
            if primary_model.is_ollama:
                ok, detail = await self._ensure_ollama_for_ca()
                if not ok:
                    await set_status(
                        f"**Debate** · brief aborted · Ollama unavailable: {detail}",
                        reliable=True,
                    )
                    return
            brief_result = await call_cursor_agent_session(
                bin_path=self.settings.cursor_agent_bin,
                workspace=workspace,
                prompt_path=None,
                state_dir=self.settings.state_dir,
                user_request=brief_prompt,
                model=(
                    primary_model.cli_model
                    if primary_model.is_ollama
                    else CURSOR_MODEL_AUTO
                ),
                session_context=None,
                timeout_seconds=min(timeout_s, 300.0),
                resume_chat_id=rec.cursor_chat_id,
                inject_prompt_template=False,
                proc_slot=proc_slot,
                soft_wall=False,
                backend=primary_model.backend,
                agent_local_bin=self.settings.agent_local_bin,
                ollama_base_url=self.settings.ollama_base_url,
                ollama_api_key=self.settings.ollama_api_key,
                cli_mode="ask",
            )
        except AgentCancelled:
            raise
        except Exception:
            logger.exception("debate brief failed thread=%s", thread_id)
            await set_status(
                "**Debate** · brief failed. Try again or ask Maestro for a plan first.",
                reliable=True,
            )
            return

        topic_brief = strip_maestro_header(
            brief_result.discord_text(secret_literals=secrets) or ""
        ).strip()
        plan = extract_plan_from_brief(topic_brief)
        if not debate_brief_is_actionable(plan):
            await set_status(
                "**Debate** · aborted · no actionable plan in the brief. "
                "Ask Maestro for a concrete plan, then `/debate` again.",
                reliable=True,
            )
            return

        constraints = extract_constraints_hint(topic_brief) or extract_constraints_hint(
            plan
        )
        digest = (
            f"Persist thread `{rec.cursor_chat_id[:8]}` · "
            f"catalog `{rec.project_id}` · Maestro-authored English brief."
        )

        templates = self.settings.prompts_dir / "debate-peer"
        tmp: Path | None = None
        prior: list[str] = []
        last_verdict = None
        rounds_used = 0
        apply_chat_id: str | None = None
        try:
            tmp = prepare_debate_workspace(
                state_dir=self.settings.state_dir,
                templates_dir=templates,
                thread_id=thread_id,
            )
            apply_ws = prepare_debate_apply_workspace(tmp)

            for n in range(1, max_rounds + 1):
                rounds_used = n
                await set_status(f"**debate peer {n}/{max_rounds}**…")
                write_debate_round_files(
                    tmp,
                    plan_current=plan,
                    focus=focus,
                    round_n=n,
                    max_rounds=max_rounds,
                    catalog_hint=catalog_hint,
                    operator_constraints=constraints,
                    thread_digest=digest,
                    prior_critiques=prior,
                    secret_literals=secrets,
                    topic_brief=topic_brief,
                )
                peer = await call_cursor_agent_session(
                    bin_path=self.settings.cursor_agent_bin,
                    workspace=tmp,
                    prompt_path=None,
                    state_dir=self.settings.state_dir,
                    user_request=DEBATE_USER_REQUEST,
                    model=peer_model,
                    session_context=DEBATE_SESSION_CONTEXT,
                    timeout_seconds=timeout_s,
                    resume_chat_id=None,
                    inject_prompt_template=False,
                    proc_slot=proc_slot,
                    soft_wall=False,
                    backend="cursor",
                    cli_mode="agent",
                )
                verdict = parse_debate_verdict(peer.stdout or "")
                if verdict is None:
                    logger.warning(
                        "debate peer unparseable thread=%s round=%s exit=%s",
                        thread_id,
                        n,
                        peer.exit_code,
                    )
                    await set_status(
                        format_final_debate_reply(
                            verdict=None,
                            plan_current=plan,
                            rounds_used=rounds_used,
                            max_rounds=max_rounds,
                            secret_literals=secrets,
                        ),
                        reliable=True,
                    )
                    return
                last_verdict = verdict
                if verdict.ok:
                    break
                prior.append(verdict.critique or verdict.maestro_prompt or "(no critique)")
                if n >= max_rounds:
                    break
                # Revise in a chat created for this debate only. Never the persist resume.
                await set_status(
                    f"**debate peer {n}/{max_rounds}** · applying feedback…"
                )
                feedback = (
                    verdict.maestro_prompt
                    or f"Revise the current plan using this critique:\n\n{verdict.critique}"
                )
                if apply_chat_id is None and not primary_model.is_ollama:
                    try:
                        apply_chat_id = await create_cursor_chat(
                            bin_path=self.settings.cursor_agent_bin
                        )
                    except (OSError, RuntimeError, TimeoutError) as e:
                        logger.warning(
                            "debate apply create-chat failed thread=%s: %s",
                            thread_id,
                            e,
                        )
                        apply_chat_id = None
                fix = await call_cursor_agent_session(
                    bin_path=self.settings.cursor_agent_bin,
                    workspace=apply_ws,
                    prompt_path=None,
                    state_dir=self.settings.state_dir,
                    user_request=build_debate_apply_prompt(
                        plan=plan, feedback=feedback
                    ),
                    model=primary_model.cli_model,
                    session_context=None,
                    timeout_seconds=float(self.settings.cursor_agent_timeout),
                    resume_chat_id=apply_chat_id,
                    inject_prompt_template=False,
                    proc_slot=proc_slot,
                    soft_wall=False,
                    backend=primary_model.backend,
                    agent_local_bin=self.settings.agent_local_bin,
                    ollama_base_url=self.settings.ollama_base_url,
                    ollama_api_key=self.settings.ollama_api_key,
                    cli_mode="agent",
                )
                new_plan = strip_maestro_header(fix.stdout or "").strip()
                if new_plan:
                    plan = new_plan

            await set_status(
                format_final_debate_reply(
                    verdict=last_verdict,
                    plan_current=plan,
                    rounds_used=rounds_used,
                    max_rounds=max_rounds,
                    secret_literals=secrets,
                ),
                reliable=True,
            )
        finally:
            cleanup_debate_workspace(tmp)

    def _extract_vema_request_id(self, text: str) -> tuple[str, str]:
        """Strip optional VEMA ledger marker from a queued job. Returns (rid, text)."""
        raw = text or ""
        m = re.match(
            r"^<<<MAESTRO_VEMA_REQUEST_ID:([0-9a-fA-F]+)>>>\s*\n?",
            raw,
        )
        if not m:
            return "", raw
        return m.group(1).strip(), raw[m.end() :]

    def _complete_vema_request(
        self, request_id: str, *, state: str, message: str
    ) -> None:
        rid = (request_id or "").strip()
        if not rid or self.vema_gateway is None:
            return
        try:
            entry = self.vema_gateway.ledger.get(rid)
            self.vema_gateway.ledger.update(
                rid, state=state, message=message
            )
            self.vema_gateway.events.append(
                category="completed" if state == "completed" else "failed",
                owner_id=int(entry.owner_id) if entry is not None else 0,
                request_id=rid,
                message=message,
            )
        except Exception:
            logger.exception("vema ledger complete failed request_id=%s", rid)

    async def _handle_queued_thread_turn(self, thread_id: int, text: str) -> None:
        self._touch_thread_activity(thread_id)
        rec = self.sessions.get_active(thread_id)
        if rec is None:
            return
        channel = self.get_channel(thread_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(thread_id)
            except discord.HTTPException:
                try:
                    self.schedules.remove_for_thread(thread_id)
                except Exception:
                    logger.exception(
                        "schedule cleanup on missing channel failed thread=%s",
                        thread_id,
                    )
                self.sessions.close(thread_id)
                return
        if not isinstance(channel, discord.Thread):
            return

        vema_request_id, text = self._extract_vema_request_id(text)

        debate_focus = parse_debate_job(text)
        is_debate = debate_focus is not None
        doc_note = parse_doc_thread_end_job(text)
        is_doc_end = doc_note is not None
        schedule_job = parse_schedule_job(text)
        schedule_id = schedule_job[0] if schedule_job else None
        if is_doc_end:
            text = build_doc_thread_end_prompt(doc_note or "")
        elif schedule_job is not None:
            text = schedule_job[1]
        self._last_thread_text[thread_id] = text
        if not is_debate:
            self._track_mentioned_issues(thread_id, text)
        file_count = (
            0
            if is_debate or is_doc_end
            else count_attached_files_in_prompt(text)
        )
        if is_debate:
            preview = (debate_focus or "current plan")[:120]
            busy_line = (
                f"**Busy** · debate peer · "
                f"`{self.settings.debate_cursor_model}`…\n> {preview}"
            )
        elif is_doc_end:
            preview = status_preview(text, file_count=0)
            busy_line = (
                f"**Busy** · doc check → thread_end clean:Yes · "
                f"`{rec.cursor_model or CURSOR_MODEL_AUTO}`…\n> {preview}"
            )
        elif schedule_id:
            preview = status_preview(text, file_count=file_count)
            busy_line = (
                f"**Busy** · schedule `{schedule_id}` · "
                f"`{rec.cursor_model or CURSOR_MODEL_AUTO}`…\n> {preview}"
            )
        else:
            preview = status_preview(text, file_count=file_count)
            busy_line = (
                f"**Busy** · running resume · "
                f"`{rec.cursor_model or CURSOR_MODEL_AUTO}`…\n> {preview}"
            )
        stop_view = StopCaView(self, thread_id)
        slot = AgentProcSlot()
        self._thread_slots[thread_id] = slot
        status_msg = await channel.send(busy_line, view=stop_view)
        keep_stop = True

        async def set_status(content: str, *, reliable: bool = False) -> bool:
            view = (
                stop_view
                if keep_stop and not stop_view.is_finished()
                else None
            )

            async def _edit(body: str) -> discord.Message:
                return await status_msg.edit(content=body, view=view)

            async def _send(body: str) -> discord.Message:
                return await channel.send(body)

            result = await deliver_text(
                content,
                edit=_edit,
                send=_send if reliable else None,
                reliable=reliable,
                limit=_DISCORD_MSG_MAX,
            )
            if not result.ok or not reliable:
                return result.ok
            # revisar: refetch catches false delivered=True when spinner remains
            try:
                fresh = await channel.fetch_message(status_msg.id)
            except discord.HTTPException as e:
                logger.warning(
                    "persist status refetch failed thread=%s http=%s",
                    thread_id,
                    getattr(e, "status", None),
                )
                return True
            if not status_looks_stuck(fresh.content):
                return True
            logger.warning(
                "persist status still heartbeat after final edit thread=%s; retry",
                thread_id,
            )
            retry = await deliver_text(
                content,
                edit=_edit,
                send=_send,
                reliable=True,
                limit=_DISCORD_MSG_MAX,
            )
            return retry.ok

        async def send_extra(content: str) -> None:
            async def _send(body: str) -> discord.Message:
                return await channel.send(body)

            await send_text(content, send=_send, limit=_DISCORD_MSG_MAX)

        if is_debate:
            try:
                await self._run_debate_loop(
                    thread_id=thread_id,
                    channel=channel,
                    rec=rec,
                    focus=debate_focus or "",
                    set_status=set_status,
                    send_extra=send_extra,
                    proc_slot=slot,
                )
            except AgentCancelled:
                logger.info("debate stopped thread=%s", thread_id)
            except Exception:
                logger.exception("debate loop failed thread=%s", thread_id)
                try:
                    await set_status("**Debate failed** · see Maestro logs.", reliable=True)
                except Exception:
                    pass
            finally:
                keep_stop = False
                stop_view.stop()
                try:
                    await status_msg.edit(view=None)
                except discord.HTTPException:
                    pass
                if self._thread_slots.get(thread_id) is slot:
                    self._thread_slots.pop(thread_id, None)
            self._complete_vema_request(
                vema_request_id,
                state="completed",
                message="debate turn finished",
            )
            return

        workspace = Path(rec.workspace)
        project = self.catalog.get(rec.project_id)
        user = self.get_user(rec.owner_id) or await self.fetch_user(rec.owner_id)
        if (rec.agent or "cursor").casefold() == "pi":
            try:
                await channel.send(
                    "**`/pi` retired.** Close with `/thread_end`, then `/ca_persist` and "
                    "`/ca_model` → `[Ollama] gemma4` or `[Ollama] qwen`."
                )
            except discord.HTTPException:
                pass
            self._complete_vema_request(
                vema_request_id, state="failed", message="pi thread retired"
            )
            return

        if not hasattr(self, "_rich_done"):
            self._rich_done = set()
        inject = thread_id not in self._rich_done

        # In-thread: harm only (skip session_mode + catalog; project already bound).
        if self.laya.enabled:
            try:
                await status_msg.edit(content=_LAYA_STATUS_CONSULT, view=stop_view)
            except discord.HTTPException:
                pass
            blocked, harm_status, _ = await self._laya_check_harm(
                text, include_session_mode=False
            )
            if blocked:
                try:
                    await status_msg.edit(
                        content=harm_status or _LAYA_HARM_BLOCK, view=None
                    )
                except discord.HTTPException:
                    pass
                keep_stop = False
                stop_view.stop()
                if self._thread_slots.get(thread_id) is slot:
                    self._thread_slots.pop(thread_id, None)
                self._complete_vema_request(
                    vema_request_id, state="failed", message="laya harm block"
                )
                return

        out_dir = thread_outbound_dir(self.settings.state_dir, thread_id)
        doc_end_ok = False
        doc_end_quota = False
        ca_result: CursorAgentResult | None = None
        schedule_cancelled = False
        schedule_timed_out = False
        try:
            ca_result = await self._run_ca_core(
                text=text,
                user=user,
                source="thread-resume",
                set_status=set_status,
                send_extra=send_extra,
                channel=channel,
                resume_chat_id=rec.cursor_chat_id,
                inject_prompt_template=inject,
                persist=True,
                workspace=workspace,
                project=project,
                project_id=rec.project_id,
                proc_slot=slot,
                outbound_dir=out_dir,
                model=(rec.cursor_model or CURSOR_MODEL_AUTO),
            )
            self._rich_done.add(thread_id)
            resolved_model = resolve_cursor_model(
                rec.cursor_model or CURSOR_MODEL_AUTO
            )
            if (
                is_doc_end
                and ca_result is not None
                and not resolved_model.is_ollama
            ):
                decision = classify_token_exhaustion(ca_result)
                if decision.exhausted:
                    doc_end_quota = True
                    logger.error(
                        "doc_and_thread_end quota exhausted thread=%s "
                        "reason=%s",
                        thread_id,
                        decision.reason,
                    )
                    try:
                        await channel.send(
                            "**Doc check aborted** · Cursor out of quota / "
                            "usage. Thread **not** closed. Idle sweep stops."
                        )
                    except discord.HTTPException:
                        pass
            if not doc_end_quota:
                doc_end_ok = True
        except AgentCancelled:
            schedule_cancelled = True
            logger.info("persist resume stopped thread=%s agent=%s", thread_id, rec.agent)
        except TimeoutError as e:
            schedule_timed_out = True
            # Hard kill of agent must not drain the next busy prompt.
            _was_busy, dropped = await self.thread_queues.drop_pending(thread_id)
            logger.warning(
                "persist resume timed out thread=%s agent=%s dropped=%s: %s",
                thread_id,
                rec.agent,
                dropped,
                e,
            )
            view = ResumeFailView(self, thread_id)
            view._last_text = text  # type: ignore[attr-defined]
            if dropped:
                queue_note = (
                    f"Cleared pending queue ×{dropped} — will **not** auto-run "
                    "the next busy."
                )
            else:
                queue_note = "No pending queue — will **not** auto-continue."
            agent_name = (
                "agent-local"
                if resolve_cursor_model(
                    rec.cursor_model or CURSOR_MODEL_AUTO
                ).is_ollama
                else "cursor-agent"
            )
            try:
                await channel.send(
                    f"**Timed out** · {agent_name} stopped after the configured limit.\n"
                    f"`{e}`\n"
                    f"{queue_note}\n"
                    "Choose an option:",
                    view=view,
                )
            except discord.HTTPException:
                logger.warning(
                    "could not send timeout fail view thread=%s", thread_id
                )
        except Exception as e:
            view = ResumeFailView(self, thread_id)
            view._last_text = text  # type: ignore[attr-defined]
            try:
                await channel.send(
                    f"**Resume failed** · `{type(e).__name__}: {e}`\n"
                    "Choose an option:",
                    view=view,
                )
            except discord.HTTPException:
                logger.warning("could not send resume fail view thread=%s", thread_id)
        finally:
            keep_stop = False
            stop_view.stop()
            try:
                await status_msg.edit(view=None)
            except discord.HTTPException as e:
                logger.warning(
                    "persist stop-button clear failed thread=%s http=%s code=%s",
                    thread_id,
                    getattr(e, "status", None),
                    getattr(e, "code", None),
                )
            if self._thread_slots.get(thread_id) is slot:
                self._thread_slots.pop(thread_id, None)

        if schedule_id:
            try:
                guild_id = None
                guild = getattr(channel, "guild", None)
                if guild is not None:
                    guild_id = int(getattr(guild, "id", 0) or 0) or None
                await self._finish_schedule_thread_turn(
                    schedule_id,
                    ca_result=ca_result,
                    cancelled=schedule_cancelled,
                    timed_out=schedule_timed_out,
                    guild_id=guild_id,
                )
            except Exception:
                logger.exception(
                    "schedule finish failed id=%s thread=%s",
                    schedule_id,
                    thread_id,
                )

        if is_doc_end:
            if not hasattr(self, "_doc_end_outcomes"):
                self._doc_end_outcomes = {}
            if doc_end_quota:
                self._doc_end_outcomes[thread_id] = "quota"
                if hasattr(self, "_doc_end_close_labels"):
                    self._doc_end_close_labels.pop(thread_id, None)
            elif doc_end_ok:
                self._doc_end_outcomes[thread_id] = "ok"
            else:
                self._doc_end_outcomes[thread_id] = "failed"
                if hasattr(self, "_doc_end_close_labels"):
                    self._doc_end_close_labels.pop(thread_id, None)

        if is_doc_end and doc_end_ok:
            try:
                await channel.send(
                    "**Doc check done** · closing with `/thread_end` clean:Yes…"
                )
            except discord.HTTPException:
                pass
            close_label = "Session closed (doc + thread_end)"
            if hasattr(self, "_doc_end_close_labels"):
                close_label = self._doc_end_close_labels.pop(
                    thread_id, close_label
                )
            await self.end_persist_thread(
                thread_id,
                notify_channel=None,
                summarize=True,
                post_redmine=False,
                use_llm=True,
                close_label=close_label,
                cancel_queue_worker=False,
            )

        if vema_request_id:
            if schedule_cancelled or schedule_timed_out or ca_result is None:
                self._complete_vema_request(
                    vema_request_id,
                    state="failed",
                    message=(
                        "enqueue turn failed/cancelled"
                        if schedule_cancelled or schedule_timed_out
                        else "enqueue turn finished without result"
                    ),
                )
            else:
                self._complete_vema_request(
                    vema_request_id,
                    state="completed",
                    message=f"enqueue turn exit={getattr(ca_result, 'exit_code', '?')}",
                )

    async def rebind_thread_chat(self, thread_id: int) -> bool:
        rec = self.sessions.get_active(thread_id)
        if rec is None:
            return False
        if (rec.agent or "cursor").casefold() == "pi":
            logger.info("rebind refused for retired pi thread=%s", thread_id)
            return False
        try:
            chat_id = await create_cursor_chat(bin_path=self.settings.cursor_agent_bin)
        except Exception:
            logger.exception("rebind create-chat failed")
            return False
        self.sessions.update_chat_id(thread_id, chat_id)
        if hasattr(self, "_rich_done"):
            self._rich_done.discard(thread_id)
        # Keep Discord title stamp aligned with the new session id.
        old_label = ""
        if rec.thread_name and " · " in rec.thread_name:
            old_label = rec.thread_name.split(" · ", 1)[0].strip()
        entry = self.catalog.get(rec.project_id) if rec.project_id else None
        name = _thread_name(
            rec.project_id,
            rec.host,
            cursor_chat_id=chat_id,
            label=old_label or None,
            thread_host_label=(
                entry.thread_host_label if entry is not None else None
            ),
        )
        rec2 = self.sessions.get_active(thread_id)
        if rec2 is not None:
            rec2.thread_name = name
            self.sessions.upsert(rec2)
        channel = self.get_channel(thread_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(thread_id)
            except (discord.HTTPException, discord.NotFound):
                channel = None
        if isinstance(channel, discord.Thread):
            try:
                await channel.edit(
                    name=name,
                    reason="Maestro rebind agent session stamp",
                )
            except discord.HTTPException:
                logger.warning("could not rename thread after rebind thread=%s", thread_id)
        return True

    async def _collect_thread_transcript(
        self, thread: discord.Thread, *, limit: int = 50
    ) -> str:
        lines: list[str] = []
        try:
            async for msg in thread.history(limit=limit, oldest_first=True):
                content = (msg.content or "").strip()
                if not content and msg.attachments:
                    names = ", ".join(a.filename or "file" for a in msg.attachments[:5])
                    content = f"[attachment(s): {names}]"
                if not content:
                    continue
                # Skip noisy status heartbeats that are only "Busy · …"
                if content.startswith("**Busy**") and "running" in content.casefold():
                    continue
                who = "Maestro" if msg.author.bot else "Luipy"
                lines.append(f"{who}: {content[:800]}")
        except discord.HTTPException as e:
            logger.warning("thread transcript fetch failed: %s", e)
        return "\n".join(lines[-40:])

    def _reference_close_summary(
        self,
        rec: SessionRecord,
        *,
        note: str | None = None,
    ) -> str:
        """Compact close card without an LLM call (Super / LLM fallback)."""
        close_resolved = resolve_cursor_model(rec.cursor_model or CURSOR_MODEL_AUTO)
        stamp = cursor_session_stamp(rec.cursor_chat_id) or "n/a"
        bits = [
            f"Project `{rec.project_id}` on `{rec.host}`.",
            f"Thread: {rec.thread_name or rec.thread_id}.",
            f"Model: `{rec.cursor_model or CURSOR_MODEL_AUTO}` "
            f"({close_resolved.backend}).",
            f"Cursor stamp: `{stamp}`.",
        ]
        last = self._last_thread_text.get(rec.thread_id, "")
        if last.strip():
            bits.append(f"Last operator turn: {last.strip()[:400]}")
        if note:
            bits.append(note)
        return "\n".join(f"- {b}" for b in bits)

    async def _summarize_persist_session(
        self,
        rec: SessionRecord,
        thread: discord.Thread | None,
    ) -> str:
        transcript = ""
        if thread is not None:
            transcript = await self._collect_thread_transcript(thread)
        workspace = Path(rec.workspace)
        if not workspace.is_dir():
            workspace = self.settings.workspace
        prompt_parts = [
            _CLOSE_SUMMARY_PROMPT,
            "",
            f"Thread name: {rec.thread_name or '(none)'}",
            f"Project: {rec.project_id} · host: {rec.host}",
        ]
        if transcript.strip():
            prompt_parts.extend(["", "### Thread transcript", "", transcript.strip()])
        else:
            last = self._last_thread_text.get(rec.thread_id, "")
            if last.strip():
                prompt_parts.extend(["", "### Last operator turn", "", last.strip()[:2000]])
        close_resolved = resolve_cursor_model(rec.cursor_model or CURSOR_MODEL_AUTO)
        try:
            if close_resolved.is_ollama:
                ok, detail = await self._ensure_ollama_for_ca()
                if not ok:
                    raise RuntimeError(detail)
            result = await call_cursor_agent_session(
                bin_path=self.settings.cursor_agent_bin,
                workspace=workspace,
                prompt_path=None,
                state_dir=self.settings.state_dir,
                user_request="\n".join(prompt_parts),
                model=(
                    close_resolved.cli_model
                    if close_resolved.is_ollama
                    else CURSOR_MODEL_AUTO
                ),
                timeout_seconds=_CLOSE_SUMMARY_TIMEOUT,
                resume_chat_id=rec.cursor_chat_id,
                inject_prompt_template=False,
                backend=close_resolved.backend,
                agent_local_bin=self.settings.agent_local_bin,
                ollama_base_url=self.settings.ollama_base_url,
                ollama_api_key=self.settings.ollama_api_key,
                cli_mode="agent",
            )
            parent = self.get_channel(rec.parent_channel_id)
            if not close_resolved.is_ollama:
                await self._maybe_alert_token_exhausted(
                    result,
                    guild_id=self._guild_id_from_channel(parent) if parent else None,
                )
            body = result.discord_text(secret_literals=self._secret_literals()).strip()
            if body:
                return body[:1800]
        except Exception:
            logger.exception(
                "close summary agent failed thread=%s backend=%s",
                rec.thread_id,
                close_resolved.backend,
            )
        note = (
            "Could not LLM-summarize; see thread history before deletion."
            if transcript
            else "No transcript collected before delete."
        )
        return self._reference_close_summary(rec, note=note)
    async def _post_close_summary(
        self,
        rec: SessionRecord,
        summary: str,
        *,
        close_label: str = "Session closed",
    ) -> None:
        parent = self.get_channel(rec.parent_channel_id)
        if parent is None:
            try:
                parent = await self.fetch_channel(rec.parent_channel_id)
            except discord.HTTPException:
                parent = None
        if parent is None:
            logger.warning(
                "close summary: parent channel %s missing", rec.parent_channel_id
            )
            return
        label = rec.thread_name or f"{rec.project_id} · {rec.host}"
        header = (close_label or "Session closed").strip() or "Session closed"
        text = sanitize_for_discord(
            f"**{header}** · `{label}`\n{summary}",
            secret_literals=self._secret_literals(),
        )
        for chunk in chunk_discord(text, limit=_DISCORD_MSG_MAX):
            try:
                await parent.send(chunk)
            except discord.HTTPException as e:
                logger.warning("close summary post failed: %s", e)
                break

    async def _post_redmine_close_notes(
        self,
        rec: SessionRecord,
        *,
        summary: str,
    ) -> str:
        """Post one MaestroBot close note; return a short Discord footnote (or empty)."""
        cfg = self._redmine_config()
        if not cfg.configured:
            return ""
        targets = self._close_note_issue_ids(rec, session_summary=summary)
        if not targets:
            return ""
        results = await post_session_close_notes(
            cfg=cfg,
            issue_ids=targets,
            project_id=rec.project_id,
            host=rec.host,
            thread_name=rec.thread_name or "",
            cursor_chat_id=rec.cursor_chat_id or "",
            discord_summary=summary,
        )
        if not results:
            return ""
        ok = [iid for iid, err in results if err is None]
        bad = [(iid, err) for iid, err in results if err is not None]
        bits: list[str] = []
        if ok:
            links = ", ".join(f"[#{i}]({cfg.url}/issues/{i})" for i in ok)
            bits.append(f"Redmine close note → {links}")
        if bad:
            bits.append(
                "Redmine note failed for "
                + ", ".join(f"#{i}" for i, _ in bad)
            )
        return " · ".join(bits)

    async def end_persist_thread(
        self,
        thread_id: int,
        *,
        notify_channel: discord.abc.Messageable | None = None,
        summarize: bool = True,
        post_redmine: bool = True,
        use_llm: bool = True,
        close_label: str = "Session closed",
        cancel_queue_worker: bool = True,
    ) -> None:
        rec = self.sessions.get_active(thread_id) or self.sessions.get(thread_id)
        channel = self.get_channel(thread_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(thread_id)
            except discord.HTTPException:
                channel = None
        thread = channel if isinstance(channel, discord.Thread) else None

        if summarize and rec is not None and rec.status == "active":
            try:
                if use_llm:
                    summary = await self._summarize_persist_session(rec, thread)
                else:
                    summary = self._reference_close_summary(rec)
                _, discord_summary = split_close_summary(summary)
                rm_note = ""
                if post_redmine:
                    try:
                        rm_note = await self._post_redmine_close_notes(
                            rec, summary=summary
                        )
                    except Exception:
                        logger.exception(
                            "redmine close notes failed thread=%s", thread_id
                        )
                if rm_note:
                    discord_summary = f"{discord_summary}\n- {rm_note}"
                await self._post_close_summary(
                    rec, discord_summary, close_label=close_label
                )
            except Exception:
                logger.exception("close summary failed thread=%s", thread_id)

        self.thread_queues.clear(
            thread_id, cancel_worker=cancel_queue_worker
        )
        self._thread_slots.pop(thread_id, None)
        try:
            removed = self.schedules.remove_for_thread(thread_id)
            for r in removed:
                self.schedules.append_run(
                    schedule_id=r.id,
                    trigger="thread_end",
                    outcome="deleted",
                    detail="thread_end cleanup; no reopen",
                )
            if removed:
                logger.info(
                    "schedules removed on thread_end thread=%s n=%s ids=%s",
                    thread_id,
                    len(removed),
                    ",".join(x.id for x in removed),
                )
        except Exception:
            logger.exception("schedule thread_end cleanup failed thread=%s", thread_id)
        self.sessions.close(thread_id)
        purge_thread_attachments(self.settings.state_dir, thread_id)
        purge_thread_outbound(self.settings.state_dir, thread_id)
        if hasattr(self, "_rich_done"):
            self._rich_done.discard(thread_id)
        self._last_thread_text.pop(thread_id, None)

        if thread is not None:
            try:
                await thread.delete(reason="Maestro /thread_end")
                return
            except discord.HTTPException as e:
                logger.warning("thread delete failed: %s", e)
                try:
                    await thread.edit(archived=True, locked=True)
                except discord.HTTPException:
                    pass
        if notify_channel is not None:
            try:
                await notify_channel.send("Session closed (thread already gone).")
            except discord.HTTPException:
                pass

    async def stop_oneshot_run(self, run_id: int) -> str:
        """Stop one in-flight home-channel `/ca` (slash or NL) by run id."""
        slot = self._oneshot_slots.get(run_id)
        if slot is None:
            return (
                "**Idle** · no in-flight one-shot `/ca` for this status "
                "(persist threads use `/stop_ca` / their own Stop)."
            )
        killed = slot.request_cancel()
        if not killed and slot.cancelled:
            killed = True
        logger.info("stop_oneshot run_id=%s killed=%s", run_id, killed)
        if killed:
            return "**Stopped** · one-shot `/ca` · killed in-flight run."
        return "**Stopped** · one-shot `/ca` · cancel requested (starting or already done)."

    async def stop_persist_run(
        self, thread_id: int, *, clear_queue: bool = True
    ) -> str:
        """Stop the in-flight resume for one persist thread only.

        clear_queue=True (Stop / `/stop_ca`): also drop pending FIFO items.
        clear_queue=False (Run next): keep pending so the next item starts.
        Does not touch other threads or root-channel one-shot `/ca`.
        Keeps the Discord thread and Cursor chat.
        """
        rec = self.sessions.get_active(thread_id)
        if rec is None:
            return "No active Maestro persist session for this thread."

        dropped = 0
        if clear_queue:
            was_busy, dropped = await self.thread_queues.drop_pending(thread_id)
        else:
            was_busy = self.thread_queues.is_busy(thread_id)
        pending_left = self.thread_queues.queue_len(thread_id)
        slot = self._thread_slots.get(thread_id)
        killed = False
        if slot is not None:
            killed = slot.request_cancel()
            if not killed and slot.cancelled:
                # Cancelled before subprocess spawn; handler will raise AgentCancelled.
                killed = was_busy

        if not was_busy and dropped == 0 and not killed:
            return (
                "**Idle** · nothing to stop in this thread "
                "(other threads / root `/ca` are never affected)."
            )

        if clear_queue:
            bits = ["**Stopped** · this thread only"]
            if killed or was_busy:
                bits.append("killed in-flight resume")
            if dropped:
                bits.append(f"dropped queue ×{dropped}")
            bits.append("Cursor chat kept · send a new prompt when ready")
        else:
            bits = ["**Run next** · this thread only"]
            if killed or was_busy:
                bits.append("killed in-flight resume")
            if pending_left:
                bits.append(f"queue kept · {pending_left} pending → next starts")
            else:
                bits.append("queue empty · idle after stop")
            bits.append("Cursor chat kept")
        logger.info(
            "stop_ca thread=%s clear_queue=%s busy=%s killed=%s dropped=%s pending=%s",
            thread_id,
            clear_queue,
            was_busy,
            killed,
            dropped,
            pending_left,
        )
        return " · ".join(bits) + "."

    async def cancel_queued_job(self, thread_id: int, job_id: str) -> str:
        """Remove one pending FIFO item by id (does not stop the in-flight run)."""
        rec = self.sessions.get_active(thread_id)
        if rec is None:
            return "No active Maestro persist session for this thread."
        removed, remaining = await self.thread_queues.remove_job(
            thread_id, job_id
        )
        logger.info(
            "cancel_queued thread=%s job=%s removed=%s remaining=%s",
            thread_id,
            job_id,
            removed,
            remaining,
        )
        if removed:
            return (
                f"**Cancelled** · removed from queue · "
                f"{remaining} pending left."
            )
        return (
            "**Gone** · that job is not in the queue "
            "(already running or already cancelled)."
        )

    async def _run_stop_ca(self, interaction: discord.Interaction) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        ch = interaction.channel
        if not isinstance(ch, discord.Thread):
            await interaction.response.send_message(
                "`/stop_ca` only works **inside** a Maestro persist thread "
                "(does not stop root `/ca` or other threads).",
                ephemeral=True,
            )
            return
        msg = await self.stop_persist_run(ch.id, clear_queue=True)
        await interaction.response.send_message(msg)
        # stop counts as activity; on_idle also touches after kill.
        self._touch_thread_activity(ch.id)

    async def _run_thread_end(
        self,
        interaction: discord.Interaction,
        *,
        clean: object | None = None,
    ) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        ch = interaction.channel
        if not isinstance(ch, discord.Thread):
            await interaction.response.send_message(
                "`/thread_end` only works **inside** a Maestro persist thread.",
                ephemeral=True,
            )
            return
        rec = self.sessions.get_active(ch.id)
        if rec is None:
            await interaction.response.send_message(
                "No active Maestro session for this thread.",
                ephemeral=True,
            )
            return
        mode = normalize_thread_end_clean(clean)
        if mode == _THREAD_END_CLEAN_ULTRA:
            ack = "Ending session · silent close · deleting thread…"
        elif mode == _THREAD_END_CLEAN_SUPER:
            ack = (
                "Ending session · reference note to parent channel · "
                "no LLM · no Redmine · deleting thread…"
            )
        elif mode == _THREAD_END_CLEAN_YES:
            ack = (
                "Ending session · summarizing to parent channel · "
                "no Redmine close note · deleting thread…"
            )
        else:
            ack = (
                "Ending session · summarizing to parent channel · deleting thread…"
            )
        await interaction.response.send_message(ack)
        await self.end_persist_thread(
            ch.id,
            notify_channel=None,
            summarize=mode != _THREAD_END_CLEAN_ULTRA,
            post_redmine=mode == _THREAD_END_CLEAN_NO,
            use_llm=mode in {_THREAD_END_CLEAN_NO, _THREAD_END_CLEAN_YES},
        )

    async def _run_doc_and_thread_end(
        self,
        interaction: discord.Interaction,
        *,
        note: str = "",
    ) -> None:
        if not self._is_allowed(interaction.user.id):
            await interaction.response.send_message(_DENY, ephemeral=True)
            return
        ch = interaction.channel
        if not isinstance(ch, discord.Thread):
            await interaction.response.send_message(
                "`/doc_and_thread_end` only works **inside** a Maestro "
                "persist thread.",
                ephemeral=True,
            )
            return
        rec = self.sessions.get_active(ch.id)
        if rec is None:
            await interaction.response.send_message(
                "No active Maestro session for this thread.",
                ephemeral=True,
            )
            return
        try:
            await interaction.response.defer(ephemeral=False, thinking=False)
        except discord.HTTPException as e:
            if is_unknown_interaction_error(e):
                return
            raise
        self._touch_thread_activity(ch.id)
        job = encode_doc_thread_end_job(note or "")
        status, pos, job_id = await self.thread_queues.enqueue(ch.id, job)
        if status == "started":
            await self._edit_interaction(
                interaction,
                "**Doc + thread_end** · started · doc check, then "
                "`/thread_end` clean:Yes",
            )
            return
        if status == "queued":
            view = (
                QueuedJobView(self, ch.id, job_id) if job_id else None
            )
            await self._edit_interaction(
                interaction,
                f"**Doc + thread_end** · queued (#{pos}). "
                "Runs after the current turn, then closes clean:Yes. "
                "**Cancel** removes only this item.",
                view=view,
            )
            return
        await self._edit_interaction(
            interaction,
            f"**Queue full** (max {_QUEUE_MAX}). Wait, `/stop_ca`, or "
            "`/thread_end`.",
        )

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot:
            return
        if not self._is_allowed(message.author.id):
            return

        # Persist thread follow-ups: leading @Maestro required (human chat otherwise)
        if isinstance(message.channel, discord.Thread):
            rec = self.sessions.get_active(message.channel.id)
            if rec is not None:
                me = self.user
                raw = message.content or ""
                if me is None or not starts_with_bot_mention(raw, me.id):
                    # Human-only chat still counts as activity for idle sweep.
                    self._touch_thread_activity(message.channel.id)
                    return
                text = strip_bot_mention(raw, me.id)
                files = list_allowed_attachments(message)
                has_ref = (
                    message.reference is not None
                    and message.reference.message_id is not None
                )
                if not text and not files and not has_ref:
                    self._touch_thread_activity(message.channel.id)
                    return
                dest = thread_attachments_dir(
                    self.settings.state_dir, message.channel.id
                )
                attach_errors: list[str] = []
                if files:
                    text, img_errors, _n = await self._prepare_message_text(
                        message, text, dest=dest
                    )
                    attach_errors.extend(img_errors)
                text, ref_errors = await _enrich_text_with_discord_reply(
                    message, text, dest=dest
                )
                attach_errors.extend(ref_errors)
                for err in attach_errors:
                    try:
                        await message.reply(
                            f"**Attachment** · {err}", mention_author=False
                        )
                    except discord.HTTPException:
                        pass
                if not text.strip():
                    self._touch_thread_activity(message.channel.id)
                    return
                self._track_mentioned_issues(message.channel.id, text)
                self._touch_thread_activity(message.channel.id)
                # Debate is slash-only (`/debate`). NL never enqueues a debate job.
                status, pos, job_id = await self.thread_queues.enqueue(
                    message.channel.id, text
                )
                if status == "started":
                    return
                if status == "queued":
                    view = (
                        QueuedJobView(self, message.channel.id, job_id)
                        if job_id
                        else None
                    )
                    try:
                        await message.reply(
                            f"**Busy** · queued (#{pos}). "
                            "Will run after the current resume. "
                            "**Cancel** removes only this item.",
                            mention_author=False,
                            view=view,
                        )
                    except discord.HTTPException:
                        pass
                    return
                try:
                    await message.reply(
                        f"**Queue full** (max {_QUEUE_MAX}). Wait, `/stop_ca`, or `/thread_end`.",
                        mention_author=False,
                    )
                except discord.HTTPException:
                    pass
                self._touch_thread_activity(message.channel.id)
                return

        addressed, via = _message_addresses_bot(self, message)
        if not addressed:
            return

        if not self.settings.nl_commands:
            return

        guild_id = message.guild.id if message.guild is not None else None
        if not self.settings.is_listen_guild(guild_id):
            return

        await self._handle_nl_message(message, via)

    async def _handle_nl_message(self, message: discord.Message, via: str) -> None:
        me = self.user
        raw = message.content or ""
        user_text = strip_bot_mention(raw, me.id) if me else raw.strip()
        n_files = len(list_allowed_attachments(message))
        if not user_text.strip() and n_files:
            user_text = "Review the attached file(s)."
        # Fast-prefix routes need the bare operator text (not the reply block).
        fast = try_fast_route(user_text)
        # Inject cited message for Laya + router + agent (wake is still @mention only).
        enriched_text, _ref_errs = await _enrich_text_with_discord_reply(
            message, user_text, dest=None
        )
        chat_log.info(
            "nl input via=%s user=%s text_len=%s files=%s reply=%s",
            via,
            message.author.id,
            len(enriched_text),
            n_files,
            _REF_BLOCK_MARKER in enriched_text,
        )

        status_msg: discord.Message | None = None
        try:
            status_msg = await message.reply(_NL_STATUS_ROUTING, mention_author=False)
        except discord.HTTPException as e:
            logger.warning("nl status reply failed: %s", e)

        # ping/help/… skip Laya. ca/ca_persist fast-prefix → harm only.
        # Else NL: Laya harm + session_mode first; fail-open → Cursor router.
        laya_inv: NLInvoke | None = None
        needs_laya = self.laya.enabled and (
            fast is None or fast.command in {"ca", "ca_persist"}
        )
        if needs_laya:
            await _nl_edit_or_reply(message, status_msg, _LAYA_STATUS_CONSULT)
            include_mode = fast is None
            blocked, laya_status, laya_inv = await self._laya_check_harm(
                enriched_text, include_session_mode=include_mode
            )
            if blocked:
                await _nl_edit_or_reply(
                    message, status_msg, laya_status or _LAYA_HARM_BLOCK
                )
                return
            if laya_status:
                await _nl_edit_or_reply(message, status_msg, laya_status)

        if laya_inv is not None:
            inv = laya_inv
            await _nl_edit_or_reply(
                message,
                status_msg,
                f"Running **`/{inv.command}`** · `{self.settings.local_host}`…",
            )
            await self._run_nl_invoke(message, inv, status_message=status_msg)
            return

        if fast is not None:
            inv = fast
            label = (
                f"Running **`/{inv.command}`** · `{self.settings.local_host}`…"
                if inv.command in {"ca", "ca_persist"}
                else f"Running **`/{inv.command}`**…"
            )
            await _nl_edit_or_reply(message, status_msg, label)
            await self._run_nl_invoke(message, inv, status_message=status_msg)
            return

        async def set_route_status(content: str) -> None:
            await _nl_edit_or_reply(message, status_msg, content)

        route_beat = StatusHeartbeat(
            set_route_status,
            headline="**Maestro** · natural language",
            detail="Routing with cursor-agent",
            interval_seconds=_HEARTBEAT_INTERVAL,
            channel=message.channel,
        )
        await route_beat.start()
        try:
            route_run = await run_nl_router_cursor(
                bin_path=self.settings.cursor_agent_bin,
                workspace=self.settings.repo_root,
                prompts_dir=self.settings.prompts_dir,
                state_dir=self.settings.state_dir,
                user_text=enriched_text,
                via=via,
                timeout_seconds=self.settings.nl_router_timeout,
                model=CURSOR_MODEL_AUTO,
            )
            outcome = route_run.outcome
            if route_run.agent_result is not None:
                await self._maybe_alert_token_exhausted(
                    route_run.agent_result,
                    guild_id=message.guild.id if message.guild else None,
                )
        except TimeoutError as e:
            logger.warning("nl router timeout: %s", e)
            outcome = fallback_ca(enriched_text)
            await route_beat.stop()
            await _nl_edit_or_reply(
                message,
                status_msg,
                "Router timed out · falling back to **`/ca_persist`**…",
            )
        except Exception:
            logger.exception("nl router failed")
            outcome = fallback_ca(enriched_text)
            await route_beat.stop()
            await _nl_edit_or_reply(
                message,
                status_msg,
                "Router error · falling back to **`/ca_persist`**…",
            )
        else:
            await route_beat.stop()

        if isinstance(outcome, NLParseError):
            chat_log.info("nl parse error detail=%s → fallback ca", outcome.detail)
            inv = fallback_ca(enriched_text)
            await _nl_edit_or_reply(
                message,
                status_msg,
                "Could not parse router output · falling back to **`/ca_persist`**…",
            )
        else:
            inv = outcome
            if inv.command == "ca":
                await _nl_edit_or_reply(
                    message,
                    status_msg,
                    f"Running **`/ca`** · `{self.settings.local_host}`…",
                )
            elif inv.command == "ca_persist":
                await _nl_edit_or_reply(
                    message,
                    status_msg,
                    f"Running **`/ca_persist`** · `{self.settings.local_host}`…",
                )
            elif inv.command == "ping":
                await _nl_edit_or_reply(message, status_msg, "Running **`/ping`**…")
            elif inv.command == "ca_usage":
                await _nl_edit_or_reply(
                    message, status_msg, "Running **`/ca_usage`**…"
                )
            elif inv.command == "help":
                await _nl_edit_or_reply(message, status_msg, "Running **`/help`**…")
            elif inv.command == "list_projects":
                await _nl_edit_or_reply(
                    message, status_msg, "Running **`/list_projects`**…"
                )
            elif inv.command == "list_skills":
                await _nl_edit_or_reply(
                    message, status_msg, "Running **`/list_skills`**…"
                )
            elif inv.command == "restart_maestro":
                await _nl_edit_or_reply(
                    message, status_msg, "Running **`/restart_maestro`**…"
                )
            elif inv.command == "schedule_add":
                await _nl_edit_or_reply(
                    message, status_msg, "Running **schedule_add**…"
                )
            elif inv.command == "schedule_list":
                await _nl_edit_or_reply(
                    message, status_msg, "Running **schedule_list**…"
                )
            elif inv.command == "schedule_remove":
                await _nl_edit_or_reply(
                    message, status_msg, "Running **schedule_remove**…"
                )

        await self._run_nl_invoke(message, inv, status_message=status_msg)

    async def _run_nl_invoke(
        self,
        message: discord.Message,
        inv: NLInvoke,
        *,
        status_message: discord.Message | None,
    ) -> None:
        cmd = inv.command
        args = inv.args
        chat_log.info("nl dispatch command=%s", cmd)

        if cmd == "ping":
            latency_ms = round(self.latency * 1000)
            await _nl_edit_or_reply(
                message, status_message, f"Pong · `{latency_ms} ms`"
            )
            return
        if cmd == "ca_usage":
            body = await self._ca_usage_body()
            await _nl_edit_or_reply(message, status_message, body)
            return
        if cmd == "help":
            await _reply_chunked(
                message,
                _HELP + self._restart_pending_note(),
                edit_first=status_message,
            )
            return
        if cmd == "restart_maestro":
            if not self._is_luipy(message.author.id):
                await _nl_edit_or_reply(message, status_message, _DENY_RESTART)
                return
            force = bool(args.get("force"))
            decision = operator_restart(
                state_dir=self.settings.state_dir,
                force=force,
                busy_threads=self.thread_queues.busy_count(),
            )
            logger.info(
                "nl restart_maestro force=%s action=%s",
                force,
                decision.action,
            )
            await _nl_edit_or_reply(message, status_message, decision.detail)
            return
        if cmd == "list_projects":
            host = str(args.get("host") or "all").strip() or "all"
            body = format_list_projects(self.catalog, host_filter=host)
            await _reply_chunked(message, body, edit_first=status_message)
            return
        if cmd == "list_skills":
            group = str(args.get("group") or "all").strip() or "all"
            skills_dir = self.settings.repo_root / ".cursor" / "skills"
            body = format_list_skills(skills_dir, group=group)
            await _reply_chunked(message, body, edit_first=status_message)
            return
        if cmd == "schedule_list":
            rows = self.schedules.list()
            if not rows:
                await _nl_edit_or_reply(
                    message, status_message, "No schedules registered."
                )
                return
            lines = [self._format_schedule_line(r) for r in rows[:40]]
            await _nl_edit_or_reply(
                message,
                status_message,
                "```\n" + "\n".join(lines) + "\n```",
            )
            return
        if cmd == "schedule_remove":
            sid = str(args.get("id") or "").strip()
            rec = self.schedules.remove(sid)
            if rec is None:
                await _nl_edit_or_reply(
                    message, status_message, f"Unknown schedule `{sid}`."
                )
                return
            self.schedules.append_run(
                schedule_id=rec.id,
                trigger="manual",
                outcome="deleted",
                detail="nl remove",
            )
            await _nl_edit_or_reply(
                message, status_message, f"**Removed** schedule `{rec.id}`."
            )
            return
        if cmd == "schedule_add":
            guild_raw = args.get("guild_id")
            guild_id: int | None = None
            if guild_raw is not None and str(guild_raw).strip():
                try:
                    guild_id = int(guild_raw)
                except (TypeError, ValueError):
                    await _nl_edit_or_reply(
                        message,
                        status_message,
                        f"**schedule_add failed** · bad guild_id `{guild_raw}`",
                    )
                    return
            source_gid = getattr(message.guild, "id", None) if message.guild else None
            if source_gid is None:
                # Persist thread: map parent home channel → guild.
                ch = message.channel
                parent = getattr(ch, "parent_id", None) or getattr(
                    getattr(ch, "parent", None), "id", None
                )
                source_gid = self.settings.guild_id_for_home_channel(parent)
            gid = resolve_discord_post_guild_id(
                explicit=guild_id,
                source_guild_id=source_gid,
                allowed_guild_ids=frozenset(self.settings.guild_ids),
            )
            try:
                rec = create_schedule(
                    self.schedules,
                    name=str(args.get("name") or ""),
                    how=str(args.get("how") or ""),
                    action_kind=str(args.get("action") or ""),
                    text=str(args.get("text") or ""),
                    thread_id=str(args.get("thread_id") or ""),
                    issue_id=(
                        int(args["issue_id"])
                        if args.get("issue_id") is not None
                        else None
                    ),
                    script=str(args.get("script") or ""),
                    guild_id=gid,
                    max_runs=(
                        int(args["max_runs"])
                        if args.get("max_runs") is not None
                        else None
                    ),
                    after=str(args.get("after") or ""),
                    created_by=int(message.author.id),
                    repo_root=self.settings.repo_root,
                    min_interval_seconds=self.settings.schedules_min_interval_seconds,
                    allowed_guild_ids=frozenset(self.settings.guild_ids),
                )
            except Exception as e:
                await _nl_edit_or_reply(
                    message,
                    status_message,
                    f"**schedule_add failed** · `{type(e).__name__}: {e}`",
                )
                return
            guild_note = ""
            if rec.action.get("guild_id"):
                guild_note = f" · guild `{rec.action.get('guild_id')}`"
            await _nl_edit_or_reply(
                message,
                status_message,
                f"**Scheduled** `{rec.id}` · `{rec.how}` · "
                f"`{rec.action.get('kind')}` · next `{rec.next_run_at}`{guild_note}",
            )
            return
        if cmd == "ca_persist":
            text = str(args.get("text") or "").strip()
            model_arg = args.get("model")
            model_req = (
                str(model_arg).strip()
                if isinstance(model_arg, str) and model_arg.strip()
                else None
            )
            # Smart Session Resolver on NL only. Explicit /ca_persist slash bypasses.
            ss_mode = (self.settings.smart_session_mode or "off").casefold()
            if ss_mode in {"shadow", "active"} and text:
                handled = await self._nl_smart_session_route(
                    message=message,
                    text=text,
                    status_message=status_message,
                    model_req=model_req,
                    mode=ss_mode,
                )
                if handled:
                    return
            if status_message is None:
                status_message = await message.reply(
                    "Creating persist session…", mention_author=False
                )
            else:
                await _nl_edit_or_reply(
                    message, status_message, "Creating Cursor chat + Discord thread…"
                )
            try:
                await self._start_persist_session(
                    user=message.author,
                    text=text,
                    notify_message=status_message,
                    source="nl-persist",
                    source_message=message,
                    guild_id=getattr(message.guild, "id", None),
                    cursor_model=model_req,
                )
            except Exception as e:
                logger.exception("nl ca_persist failed")
                await _nl_edit_or_reply(
                    message,
                    status_message,
                    f"**ca_persist failed**\n{type(e).__name__}: {e}",
                )
            return
        if cmd == "ca":
            text = str(args.get("text") or "").strip()
            dest = oneshot_attachments_dir(self.settings.state_dir, message.id)
            attach_errors: list[str] = []
            if list_allowed_attachments(message):
                text, img_errors, _n = await self._prepare_message_text(
                    message, text, dest=dest
                )
                attach_errors.extend(img_errors)
            text, ref_errors = await _enrich_text_with_discord_reply(
                message, text, dest=dest
            )
            attach_errors.extend(ref_errors)
            for err in attach_errors:
                try:
                    await message.channel.send(f"**Attachment** · {err}")
                except discord.HTTPException:
                    pass

            run_id = message.id
            slot = AgentProcSlot()
            self._oneshot_slots[run_id] = slot
            stop_view = StopCaView(self, run_id, kind="oneshot")
            keep_stop = True
            status_ref = status_message

            async def set_status(content: str, *, reliable: bool = False) -> bool:
                nonlocal status_ref
                view = (
                    stop_view
                    if keep_stop and not stop_view.is_finished()
                    else None
                )
                if not reliable:
                    status_ref = await _nl_edit_or_reply(
                        message, status_ref, content, view=view
                    )
                    return status_ref is not None

                async def _edit(body: str) -> discord.Message:
                    assert status_ref is not None
                    return await status_ref.edit(content=body, view=view)

                async def _send(body: str) -> discord.Message:
                    return await message.reply(body, mention_author=False)

                result = await deliver_text(
                    content,
                    edit=_edit if status_ref is not None else None,
                    send=_send,
                    reliable=True,
                    limit=_DISCORD_MSG_MAX,
                )
                return result.ok

            async def send_extra(content: str) -> None:
                try:
                    await message.channel.send(content[:_DISCORD_MSG_MAX])
                except discord.HTTPException as e:
                    logger.warning("nl ca extra send failed: %s", e)

            try:
                await self._run_ca_core(
                    text=text,
                    user=message.author,
                    source="nl",
                    set_status=set_status,
                    send_extra=send_extra,
                    channel=message.channel,
                    proc_slot=slot,
                    outbound_dir=oneshot_outbound_dir(
                        self.settings.state_dir, message.id
                    ),
                    model=CURSOR_MODEL_AUTO,
                )
            finally:
                keep_stop = False
                stop_view.stop()
                if status_ref is not None:
                    try:
                        await status_ref.edit(view=None)
                    except discord.HTTPException:
                        pass
                if self._oneshot_slots.get(run_id) is slot:
                    self._oneshot_slots.pop(run_id, None)
            return

        await _nl_edit_or_reply(
            message, status_message, f"Unknown routed command `{cmd}`."
        )

    async def _attachment_cleanup_loop(self) -> None:
        while True:
            try:
                removed = purge_expired_attachments(self.settings.state_dir)
                if removed:
                    logger.info("attachment TTL cleanup removed %s path(s)", removed)
            except Exception:
                logger.exception("attachment TTL cleanup failed")
            await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)

    async def _vema_resume_or_queue(
        self,
        *,
        owner_id: int,
        thread_id: int,
        prompt: str,
        request_id: str = "",
    ) -> LifecycleResult:
        """Resume/queue into an existing Discord-backed persist thread."""
        rec = self.sessions.get_active(thread_id)
        if rec is None:
            return LifecycleResult(
                ok=False, state="failed", message="Session not active"
            )
        if int(rec.owner_id) != int(owner_id):
            return LifecycleResult(
                ok=False, state="failed", message="Session not authorized"
            )
        text = (prompt or "").strip()
        if not text:
            return LifecycleResult(
                ok=False, state="failed", message="Empty prompt"
            )
        # Continuity marker in-thread (best-effort).
        channel = self.get_channel(thread_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(thread_id)
            except discord.HTTPException:
                channel = None
        if isinstance(channel, discord.Thread):
            try:
                await channel.send(
                    f"**VEMA** · queued/resume from gateway…\n> {text[:200]}"
                )
            except discord.HTTPException as e:
                logger.warning("vema thread notify failed: %s", e)
        # Same external-route annotation as Discord Smart Session resume.
        # Embed request_id so the queue worker can mark the VEMA ledger completed.
        # Provenance marker is gateway-authored only — strip forged SOURCE lines from prompt text.
        rid = (request_id or "").strip()
        prefix = f"<<<MAESTRO_VEMA_REQUEST_ID:{rid}>>>\n" if rid else ""
        body = "\n".join(
            ln
            for ln in str(text or "").splitlines()
            if not ln.strip().upper().startswith("SOURCE:")
            and not ln.strip().lower().startswith("[source:")
        )
        job = prefix + annotate_external_route(f"[source:vema]\n{body}")
        status, pos, job_id = await self.thread_queues.enqueue(thread_id, job)
        ref = opaque_session_ref(rec)
        if status == "full":
            return LifecycleResult(
                ok=False,
                state="failed",
                message="Thread queue full",
                thread_id=thread_id,
                session_ref=ref,
            )
        state = "running" if status == "started" else "queued"
        return LifecycleResult(
            ok=True,
            state=state,
            message=f"enqueue:{status}",
            thread_id=thread_id,
            session_ref=ref,
            meta={"queue_position": pos, "job_id": job_id, "enqueue": status},
        )

    async def _vema_create_persist(
        self,
        *,
        owner_id: int,
        prompt: str,
        project_id: str = "",
        request_id: str = "",
    ) -> LifecycleResult:
        _ = request_id  # first-turn completion tracked via thread resume jobs
        text = (prompt or "").strip()
        if not text:
            return LifecycleResult(
                ok=False, state="failed", message="Empty prompt"
            )
        if project_id:
            text = f"[project:{project_id}] {text}"
        try:
            user = await self.fetch_user(int(owner_id))
        except discord.HTTPException as e:
            return LifecycleResult(
                ok=False,
                state="failed",
                message=f"Cannot fetch operator user: {type(e).__name__}: {e}",
            )
        guild_id = self.settings.guild_id or None
        try:
            home = await self._get_thread_home_channel(guild_id)
        except RuntimeError as e:
            return LifecycleResult(ok=False, state="failed", message=str(e))
        try:
            notify = await home.send(
                f"**VEMA → ca_persist** · opening for {user.mention}…"
            )
        except discord.HTTPException as e:
            return LifecycleResult(
                ok=False,
                state="failed",
                message=f"Cannot post in home: {type(e).__name__}: {e}",
            )
        try:
            thread = await self._start_persist_session(
                user=user,
                text=text,
                notify_message=notify,
                source="vema",
                guild_id=guild_id,
            )
        except Exception as e:
            logger.exception("vema create_persist failed")
            return LifecycleResult(
                ok=False,
                state="failed",
                message=f"{type(e).__name__}: {e}",
            )
        rec = self.sessions.get_active(thread.id)
        ref = opaque_session_ref(rec) if rec is not None else ""
        return LifecycleResult(
            ok=True,
            state="running",
            message="persist session started",
            thread_id=int(thread.id),
            session_ref=ref,
        )

    async def _vema_run_oneshot(
        self,
        *,
        owner_id: int,
        prompt: str,
        project_id: str = "",
        request_id: str = "",
    ) -> LifecycleResult:
        _ = request_id
        text = (prompt or "").strip()
        if not text:
            return LifecycleResult(
                ok=False, state="failed", message="Empty prompt"
            )
        if project_id:
            text = f"[project:{project_id}] {text}"
        try:
            user = await self.fetch_user(int(owner_id))
        except discord.HTTPException as e:
            return LifecycleResult(
                ok=False,
                state="failed",
                message=f"Cannot fetch operator user: {type(e).__name__}: {e}",
            )
        guild_id = self.settings.guild_id or None
        try:
            home = await self._get_thread_home_channel(guild_id)
        except RuntimeError as e:
            return LifecycleResult(ok=False, state="failed", message=str(e))
        try:
            status_msg = await home.send(
                f"**VEMA → ca** · oneshot for {user.mention}…"
            )
        except discord.HTTPException as e:
            return LifecycleResult(
                ok=False,
                state="failed",
                message=f"Cannot post in home: {type(e).__name__}: {e}",
            )
        run_id = int(status_msg.id)
        slot = AgentProcSlot()
        self._oneshot_slots[run_id] = slot
        stop_view = StopCaView(self, run_id, kind="oneshot")
        keep_stop = True

        async def set_status(content: str, *, reliable: bool = False) -> bool:
            view = (
                stop_view
                if keep_stop and not stop_view.is_finished()
                else None
            )
            try:
                await status_msg.edit(content=content[:_DISCORD_MSG_MAX], view=view)
                return True
            except discord.HTTPException:
                return False

        async def send_extra(content: str) -> None:
            try:
                await home.send(content[:_DISCORD_MSG_MAX])
            except discord.HTTPException as e:
                logger.warning("vema oneshot extra failed: %s", e)

        try:
            await self._run_ca_core(
                text=text,
                user=user,
                source="vema",
                set_status=set_status,
                send_extra=send_extra,
                channel=home,
                proc_slot=slot,
                outbound_dir=oneshot_outbound_dir(
                    self.settings.state_dir, run_id
                ),
                model=CURSOR_MODEL_AUTO,
            )
        except Exception as e:
            logger.exception("vema oneshot failed")
            return LifecycleResult(
                ok=False,
                state="failed",
                message=f"{type(e).__name__}: {e}",
            )
        finally:
            keep_stop = False
            stop_view.stop()
            try:
                await status_msg.edit(view=None)
            except discord.HTTPException:
                pass
            if self._oneshot_slots.get(run_id) is slot:
                self._oneshot_slots.pop(run_id, None)
        return LifecycleResult(
            ok=True,
            state="completed",
            message="oneshot finished",
            meta={"run_id": run_id},
        )

    async def setup_hook(self) -> None:
        guild_ids = self.settings.guild_ids
        if guild_ids:
            for gid in guild_ids:
                guild = discord.Object(id=gid)
                self.tree.copy_global_to(guild=guild)
                synced = await self.tree.sync(guild=guild)
                logger.info(
                    "Synced %s guild slash command(s) to guild %s",
                    len(synced),
                    gid,
                )
        else:
            synced = await self.tree.sync()
            logger.info("Synced %s global slash command(s)", len(synced))
        if self._attachment_cleanup_task is None or self._attachment_cleanup_task.done():
            self._attachment_cleanup_task = asyncio.create_task(
                self._attachment_cleanup_loop(),
                name="maestro-attachment-ttl",
            )
            # Immediate sweep on boot
            try:
                removed = purge_expired_attachments(self.settings.state_dir)
                if removed:
                    logger.info("attachment TTL boot cleanup removed %s path(s)", removed)
            except Exception:
                logger.exception("attachment TTL boot cleanup failed")
        if self._idle_sweep_task is None or self._idle_sweep_task.done():
            self._idle_sweep_task = asyncio.create_task(
                self._idle_sweep_loop(),
                name="maestro-idle-sweep",
            )
        if self.settings.schedules_enabled and (
            self._schedule_task is None or self._schedule_task.done()
        ):
            self._schedule_task = asyncio.create_task(
                self._schedule_loop(),
                name="maestro-schedule-loop",
            )
        if self._vema_http is not None:
            try:
                await self._vema_http.start()
            except VemaBindError as e:
                logger.error("VEMA HTTP bind refused: %s", e)
            except OSError as e:
                logger.error("VEMA HTTP start failed: %s", e)

    async def close(self) -> None:
        if self._vema_http is not None:
            try:
                await self._vema_http.stop()
            except Exception:
                logger.exception("VEMA HTTP stop failed")
        await super().close()

    async def on_ready(self) -> None:
        user = self.user
        activity = discord.Activity(
            type=discord.ActivityType.watching,
            name=f"v{__version__}",
        )
        try:
            await self.change_presence(activity=activity)
        except discord.HTTPException as e:
            logger.warning("change_presence(watching v%s) failed: %s", __version__, e)
        # Idle close is a daily sweep on persisted last_activity_at (restart-safe).
        idle_candidates = 0
        days = int(self.settings.thread_idle_ttl_days or 0)
        if days > 0:
            idle_candidates = len(self.sessions.list_idle_active(idle_days=days))
        homes_fmt = ",".join(
            f"{h.guild_id}:{h.channel_id}" for h in self.settings.homes
        ) or f"{self.settings.guild_id}:{self.settings.channel_id}"
        logger.info(
            "Maestro online as %s (%s) | v%s | homes=%s | thread_home_fallback=%s | host=%s | "
            "nl=%s | message_content=%s | projects=%s | idle_ttl_days=%s | "
            "idle_candidates=%s | active_sessions=%s",
            user,
            user.id if user else "?",
            __version__,
            homes_fmt,
            self.settings.thread_home_channel_id,
            self.settings.local_host,
            self.settings.nl_commands,
            self.settings.message_content_intent,
            len(self.catalog.all_active()),
            self.settings.thread_idle_ttl_days,
            idle_candidates,
            len(self.sessions.iter_active()),
        )


def run_bot(settings: Settings) -> None:
    if not settings.guild_ids:
        raise RuntimeError(
            "At least one Discord home is required "
            "(discord.homes or DISCORD_GUILD_ID / discord.guild_id)"
        )
    bot = MaestroBot(settings)
    bot.run(settings.token, log_handler=None)

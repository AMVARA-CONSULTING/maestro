"""Discord UI for Smart Session clarify (active mode)."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from maestro.bot import MaestroBot

logger = logging.getLogger(__name__)

# How often to refresh the countdown line on the clarify message.
_COUNTDOWN_TICK_S = 15.0


def format_clarify_countdown(remaining_s: float) -> str:
    """Format remaining seconds as ``m:ss`` (never negative)."""
    rem = max(0, int(remaining_s))
    minutes, seconds = divmod(rem, 60)
    return f"{minutes}:{seconds:02d}"


def clarify_prompt_body(
    *,
    correlation_id: str,
    reason: str,
    remaining_s: float,
) -> str:
    """Clarify message body with live countdown hint."""
    clock = format_clarify_countdown(remaining_s)
    return (
        "**Which session?** Pick one, **New session**, or **Cancel**.\n"
        f"⏱ `{clock}` left · no pick → **New session**\n"
        f"corr `{correlation_id}` · {(reason or '')[:80]}"
    )


class SmartClarifyView(discord.ui.View):
    """Pick an existing session, create a new one, or cancel.

    Idle timeout (default 3 minutes) auto-creates a new session.
    A background tick refreshes the countdown on the message.

    Important: countdown edits must **not** re-attach ``view=self`` — that
    resets discord.py's View timeout and left the UI stuck near ``0:09``.
    """

    def __init__(
        self,
        bot: MaestroBot,
        *,
        token: str,
        choices: list[tuple[int, str]],
        correlation_id: str,
        reason: str,
        timeout: float = 180.0,
    ) -> None:
        timeout_s = max(60.0, float(timeout))
        super().__init__(timeout=timeout_s)
        self.bot = bot
        self.token = token
        self.correlation_id = correlation_id
        self.reason = reason or ""
        self._timeout_s = timeout_s
        self._deadline = time.monotonic() + timeout_s
        self._resolved = False
        self._message: discord.Message | None = None
        self._tick_task: asyncio.Task[None] | None = None
        for thread_id, label in choices[:4]:
            btn = discord.ui.Button(
                label=(label or f"Session {thread_id}")[:80],
                style=discord.ButtonStyle.primary,
                custom_id=f"ss:{token}:r:{thread_id}",
            )
            btn.callback = self._make_resume_cb(int(thread_id))
            self.add_item(btn)
        new_btn = discord.ui.Button(
            label="New session",
            style=discord.ButtonStyle.secondary,
            custom_id=f"ss:{token}:c",
        )
        new_btn.callback = self._on_create
        self.add_item(new_btn)
        cancel_btn = discord.ui.Button(
            label="Cancel",
            style=discord.ButtonStyle.danger,
            custom_id=f"ss:{token}:x",
        )
        cancel_btn.callback = self._on_cancel
        self.add_item(cancel_btn)

    @property
    def remaining_s(self) -> float:
        return max(0.0, self._deadline - time.monotonic())

    def bind_message(self, message: discord.Message) -> None:
        """Attach the Discord message and start the countdown ticker."""
        self._message = message
        self.message = message
        # Keep a hard ref on the bot so GC cannot drop the View before timeout.
        store = getattr(self.bot, "_smart_clarify_views", None)
        if isinstance(store, dict):
            store[self.token] = self
        if self._tick_task is None or self._tick_task.done():
            self._tick_task = asyncio.create_task(
                self._countdown_loop(),
                name=f"smart-clarify-countdown-{self.token}",
            )

    def _forget_view(self) -> None:
        store = getattr(self.bot, "_smart_clarify_views", None)
        if isinstance(store, dict):
            store.pop(self.token, None)

    def _cancel_tick(self) -> None:
        task = self._tick_task
        self._tick_task = None
        if task is not None and not task.done():
            task.cancel()

    async def _countdown_loop(self) -> None:
        try:
            while not self._resolved:
                left = self.remaining_s
                if left <= 0:
                    break
                await self._refresh_countdown(left)
                # Sleep until next tick or deadline — never past deadline.
                sleep_for = min(_COUNTDOWN_TICK_S, left)
                if sleep_for < 0.05:
                    break
                await asyncio.sleep(sleep_for)
            if not self._resolved:
                # Drive timeout ourselves so a stuck View timeout cannot leave
                # the UI at ~0:09 with no New session.
                await self._finish_timeout()
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("smart clarify countdown failed token=%s", self.token)

    async def _refresh_countdown(self, remaining_s: float) -> None:
        msg = self._message
        if msg is None or self._resolved:
            return
        body = clarify_prompt_body(
            correlation_id=self.correlation_id,
            reason=self.reason,
            remaining_s=remaining_s,
        )
        try:
            # Content-only edit. Passing view=self here resets discord.py's
            # View timeout and broke auto New session.
            await msg.edit(content=body)
        except discord.HTTPException as e:
            logger.debug("smart clarify countdown edit failed: %s", e)

    def _make_resume_cb(self, thread_id: int):
        async def _cb(interaction: discord.Interaction) -> None:
            await self._resolve_choice(
                interaction,
                thread_id=thread_id,
                create_new=False,
                cancel=False,
            )

        return _cb

    async def _on_create(self, interaction: discord.Interaction) -> None:
        await self._resolve_choice(
            interaction,
            thread_id=None,
            create_new=True,
            cancel=False,
        )

    async def _on_cancel(self, interaction: discord.Interaction) -> None:
        await self._resolve_choice(
            interaction,
            thread_id=None,
            create_new=False,
            cancel=True,
        )

    async def _resolve_choice(
        self,
        interaction: discord.Interaction,
        *,
        thread_id: int | None,
        create_new: bool,
        cancel: bool,
    ) -> None:
        if self._resolved:
            await interaction.response.send_message(
                "Clarify already resolved.",
                ephemeral=True,
            )
            return
        pending = self.bot.smart_clarify.get(self.token)
        if pending is not None and not self.bot._smart_clarify_may_decide(
            interaction.user, pending
        ):
            await interaction.response.send_message(
                "Only the asker, Luipy, or an allowlisted operator can choose.",
                ephemeral=True,
            )
            return
        self._resolved = True
        self._cancel_tick()
        self.stop()
        self._forget_view()
        if cancel:
            await self.bot._smart_clarify_cancel(
                interaction,
                token=self.token,
            )
            return
        await self.bot._smart_clarify_choice(
            interaction,
            token=self.token,
            thread_id=thread_id,
            create_new=create_new,
        )

    async def _finish_timeout(self) -> None:
        if self._resolved:
            return
        self._resolved = True
        self._cancel_tick()
        self.stop()
        self._forget_view()
        await self.bot._smart_clarify_timeout(
            token=self.token,
            message=self._message,
        )

    async def on_timeout(self) -> None:
        await self._finish_timeout()

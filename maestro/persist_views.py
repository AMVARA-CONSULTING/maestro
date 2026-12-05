"""Discord UI for persisted session resume failures and stop / queue controls."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from maestro.bot import MaestroBot

logger = logging.getLogger(__name__)


class StopCaView(discord.ui.View):
    """Stop controls on a busy status message (persist thread or one-shot `/ca`).

    Persist threads: **Stop** (kill + clear queue) and **Run next** (kill, keep
    queue so the next pending prompt starts). One-shot `/ca`: **Stop** only.
    """

    def __init__(
        self,
        bot: MaestroBot,
        run_id: int,
        *,
        kind: str = "thread",
    ) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self.run_id = run_id
        self.kind = kind  # "thread" | "oneshot"

        stop_btn = discord.ui.Button(
            label="Stop",
            style=discord.ButtonStyle.danger,
        )
        stop_btn.callback = self._on_stop
        self.add_item(stop_btn)

        if kind == "thread":
            next_btn = discord.ui.Button(
                label="Run next",
                style=discord.ButtonStyle.primary,
            )
            next_btn.callback = self._on_run_next
            self.add_item(next_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not self.bot._is_allowed(interaction.user.id):
            await interaction.response.send_message(
                "Maestro only responds to **allowlisted** operators.",
                ephemeral=True,
            )
            return False
        if self.kind == "thread" and interaction.channel_id != self.run_id:
            await interaction.response.send_message(
                "`/stop_ca` / Stop only apply to **this** persist thread.",
                ephemeral=True,
            )
            return False
        return True

    async def _disable_all(self, interaction: discord.Interaction) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True
        try:
            if interaction.message is not None:
                await interaction.message.edit(view=self)
        except discord.HTTPException:
            pass
        self.stop()

    async def _on_stop(
        self, interaction: discord.Interaction
    ) -> None:
        await interaction.response.defer()
        if self.kind == "oneshot":
            msg = await self.bot.stop_oneshot_run(self.run_id)
        else:
            msg = await self.bot.stop_persist_run(
                self.run_id, clear_queue=True
            )
        try:
            await interaction.followup.send(msg)
        except discord.HTTPException as e:
            logger.warning("stop_ca button followup failed: %s", e)
        await self._disable_all(interaction)

    async def _on_run_next(
        self, interaction: discord.Interaction
    ) -> None:
        await interaction.response.defer()
        msg = await self.bot.stop_persist_run(
            self.run_id, clear_queue=False
        )
        try:
            await interaction.followup.send(msg)
        except discord.HTTPException as e:
            logger.warning("run_next button followup failed: %s", e)
        await self._disable_all(interaction)


class QueuedJobView(discord.ui.View):
    """Cancel one pending FIFO item from its queued-ack message."""

    def __init__(
        self,
        bot: MaestroBot,
        thread_id: int,
        job_id: str,
    ) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self.thread_id = thread_id
        self.job_id = job_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not self.bot._is_allowed(interaction.user.id):
            await interaction.response.send_message(
                "Maestro only responds to **allowlisted** operators.",
                ephemeral=True,
            )
            return False
        if interaction.channel_id != self.thread_id:
            await interaction.response.send_message(
                "Cancel only applies to **this** persist thread queue.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_job(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()
        msg = await self.bot.cancel_queued_job(self.thread_id, self.job_id)
        button.disabled = True
        try:
            if interaction.message is not None:
                await interaction.message.edit(content=msg, view=self)
        except discord.HTTPException as e:
            logger.warning("queued cancel edit failed: %s", e)
        try:
            await interaction.followup.send(msg, ephemeral=True)
        except discord.HTTPException:
            pass
        self.stop()


class ResumeFailView(discord.ui.View):
    def __init__(self, bot: MaestroBot, thread_id: int) -> None:
        super().__init__(timeout=600)
        self.bot = bot
        self.thread_id = thread_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not self.bot._is_allowed(interaction.user.id):
            await interaction.response.send_message(
                "Maestro only responds to **allowlisted** operators.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="Retry", style=discord.ButtonStyle.primary)
    async def retry(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()
        text = getattr(self, "_last_text", None) or "Retry previous request"
        await interaction.followup.send("Retrying…", ephemeral=True)
        status, pos, job_id = await self.bot.thread_queues.enqueue(
            self.thread_id, text
        )
        if status == "full":
            await interaction.followup.send("Queue full.", ephemeral=True)
        elif status == "queued":
            note = f"Queued (#{pos})."
            if job_id:
                await interaction.followup.send(
                    note,
                    ephemeral=True,
                    view=QueuedJobView(self.bot, self.thread_id, job_id),
                )
            else:
                await interaction.followup.send(note, ephemeral=True)
        self.stop()

    @discord.ui.button(label="New Cursor session", style=discord.ButtonStyle.secondary)
    async def new_session(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()
        ok = await self.bot.rebind_thread_chat(self.thread_id)
        if not ok:
            await interaction.followup.send(
                "Could not create a new Cursor chat. Try `/thread_end`.",
                ephemeral=True,
            )
            return
        text = getattr(self, "_last_text", None) or "Continue previous task in a new Cursor chat"
        await self.bot.thread_queues.enqueue(self.thread_id, text)
        await interaction.followup.send("New Cursor chat bound · running…", ephemeral=True)
        self.stop()

    @discord.ui.button(label="End thread", style=discord.ButtonStyle.danger)
    async def end_thread(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()
        await self.bot.end_persist_thread(self.thread_id, notify_channel=interaction.channel)
        self.stop()

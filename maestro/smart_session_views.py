"""Discord UI for Smart Session clarify (active mode)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from maestro.bot import MaestroBot

logger = logging.getLogger(__name__)


class SmartClarifyView(discord.ui.View):
    """Pick an existing session or create a new one."""

    def __init__(
        self,
        bot: MaestroBot,
        *,
        token: str,
        choices: list[tuple[int, str]],
        timeout: float = 900.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.bot = bot
        self.token = token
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

    def _make_resume_cb(self, thread_id: int):
        async def _cb(interaction: discord.Interaction) -> None:
            await self.bot._smart_clarify_choice(
                interaction,
                token=self.token,
                thread_id=thread_id,
                create_new=False,
            )

        return _cb

    async def _on_create(self, interaction: discord.Interaction) -> None:
        await self.bot._smart_clarify_choice(
            interaction,
            token=self.token,
            thread_id=None,
            create_new=True,
        )

    async def on_timeout(self) -> None:
        self.bot.smart_clarify.discard(self.token)

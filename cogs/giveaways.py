import asyncio
import random
import re
import time
from typing import Dict, List, Optional
import discord
from discord import app_commands
from discord.ext import commands, tasks
import storage
from ui_components import V2ResponseView

GIVEAWAY_EMOJI = "<a:15_rocket:1584989147939086366>"
GIVEAWAY_EMOJI_ID = 1584989147939086366
CROSS_EMOJI = "<a:01_cross:1584989113860231338>"
CHECK_EMOJI = "<a:02_check:1584989118734147615>"
GEAR_EMOJI = "<a:gear:1585143149213388901>"


def _parse_duration(raw: str) -> Optional[int]:
    """Parse duration strings like 10s, 5m, 2h, 1d, or 1h30m into seconds."""
    cleaned = raw.strip().lower().replace(" ", "")
    if not cleaned:
        return None
    matches = re.findall(r"(\d+)([smhdw])", cleaned)
    if not matches or "".join(f"{n}{u}" for n, u in matches) != cleaned:
        return None
    unit_map = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
    total = sum(int(n) * unit_map[u] for n, u in matches)
    return total if total > 0 else None


def _is_giveaway_emoji(emoji) -> bool:
    if isinstance(emoji, (discord.Emoji, discord.PartialEmoji)):
        if emoji.id == GIVEAWAY_EMOJI_ID:
            return True
    return str(emoji) == GIVEAWAY_EMOJI


def _build_active_giveaway_view(
    guild_id: int,
    prize: str,
    winners: int,
    end_ts: int,
    host_id: int,
    giveaway_id: str,
) -> V2ResponseView:
    body = (
        f"**Prize:** {prize}\n"
        f"**Winners:** {winners}\n"
        f"**Ends:** <t:{end_ts}:R> (<t:{end_ts}:f>)\n"
        f"**Hosted by:** <@{host_id}>\n"
        f"**Giveaway ID:** `{giveaway_id}`\n\n"
        f"React with {GIVEAWAY_EMOJI} below to enter!"
    )
    return V2ResponseView(
        title=f"{GIVEAWAY_EMOJI} GIVEAWAY",
        body=body,
        guild_id=guild_id,
    )


def _build_ended_giveaway_view(
    guild_id: int,
    prize: str,
    winner_ids: List[int],
    host_id: int,
    giveaway_id: str,
    end_ts: int,
) -> V2ResponseView:
    winners_str = (
        ", ".join(f"<@{uid}>" for uid in winner_ids)
        if winner_ids
        else "No valid entries."
    )
    body = (
        f"**Prize:** {prize}\n"
        f"**Winner(s):** {winners_str}\n"
        f"**Ended:** <t:{end_ts}:R>\n"
        f"**Hosted by:** <@{host_id}>\n"
        f"**Giveaway ID:** `{giveaway_id}`"
    )
    return V2ResponseView(
        title=f"{GIVEAWAY_EMOJI} GIVEAWAY ENDED",
        body=body,
        guild_id=guild_id,
    )


async def _collect_entrants(msg: discord.Message, bot_user_id: Optional[int]) -> List[int]:
    entrants: List[int] = []
    for reaction in msg.reactions:
        if not _is_giveaway_emoji(reaction.emoji):
            continue
        async for user in reaction.users():
            if user.bot or (bot_user_id and user.id == bot_user_id):
                continue
            if user.id not in entrants:
                entrants.append(user.id)
    return entrants


class GiveawaysCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._giveaway_loop.start()

    def cog_unload(self):
        self._giveaway_loop.cancel()

    async def _finalize_giveaway(self, guild: discord.Guild, gid: str, g_entry: Dict) -> Optional[List[int]]:
        if g_entry.get("ended"):
            return None
        ch = guild.get_channel(int(g_entry["channel_id"]))
        if not isinstance(ch, (discord.TextChannel, discord.Thread)):
            g_entry["ended"] = True
            return []
        try:
            msg = await ch.fetch_message(int(g_entry["message_id"]))
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            g_entry["ended"] = True
            return []

        entrants = await _collect_entrants(msg, self.bot.user.id if self.bot.user else None)
        win_count = max(1, int(g_entry.get("winners", 1)))
        picked = random.sample(entrants, min(win_count, len(entrants))) if entrants else []

        g_entry["ended"] = True
        g_entry["winner_ids"] = picked
        end_ts = int(g_entry.get("end_ts", time.time()))

        try:
            await msg.edit(
                view=_build_ended_giveaway_view(
                    guild_id=guild.id,
                    prize=g_entry["prize"],
                    winner_ids=picked,
                    host_id=int(g_entry["host_id"]),
                    giveaway_id=gid,
                    end_ts=end_ts,
                )
            )
        except (discord.Forbidden, discord.HTTPException):
            pass

        if picked:
            mentions = ", ".join(f"<@{uid}>" for uid in picked)
            await ch.send(
                content=mentions,
                view=V2ResponseView(
                    title=f"{GIVEAWAY_EMOJI} Giveaway Winners!",
                    body=f"Congratulations {mentions}! You won **{g_entry['prize']}**!\n**Giveaway ID:** `{gid}`",
                    guild_id=guild.id,
                ),
            )
        else:
            await ch.send(
                view=V2ResponseView(
                    title=f"{GIVEAWAY_EMOJI} Giveaway Ended",
                    body=f"Not enough valid entrants for **{g_entry['prize']}**.\n**Giveaway ID:** `{gid}`",
                    guild_id=guild.id,
                )
            )
        return picked

    @tasks.loop(seconds=15)
    async def _giveaway_loop(self):
        now = int(time.time())
        for guild_id in storage.get_all_guild_ids():
            guild = self.bot.get_guild(guild_id)
            if not guild:
                continue
            gdata = storage.get_guild(guild_id)
            giveaways: Dict = gdata.setdefault("giveaways", {})
            dirty = False
            for gid, entry in list(giveaways.items()):
                if entry.get("ended"):
                    continue
                if now >= int(entry.get("end_ts", 0)):
                    await self._finalize_giveaway(guild, gid, entry)
                    dirty = True
            if dirty:
                storage.update_guild(guild_id, gdata)

    @_giveaway_loop.before_loop
    async def _before_giveaway_loop(self):
        await self.bot.wait_until_ready()

    @app_commands.command(
        name="gcreate",
        description="Start a new giveaway with rocket reaction entry.",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(
        duration="Duration (e.g. 30s, 10m, 2h, 1d)",
        winners="Number of winners",
        prize="Prize to give away",
        channel="Optional target channel (defaults to current channel)",
    )
    async def gcreate(
        self,
        interaction: discord.Interaction,
        duration: str,
        winners: app_commands.Range[int, 1, 20],
        prize: str,
        channel: Optional[discord.TextChannel] = None,
    ):
        if not interaction.guild:
            return await interaction.response.send_message(
                view=V2ResponseView(f"{CROSS_EMOJI} Server Only", "Run `/gcreate` inside a server."),
                ephemeral=True,
            )

        seconds = _parse_duration(duration)
        if not seconds:
            return await interaction.response.send_message(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Invalid Duration",
                    "Use a format like `30s`, `10m`, `2h`, `1d`, or `1h30m`.",
                    guild_id=interaction.guild.id,
                ),
                ephemeral=True,
            )

        target = channel or interaction.channel
        if not isinstance(target, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Invalid Channel",
                    "Cannot start a giveaway in this channel type.",
                    guild_id=interaction.guild.id,
                ),
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        end_ts = int(time.time()) + seconds
        temp_view = _build_active_giveaway_view(
            guild_id=interaction.guild.id,
            prize=prize.strip(),
            winners=int(winners),
            end_ts=end_ts,
            host_id=interaction.user.id,
            giveaway_id="pending",
        )
        msg = await target.send(view=temp_view)
        gid = str(msg.id)

        await msg.edit(
            view=_build_active_giveaway_view(
                guild_id=interaction.guild.id,
                prize=prize.strip(),
                winners=int(winners),
                end_ts=end_ts,
                host_id=interaction.user.id,
                giveaway_id=gid,
            )
        )
        try:
            await msg.add_reaction(discord.PartialEmoji.from_str(GIVEAWAY_EMOJI))
        except discord.HTTPException:
            pass

        gdata = storage.get_guild(interaction.guild.id)
        gdata.setdefault("giveaways", {})[gid] = {
            "channel_id": target.id,
            "message_id": msg.id,
            "prize": prize.strip(),
            "winners": int(winners),
            "end_ts": end_ts,
            "host_id": interaction.user.id,
            "ended": False,
            "winner_ids": [],
        }
        storage.update_guild(interaction.guild.id, gdata)

        await interaction.followup.send(
            view=V2ResponseView(
                title=f"{CHECK_EMOJI} Giveaway Created",
                body=f"Started giveaway in {target.mention}!\n**Giveaway ID:** `{gid}`",
                guild_id=interaction.guild.id,
            ),
            ephemeral=True,
        )

    @app_commands.command(
        name="gend",
        description="End an active giveaway immediately by its Giveaway ID.",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(giveawayid="The Giveaway ID (message ID)")
    async def gend(self, interaction: discord.Interaction, giveawayid: str):
        if not interaction.guild:
            return
        gid = giveawayid.strip()
        gdata = storage.get_guild(interaction.guild.id)
        entry = gdata.setdefault("giveaways", {}).get(gid)
        if not entry:
            return await interaction.response.send_message(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Not Found",
                    f"No giveaway found with ID `{gid}`.",
                    guild_id=interaction.guild.id,
                ),
                ephemeral=True,
            )
        if entry.get("ended"):
            return await interaction.response.send_message(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Already Ended",
                    f"Giveaway `{gid}` has already ended. Use `/greroll {gid}` to pick a new winner.",
                    guild_id=interaction.guild.id,
                ),
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        await self._finalize_giveaway(interaction.guild, gid, entry)
        storage.update_guild(interaction.guild.id, gdata)
        await interaction.followup.send(
            view=V2ResponseView(
                title=f"{CHECK_EMOJI} Giveaway Ended",
                body=f"Giveaway `{gid}` has been ended and winners announced.",
                guild_id=interaction.guild.id,
            ),
            ephemeral=True,
        )

    @app_commands.command(
        name="greroll",
        description="Reroll a new winner for an ended giveaway by its Giveaway ID.",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(giveawayid="The Giveaway ID (message ID)")
    async def greroll(self, interaction: discord.Interaction, giveawayid: str):
        if not interaction.guild:
            return
        gid = giveawayid.strip()
        gdata = storage.get_guild(interaction.guild.id)
        entry = gdata.setdefault("giveaways", {}).get(gid)
        if not entry:
            return await interaction.response.send_message(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Not Found",
                    f"No giveaway found with ID `{gid}`.",
                    guild_id=interaction.guild.id,
                ),
                ephemeral=True,
            )

        ch = interaction.guild.get_channel(int(entry["channel_id"]))
        if not isinstance(ch, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Channel Missing",
                    "The giveaway channel could not be found.",
                    guild_id=interaction.guild.id,
                ),
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        try:
            msg = await ch.fetch_message(int(entry["message_id"]))
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return await interaction.followup.send(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Message Missing",
                    "Could not fetch the original giveaway message.",
                    guild_id=interaction.guild.id,
                ),
                ephemeral=True,
            )

        entrants = await _collect_entrants(msg, self.bot.user.id if self.bot.user else None)
        if not entrants:
            return await interaction.followup.send(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} No Entrants",
                    "No valid reaction entries found to reroll.",
                    guild_id=interaction.guild.id,
                ),
                ephemeral=True,
            )

        new_winner = random.choice(entrants)
        entry.setdefault("winner_ids", []).append(new_winner)
        storage.update_guild(interaction.guild.id, gdata)

        await ch.send(
            content=f"<@{new_winner}>",
            view=V2ResponseView(
                title=f"{GIVEAWAY_EMOJI} Giveaway Rerolled!",
                body=f"Congratulations <@{new_winner}>! You are the new winner for **{entry['prize']}**!\n**Giveaway ID:** `{gid}`",
                guild_id=interaction.guild.id,
            ),
        )
        await interaction.followup.send(
            view=V2ResponseView(
                title=f"{GEAR_EMOJI} Reroll Complete",
                body=f"New winner picked: <@{new_winner}> for giveaway `{gid}`.",
                guild_id=interaction.guild.id,
            ),
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(GiveawaysCog(bot))

import re
from typing import Dict, List, Optional
import discord
from discord import app_commands, ui
from discord.ext import commands
import storage
from ui_components import V2ResponseView, build_v2_container

MAX_SELFROLES = 20
CHECK_EMOJI = "<a:02_check:1584989118734147615>"
CROSS_EMOJI = "<a:01_cross:1584989113860231338>"
TRASH_EMOJI = "<a:03_trash:1584989111729782834>"
SPARKLES_EMOJI = "<a:04_sparkles:1584989108390990058>"


def _format_selfrole_lines(entries: List[Dict]) -> str:
    if not entries:
        return "*No self-roles configured yet. Use `/selfrole` to add one (max 20).*"
    return "\n".join(f"{e['emoji_str']} — <@&{e['role_id']}>" for e in entries)


def _build_selfrole_panel_view(guild_id: int) -> ui.LayoutView:
    gdata = storage.get_guild(guild_id)
    entries = gdata.get("selfroles", [])
    body = (
        "React to the emoji below to get or remove the matching role.\n\n"
        f"{_format_selfrole_lines(entries)}"
    )
    return V2ResponseView(
        title=f"{SPARKLES_EMOJI} Self Roles",
        body=body,
    )


async def _sync_panel_message(bot: commands.Bot, guild: discord.Guild, entries: List[Dict], channel: Optional[discord.TextChannel] = None) -> Optional[discord.Message]:
    gdata = storage.get_guild(guild.id)
    msg_id = gdata.get("selfrole_message_id")
    ch_id = channel.id if channel else gdata.get("selfrole_channel_id")
    target = channel or (guild.get_channel(int(ch_id)) if ch_id else None)
    if not isinstance(target, discord.TextChannel):
        return None

    view = _build_selfrole_panel_view(guild.id)
    msg: Optional[discord.Message] = None
    if msg_id:
        try:
            msg = await target.fetch_message(int(msg_id))
            await msg.edit(view=view)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            msg = None

    if msg is None:
        msg = await target.send(view=view)
        gdata = storage.get_guild(guild.id)
        gdata["selfrole_channel_id"] = target.id
        gdata["selfrole_message_id"] = msg.id
        storage.update_guild(guild.id, gdata)

    # Ensure bot reacts with every configured emoji
    existing_emojis = set()
    for r in msg.reactions:
        if isinstance(r.emoji, discord.Emoji):
            existing_emojis.add(f"<{'a' if r.emoji.animated else ''}:{r.emoji.name}:{r.emoji.id}>")
        else:
            existing_emojis.add(str(r.emoji))

    for entry in entries:
        em_str = entry["emoji_str"]
        if em_str in existing_emojis:
            continue
        try:
            await msg.add_reaction(discord.PartialEmoji.from_str(em_str))
        except discord.HTTPException:
            pass

    return msg


async def _fetch_app_emojis(bot: commands.Bot) -> List[discord.Emoji]:
    """Fetch emojis owned by this bot from the Discord Developer Portal (Application Emojis)."""
    emojis: List[discord.Emoji] = []
    try:
        fetched = await bot.fetch_application_emojis()
        emojis = list(fetched)
    except Exception:
        emojis = []
    return emojis


def _resolve_app_emoji(app_emojis: List[discord.Emoji], raw: str) -> Optional[discord.Emoji]:
    cleaned = raw.strip()
    if not cleaned:
        return None
    # Match <:name:id> or <a:name:id>
    m = re.match(r"^<a?:([A-Za-z0-9_]+):(\d+)>$", cleaned)
    if m:
        eid = int(m.group(2))
        for e in app_emojis:
            if e.id == eid:
                return e
        return None
    # Match raw ID
    if cleaned.isdigit():
        eid = int(cleaned)
        for e in app_emojis:
            if e.id == eid:
                return e
        return None
    # Match exact name (case-insensitive)
    name_clean = cleaned.strip(":").lower()
    for e in app_emojis:
        if e.name.lower() == name_clean:
            return e
    return None


class SelfRoleModal(ui.Modal, title="Add Self-Role (App Emoji)"):
    def __init__(self, bot: commands.Bot, guild: discord.Guild, app_emojis: List[discord.Emoji], channel: discord.TextChannel):
        super().__init__()
        self.bot = bot
        self.guild = guild
        self.app_emojis = app_emojis
        self.channel = channel

        preview_names = ", ".join(e.name for e in app_emojis[:10]) or "None found"
        self.role_input = ui.TextInput(
            label="Role (@mention, Name, or Role ID)",
            placeholder="e.g. @Giveaways, Giveaways, or 123456789012345678",
            style=discord.TextStyle.short,
            required=True,
        )
        self.emoji_input = ui.TextInput(
            label="Bot Developer Portal Emoji (name or id)",
            placeholder=f"Available: {preview_names[:80]}",
            style=discord.TextStyle.short,
            required=True,
        )
        self.add_item(self.role_input)
        self.add_item(self.emoji_input)

    def _resolve_role(self, raw: str) -> Optional[discord.Role]:
        cleaned = raw.strip()
        m = re.match(r"^<@&(\d+)>$", cleaned)
        if m:
            return self.guild.get_role(int(m.group(1)))
        if cleaned.isdigit():
            return self.guild.get_role(int(cleaned))
        low = cleaned.lstrip("@").lower()
        for r in self.guild.roles:
            if r.name.lower() == low:
                return r
        return None

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        role = self._resolve_role(self.role_input.value)
        if not role or role.is_default() or role.managed:
            return await interaction.followup.send(
                view=V2ResponseView(f"{CROSS_EMOJI} Invalid Role", "Pick a valid non-managed server role."),
                ephemeral=True,
            )
        if role >= self.guild.me.top_role:
            return await interaction.followup.send(
                view=V2ResponseView(f"{CROSS_EMOJI} Role Hierarchy Error", f"{role.mention} must sit below my highest role."),
                ephemeral=True,
            )

        app_emoji = _resolve_app_emoji(self.app_emojis, self.emoji_input.value)
        if not app_emoji:
            avail = ", ".join(f"`{e.name}`" for e in self.app_emojis) or "*none uploaded*"
            return await interaction.followup.send(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Emoji Not Found",
                    f"Emoji must match one of your bot's Developer Portal emojis.\n**Available:** {avail}",
                ),
                ephemeral=True,
            )

        gdata = storage.get_guild(self.guild.id)
        entries: List[Dict] = gdata.setdefault("selfroles", [])

        # Update if role already exists, otherwise enforce max 20
        existing_idx = next((i for i, e in enumerate(entries) if int(e["role_id"]) == role.id), None)
        if existing_idx is None and len(entries) >= MAX_SELFROLES:
            return await interaction.followup.send(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Limit Reached",
                    f"You can only set a maximum of **{MAX_SELFROLES}** self-roles.",
                ),
                ephemeral=True,
            )

        emoji_str = f"<{'a' if app_emoji.animated else ''}:{app_emoji.name}:{app_emoji.id}>"
        new_entry = {
            "role_id": role.id,
            "emoji_id": app_emoji.id,
            "emoji_name": app_emoji.name,
            "emoji_animated": bool(app_emoji.animated),
            "emoji_str": emoji_str,
        }

        if existing_idx is not None:
            entries[existing_idx] = new_entry
        else:
            entries.append(new_entry)

        storage.update_guild(self.guild.id, gdata)
        msg = await _sync_panel_message(self.bot, self.guild, entries, self.channel)

        await interaction.followup.send(
            view=V2ResponseView(
                f"{CHECK_EMOJI} Self-Role Saved",
                f"{emoji_str} — {role.mention}\nPanel synced in {self.channel.mention} ({len(entries)}/{MAX_SELFROLES}).",
            ),
            ephemeral=True,
        )


class SelfRoleRemoveModal(ui.Modal, title="Remove Self-Role"):
    def __init__(self, bot: commands.Bot, guild: discord.Guild, entries: List[Dict]):
        super().__init__()
        self.bot = bot
        self.guild = guild
        self.entries = entries

        summary = " | ".join(f"{i+1}: {e['emoji_name']}" for i, e in enumerate(entries[:20]))
        self.pick_input = ui.TextInput(
            label="Number, Role ID, or Role Name to remove",
            placeholder=summary[:100] if summary else "e.g. 1",
            style=discord.TextStyle.short,
            required=True,
        )
        self.add_item(self.pick_input)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        raw = self.pick_input.value.strip()
        target_idx: Optional[int] = None

        if raw.isdigit():
            val = int(raw)
            if 1 <= val <= len(self.entries):
                target_idx = val - 1
            else:
                target_idx = next((i for i, e in enumerate(self.entries) if int(e["role_id"]) == val), None)
        else:
            low = raw.lstrip("@").lower()
            for i, e in enumerate(self.entries):
                role = self.guild.get_role(int(e["role_id"]))
                if (role and role.name.lower() == low) or e["emoji_name"].lower() == low:
                    target_idx = i
                    break

        if target_idx is None:
            return await interaction.followup.send(
                view=V2ResponseView(f"{CROSS_EMOJI} Not Found", "Could not match that self-role entry."),
                ephemeral=True,
            )

        gdata = storage.get_guild(self.guild.id)
        entries: List[Dict] = gdata.get("selfroles", [])
        removed = entries.pop(target_idx)
        storage.update_guild(self.guild.id, gdata)

        # Remove bot reaction from panel message if present
        msg_id = gdata.get("selfrole_message_id")
        ch_id = gdata.get("selfrole_channel_id")
        if msg_id and ch_id:
            ch = self.guild.get_channel(int(ch_id))
            if isinstance(ch, discord.TextChannel):
                try:
                    msg = await ch.fetch_message(int(msg_id))
                    await msg.remove_reaction(discord.PartialEmoji.from_str(removed["emoji_str"]), self.guild.me)
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    pass
                await _sync_panel_message(self.bot, self.guild, entries, ch)

        await interaction.followup.send(
            view=V2ResponseView(
                f"{TRASH_EMOJI} Self-Role Removed",
                f"Removed {removed['emoji_str']} — <@&{removed['role_id']}>.",
            ),
            ephemeral=True,
        )


class SelfRoleRemoveSelectView(ui.LayoutView):
    """Selection menu inside a LayoutView so users can pick which self-role to remove."""

    def __init__(self, bot: commands.Bot, guild: discord.Guild, entries: List[Dict]):
        super().__init__(timeout=120)
        self.bot = bot
        self.guild = guild

        options: List[discord.SelectOption] = []
        for i, e in enumerate(entries[:20]):
            role = guild.get_role(int(e["role_id"]))
            role_label = role.name if role else f"Role {e['role_id']}"
            options.append(
                discord.SelectOption(
                    label=f"{e['emoji_name']} — {role_label}"[:100],
                    value=str(i),
                    description=f"Role ID: {e['role_id']}"[:100],
                    emoji=discord.PartialEmoji(
                        name=e["emoji_name"],
                        id=int(e["emoji_id"]),
                        animated=bool(e.get("emoji_animated")),
                    ),
                )
            )

        sel = ui.Select(
            placeholder="Pick a self-role to remove...",
            options=options,
            custom_id="breeze:selfrole:remove_select",
        )
        sel.callback = self._on_select

        self.add_item(
            build_v2_container(
                title=f"{TRASH_EMOJI} Remove Self-Role",
                body="Choose which self-role to remove from the selection menu below.",
                action_rows=[ui.ActionRow(sel)],
            )
        )

    async def _on_select(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        idx = int(interaction.data["values"][0])
        gdata = storage.get_guild(self.guild.id)
        entries: List[Dict] = gdata.get("selfroles", [])
        if idx < 0 or idx >= len(entries):
            return await interaction.followup.send(
                view=V2ResponseView(f"{CROSS_EMOJI} Not Found", "That self-role no longer exists."),
                ephemeral=True,
            )

        removed = entries.pop(idx)
        storage.update_guild(self.guild.id, gdata)

        msg_id = gdata.get("selfrole_message_id")
        ch_id = gdata.get("selfrole_channel_id")
        if msg_id and ch_id:
            ch = self.guild.get_channel(int(ch_id))
            if isinstance(ch, discord.TextChannel):
                try:
                    msg = await ch.fetch_message(int(msg_id))
                    await msg.remove_reaction(discord.PartialEmoji.from_str(removed["emoji_str"]), self.guild.me)
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    pass
                await _sync_panel_message(self.bot, self.guild, entries, ch)

        await interaction.followup.send(
            view=V2ResponseView(
                f"{TRASH_EMOJI} Self-Role Removed",
                f"Removed {removed['emoji_str']} — <@&{removed['role_id']}>.",
            ),
            ephemeral=True,
        )


class SelfRoleCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="selfrole", description="Open modal to add a reaction self-role using bot Developer Portal emojis (max 20).")
    @app_commands.default_permissions(manage_roles=True)
    async def selfrole(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message(
                view=V2ResponseView(f"{CROSS_EMOJI} Invalid Channel", "Use `/selfrole` in a server text channel."),
                ephemeral=True,
            )
        app_emojis = await _fetch_app_emojis(self.bot)
        if not app_emojis:
            return await interaction.response.send_message(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} No App Emojis",
                    "No emojis were found on your bot in the Discord Developer Portal.",
                ),
                ephemeral=True,
            )
        await interaction.response.send_modal(SelfRoleModal(self.bot, interaction.guild, app_emojis, interaction.channel))

    @app_commands.command(name="selfroleremove", description="Open selection menu (or modal fallback) to remove a configured self-role.")
    @app_commands.default_permissions(manage_roles=True)
    async def selfroleremove(self, interaction: discord.Interaction):
        if not interaction.guild:
            return
        gdata = storage.get_guild(interaction.guild.id)
        entries = gdata.get("selfroles", [])
        if not entries:
            return await interaction.response.send_message(
                view=V2ResponseView(f"{CROSS_EMOJI} No Self-Roles", "There are no self-roles configured to remove."),
                ephemeral=True,
            )
        await interaction.response.send_message(
            view=SelfRoleRemoveSelectView(self.bot, interaction.guild, entries),
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        if not payload.guild_id or payload.user_id == self.bot.user.id:
            return
        gdata = storage.get_guild(payload.guild_id)
        msg_id = gdata.get("selfrole_message_id")
        if not msg_id or int(msg_id) != payload.message_id:
            return

        emoji_id = payload.emoji.id
        if not emoji_id:
            return

        matched = next((e for e in gdata.get("selfroles", []) if int(e["emoji_id"]) == int(emoji_id)), None)
        if not matched:
            return

        guild = self.bot.get_guild(payload.guild_id)
        if not guild:
            return
        member = payload.member or guild.get_member(payload.user_id)
        if not member:
            try:
                member = await guild.fetch_member(payload.user_id)
            except discord.NotFound:
                return
        role = guild.get_role(int(matched["role_id"]))
        if role and role < guild.me.top_role:
            try:
                await member.add_roles(role, reason="Breeze Cloud™ Self-Role Reaction")
            except (discord.Forbidden, discord.HTTPException):
                pass

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent):
        if not payload.guild_id or payload.user_id == self.bot.user.id:
            return
        gdata = storage.get_guild(payload.guild_id)
        msg_id = gdata.get("selfrole_message_id")
        if not msg_id or int(msg_id) != payload.message_id:
            return

        emoji_id = payload.emoji.id
        if not emoji_id:
            return

        matched = next((e for e in gdata.get("selfroles", []) if int(e["emoji_id"]) == int(emoji_id)), None)
        if not matched:
            return

        guild = self.bot.get_guild(payload.guild_id)
        if not guild:
            return
        try:
            member = await guild.fetch_member(payload.user_id)
        except discord.NotFound:
            return
        role = guild.get_role(int(matched["role_id"]))
        if role and role < guild.me.top_role:
            try:
                await member.remove_roles(role, reason="Breeze Cloud™ Self-Role Reaction Removed")
            except (discord.Forbidden, discord.HTTPException):
                pass


async def setup(bot: commands.Bot):
    await bot.add_cog(SelfRoleCog(bot))

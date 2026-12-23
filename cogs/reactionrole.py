import re
from typing import Dict, List, Optional
import discord
from discord import app_commands, ui
from discord.ext import commands
import storage
from ui_components import V2ResponseView, build_v2_container

MAX_REACTIONROLES = 20
CHECK_EMOJI = "<a:scroll:1585143156834304053>"
CROSS_EMOJI = "<a:01_cross:1584989113860231338>"
TRASH_EMOJI = "<a:03_trash:1584989111729782834>"
SPARKLES_EMOJI = "<a:gear:1585143149213388901>"
PLUS_EMOJI = "<a:06_plus:1584989121347195142>"
ROCKET_EMOJI = "<a:scroll:1585143156834304053>"


def _format_entries(entries: List[Dict]) -> str:
    if not entries:
        return "*No reaction roles configured yet. Use **Add Emoji & Role** below.*"
    return "\n".join(f"{e['emoji_str']} — <@&{e['role_id']}>" for e in entries)


def _parse_emoji_input(raw: str) -> Optional[Dict]:
    """Parse either a custom emoji (<a:name:id> / <:name:id>) or a standard Unicode emoji."""
    cleaned = raw.strip()
    if not cleaned:
        return None
    m = re.match(r"^<(a?):([A-Za-z0-9_]+):(\d+)>$", cleaned)
    if m:
        animated = bool(m.group(1))
        name = m.group(2)
        eid = int(m.group(3))
        return {
            "emoji_str": f"<{'a' if animated else ''}:{name}:{eid}>",
            "emoji_id": eid,
            "emoji_name": name,
            "emoji_animated": animated,
        }
    # Reject plain text like ":smile:" or words
    if cleaned.startswith(":") and cleaned.endswith(":") and len(cleaned) > 2:
        return None
    if re.match(r"^[A-Za-z0-9_\s-]+$", cleaned):
        return None
    return {
        "emoji_str": cleaned,
        "emoji_id": None,
        "emoji_name": cleaned,
        "emoji_animated": False,
    }


def _match_entry(entries: List[Dict], payload_emoji: discord.PartialEmoji) -> Optional[Dict]:
    for e in entries:
        if e.get("emoji_id") is not None and payload_emoji.id is not None:
            if int(e["emoji_id"]) == int(payload_emoji.id):
                return e
        elif e.get("emoji_id") is None and payload_emoji.id is None:
            if str(e["emoji_str"]) == str(payload_emoji):
                return e
    return None


def _build_panel_view(guild_id: int) -> ui.LayoutView:
    gdata = storage.get_guild(guild_id)
    entries = gdata.get("reactionroles", [])
    body = (
        "React with an emoji below to get or remove the matching role.\n\n"
        f"{_format_entries(entries)}"
    )
    return V2ResponseView(
        title=f"{SPARKLES_EMOJI} Reaction Roles",
        body=body,
        guild_id=guild_id,
    )


async def _sync_panel_message(
    guild: discord.Guild,
    entries: List[Dict],
    channel: Optional[discord.TextChannel] = None,
) -> Optional[discord.Message]:
    gdata = storage.get_guild(guild.id)
    msg_id = gdata.get("reactionrole_message_id")
    ch_id = channel.id if channel else gdata.get("reactionrole_channel_id")
    target = channel or (guild.get_channel(int(ch_id)) if ch_id else None)
    if not isinstance(target, discord.TextChannel):
        return None

    view = _build_panel_view(guild.id)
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
        gdata["reactionrole_channel_id"] = target.id
        gdata["reactionrole_message_id"] = msg.id
        storage.update_guild(guild.id, gdata)

    existing = set()
    for r in msg.reactions:
        if isinstance(r.emoji, (discord.Emoji, discord.PartialEmoji)) and r.emoji.id:
            existing.add(f"<{'a' if r.emoji.animated else ''}:{r.emoji.name}:{r.emoji.id}>")
        else:
            existing.add(str(r.emoji))

    for entry in entries:
        em_str = entry["emoji_str"]
        if em_str in existing:
            continue
        try:
            await msg.add_reaction(
                discord.PartialEmoji.from_str(em_str) if entry.get("emoji_id") else em_str
            )
        except discord.HTTPException:
            pass

    return msg


class AddEmojiModal(ui.Modal, title="Set Emoji for Reaction Role"):
    def __init__(self, panel_view: "ReactionRoleSetupView"):
        super().__init__()
        self.panel_view = panel_view
        self.emoji_input = ui.TextInput(
            label="Emoji (Unicode or <:name:id> / <a:name:id>)",
            placeholder="e.g. 🎉 or <a:04_sparkles:1584989108390990058>",
            style=discord.TextStyle.short,
            required=True,
        )
        self.add_item(self.emoji_input)

    async def on_submit(self, interaction: discord.Interaction):
        parsed = _parse_emoji_input(self.emoji_input.value)
        if not parsed:
            return await interaction.response.send_message(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Invalid Emoji",
                    "Please enter a valid Unicode emoji (like `🎉`) or custom emoji (`<:name:id>` / `<a:name:id>`).",
                ),
                ephemeral=True,
            )
        self.panel_view.pending_emoji = parsed
        await interaction.response.edit_message(view=self.panel_view._render())


class RemoveReactionRoleView(ui.LayoutView):
    def __init__(self, guild: discord.Guild, entries: List[Dict]):
        super().__init__(timeout=120)
        self.guild = guild
        options = []
        for i, e in enumerate(entries[:20]):
            role = guild.get_role(int(e["role_id"]))
            rname = role.name if role else f"Role {e['role_id']}"
            emoji_obj = (
                discord.PartialEmoji(
                    name=e["emoji_name"],
                    id=int(e["emoji_id"]),
                    animated=bool(e.get("emoji_animated")),
                )
                if e.get("emoji_id")
                else e["emoji_str"]
            )
            options.append(
                discord.SelectOption(
                    label=f"{e['emoji_name']} — {rname}"[:100],
                    value=str(i),
                    description=f"Role ID: {e['role_id']}"[:100],
                    emoji=emoji_obj,
                )
            )
        sel = ui.Select(
            placeholder="Pick a reaction role to remove...",
            options=options,
            custom_id="breeze:rr:remove_select",
        )
        sel.callback = self._on_remove
        self.add_item(
            build_v2_container(
                title=f"{TRASH_EMOJI} Remove Reaction Role",
                body="Select which reaction role you want to remove:",
                action_rows=[ui.ActionRow(sel)],
            )
        )

    async def _on_remove(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        idx = int(interaction.data["values"][0])
        gdata = storage.get_guild(self.guild.id)
        entries = gdata.get("reactionroles", [])
        if idx < 0 or idx >= len(entries):
            return await interaction.followup.send(
                view=V2ResponseView(f"{CROSS_EMOJI} Not Found", "That reaction role no longer exists."),
                ephemeral=True,
            )
        removed = entries.pop(idx)
        storage.update_guild(self.guild.id, gdata)

        msg_id = gdata.get("reactionrole_message_id")
        ch_id = gdata.get("reactionrole_channel_id")
        if msg_id and ch_id:
            ch = self.guild.get_channel(int(ch_id))
            if isinstance(ch, discord.TextChannel):
                try:
                    msg = await ch.fetch_message(int(msg_id))
                    em = (
                        discord.PartialEmoji.from_str(removed["emoji_str"])
                        if removed.get("emoji_id")
                        else removed["emoji_str"]
                    )
                    await msg.remove_reaction(em, self.guild.me)
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    pass
                await _sync_panel_message(self.guild, entries, ch)

        await interaction.followup.send(
            view=V2ResponseView(
                f"{TRASH_EMOJI} Reaction Role Removed",
                f"Removed {removed['emoji_str']} — <@&{removed['role_id']}>.",
            ),
            ephemeral=True,
        )


class ReactionRoleSetupView(ui.LayoutView):
    def __init__(self, guild: discord.Guild, channel: discord.TextChannel):
        super().__init__(timeout=300)
        self.guild = guild
        self.channel = channel
        self.pending_emoji: Optional[Dict] = None
        self.pending_role_id: Optional[int] = None
        self._render()

    def _render(self) -> "ReactionRoleSetupView":
        self.clear_items()
        gdata = storage.get_guild(self.guild.id)
        entries = gdata.get("reactionroles", [])

        emoji_display = self.pending_emoji["emoji_str"] if self.pending_emoji else "*Not set*"
        role_display = f"<@&{self.pending_role_id}>" if self.pending_role_id else "*Not picked*"

        body = (
            f"**1. Emoji:** {emoji_display}\n"
            f"**2. Role:** {role_display}\n\n"
            f"**Saved ({len(entries)}/{MAX_REACTIONROLES}):**\n"
            f"{_format_entries(entries)}"
        )

        role_sel = ui.RoleSelect(
            placeholder="Pick the role members get on react...",
            min_values=1,
            max_values=1,
            custom_id="breeze:rr:pick_role",
        )
        role_sel.callback = self._on_pick_role

        set_emoji_btn = ui.Button(
            label="Add Emoji",
            style=discord.ButtonStyle.primary,
            emoji=discord.PartialEmoji.from_str(PLUS_EMOJI),
            custom_id="breeze:rr:set_emoji",
        )
        save_btn = ui.Button(
            label="Save & Post Panel",
            style=discord.ButtonStyle.success,
            emoji=discord.PartialEmoji.from_str(ROCKET_EMOJI),
            custom_id="breeze:rr:save",
        )
        remove_btn = ui.Button(
            label="Remove",
            style=discord.ButtonStyle.danger,
            emoji=discord.PartialEmoji.from_str(TRASH_EMOJI),
            custom_id="breeze:rr:remove",
        )

        set_emoji_btn.callback = self._on_set_emoji
        save_btn.callback = self._on_save
        remove_btn.callback = self._on_remove_open

        self.add_item(
            build_v2_container(
                title=f"{SPARKLES_EMOJI} Reaction Role Panel Setup",
                body=body,
                action_rows=[
                    ui.ActionRow(role_sel),
                    ui.ActionRow(set_emoji_btn, save_btn, remove_btn),
                ],
            )
        )
        return self

    async def _on_pick_role(self, interaction: discord.Interaction):
        vals = interaction.data.get("values", [])
        if vals:
            self.pending_role_id = int(vals[0])
        await interaction.response.edit_message(view=self._render())

    async def _on_set_emoji(self, interaction: discord.Interaction):
        await interaction.response.send_modal(AddEmojiModal(self))

    async def _on_save(self, interaction: discord.Interaction):
        if not self.pending_emoji or not self.pending_role_id:
            return await interaction.response.send_message(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Missing Info",
                    "Click **Add Emoji** and pick a **Role** from the dropdown first.",
                ),
                ephemeral=True,
            )

        role = self.guild.get_role(self.pending_role_id)
        if not role or role.is_default() or role.managed:
            return await interaction.response.send_message(
                view=V2ResponseView(f"{CROSS_EMOJI} Invalid Role", "Pick a valid non-managed server role."),
                ephemeral=True,
            )
        if role >= self.guild.me.top_role:
            return await interaction.response.send_message(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Role Hierarchy Error",
                    f"{role.mention} must sit below my highest role.",
                ),
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        gdata = storage.get_guild(self.guild.id)
        entries: List[Dict] = gdata.setdefault("reactionroles", [])

        existing_idx = next((i for i, e in enumerate(entries) if int(e["role_id"]) == role.id), None)
        if existing_idx is None and len(entries) >= MAX_REACTIONROLES:
            return await interaction.followup.send(
                view=V2ResponseView(
                    f"{CROSS_EMOJI} Limit Reached",
                    f"You can only set a maximum of **{MAX_REACTIONROLES}** reaction roles.",
                ),
                ephemeral=True,
            )

        new_entry = {
            "role_id": role.id,
            "emoji_str": self.pending_emoji["emoji_str"],
            "emoji_id": self.pending_emoji["emoji_id"],
            "emoji_name": self.pending_emoji["emoji_name"],
            "emoji_animated": self.pending_emoji["emoji_animated"],
        }
        if existing_idx is not None:
            entries[existing_idx] = new_entry
        else:
            entries.append(new_entry)

        storage.update_guild(self.guild.id, gdata)
        await _sync_panel_message(self.guild, entries, self.channel)

        self.pending_emoji = None
        self.pending_role_id = None
        await interaction.followup.send(
            view=V2ResponseView(
                f"{CHECK_EMOJI} Reaction Role Saved",
                f"{new_entry['emoji_str']} — {role.mention}\nPanel updated in {self.channel.mention} ({len(entries)}/{MAX_REACTIONROLES}).",
            ),
            ephemeral=True,
        )

    async def _on_remove_open(self, interaction: discord.Interaction):
        entries = storage.get_guild(self.guild.id).get("reactionroles", [])
        if not entries:
            return await interaction.response.send_message(
                view=V2ResponseView(f"{CROSS_EMOJI} No Reaction Roles", "There are no reaction roles to remove."),
                ephemeral=True,
            )
        await interaction.response.send_message(
            view=RemoveReactionRoleView(self.guild, entries),
            ephemeral=True,
        )


class ReactionRoleCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(
        name="reactionrole",
        description="Open the reaction role panel to add an emoji and pick the role members receive.",
    )
    @app_commands.default_permissions(manage_roles=True)
    async def reactionrole(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message(
                view=V2ResponseView(f"{CROSS_EMOJI} Invalid Channel", "Use `/reactionrole` in a server text channel."),
                ephemeral=True,
            )
        await interaction.response.send_message(
            view=ReactionRoleSetupView(interaction.guild, interaction.channel),
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        if not payload.guild_id or not self.bot.user or payload.user_id == self.bot.user.id:
            return
        gdata = storage.get_guild(payload.guild_id)
        msg_id = gdata.get("reactionrole_message_id")
        if not msg_id or int(msg_id) != payload.message_id:
            return
        matched = _match_entry(gdata.get("reactionroles", []), payload.emoji)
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
                await member.add_roles(role, reason="Breeze Cloud™ Reaction Role")
            except (discord.Forbidden, discord.HTTPException):
                pass

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent):
        if not payload.guild_id or not self.bot.user or payload.user_id == self.bot.user.id:
            return
        gdata = storage.get_guild(payload.guild_id)
        msg_id = gdata.get("reactionrole_message_id")
        if not msg_id or int(msg_id) != payload.message_id:
            return
        matched = _match_entry(gdata.get("reactionroles", []), payload.emoji)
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
                await member.remove_roles(role, reason="Breeze Cloud™ Reaction Role Removed")
            except (discord.Forbidden, discord.HTTPException):
                pass


async def setup(bot: commands.Bot):
    await bot.add_cog(ReactionRoleCog(bot))

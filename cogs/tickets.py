import io
import re
from datetime import datetime, timezone
from typing import Optional
import discord
from discord import app_commands, ui
from discord.ext import commands
import storage
from ui_components import V2ResponseView, build_v2_container


def _sanitize_slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]", "-", text.lower()).strip("-")
    return slug[:20] or "ticket"


def _parse_emoji(raw: Optional[str]):
    if not raw or not raw.strip():
        return None
    cleaned = raw.strip()
    # Strip variation selectors that Discord rejects in component emoji payloads
    cleaned = cleaned.replace("\ufe0f", "").replace("\ufe0e", "").strip()
    if not cleaned:
        return None
    m = re.match(r"^<(a?):([a-zA-Z0-9_]+):(\d+)>$", cleaned)
    if m:
        return discord.PartialEmoji(name=m.group(2), id=int(m.group(3)), animated=bool(m.group(1)))
    # Reject raw names/colons/non-emoji text so Discord doesn't return 50035 Invalid emoji
    if cleaned.startswith(":") and cleaned.endswith(":") and len(cleaned) > 2:
        return None
    if re.match(r"^[a-zA-Z0-9_\s-]+$", cleaned):
        return None
    return discord.PartialEmoji(name=cleaned)


def _build_panel_view(guild_id: int) -> ui.LayoutView:
    gdata = storage.get_guild(guild_id)
    tcfg = gdata["tickets"]
    options = tcfg.get("options", [])
    mode = tcfg.get("mode", "select")
    action_rows: list[ui.ActionRow] = []

    if not options:
        body = (
            f"{tcfg['description']}\n\n"
            "*No ticket options have been configured yet. "
            "Administrators can use `/ticket-setup` or `/ticket-edit` to add options.*"
        )
        btn = ui.Button(
            label="No options configured yet",
            style=discord.ButtonStyle.secondary,
            disabled=True,
            custom_id="breeze:ticket:placeholder",
        )
        action_rows.append(ui.ActionRow(btn))
    else:
        body = tcfg["description"]
        if mode == "buttons":
            current_row: list[ui.Button] = []
            for idx, opt in enumerate(options[:25]):
                emoji = _parse_emoji(opt.get("emoji"))
                btn = ui.Button(
                    label=opt["name"][:80],
                    emoji=emoji,
                    style=discord.ButtonStyle.primary,
                    custom_id=f"breeze:ticket:open_btn:{idx}",
                )
                btn.callback = _make_open_ticket_button_callback(idx)
                current_row.append(btn)
                if len(current_row) == 5:
                    action_rows.append(ui.ActionRow(*current_row))
                    current_row = []
            if current_row:
                action_rows.append(ui.ActionRow(*current_row))
        else:
            desc_lines = []
            select_options = []
            for idx, opt in enumerate(options[:25]):
                emoji = _parse_emoji(opt.get("emoji"))
                raw_desc = (opt.get("description") or "").strip()
                desc = raw_desc[:100] if raw_desc else None
                if raw_desc:
                    prefix = f"{opt['emoji'].strip()} " if opt.get("emoji") else ""
                    desc_lines.append(f"{prefix}**{opt['name']}** — {raw_desc}")
                select_options.append(
                    discord.SelectOption(
                        label=opt["name"][:100],
                        value=str(idx),
                        description=desc,
                        emoji=emoji,
                    )
                )
            if desc_lines:
                body = f"{body}\n\n" + "\n".join(desc_lines)
            sel = ui.Select(
                placeholder="Select a ticket category...",
                options=select_options,
                custom_id="breeze:ticket:open_select",
            )
            sel.callback = _open_ticket_select_callback
            action_rows.append(ui.ActionRow(sel))

    view = ui.LayoutView(timeout=None)
    view.add_item(
        build_v2_container(
            title=tcfg["title"],
            body=body,
            banner_url=tcfg.get("banner_url"),
            action_rows=action_rows,
            guild_id=guild_id,
        )
    )
    return view


async def _create_ticket(interaction: discord.Interaction, option_index: int):
    guild = interaction.guild
    if not guild:
        return
    gdata = storage.get_guild(guild.id)
    tcfg = gdata["tickets"]
    options = tcfg.get("options", [])
    if option_index < 0 or option_index >= len(options):
        return await interaction.response.send_message(
            view=V2ResponseView("<a:01_cross:1584989113860231338> Invalid Option", "That ticket option no longer exists."),
            ephemeral=True,
        )

    opt = options[option_index]
    cat_id = opt.get("category_id") or tcfg.get("category_id")
    category = guild.get_channel(int(cat_id)) if cat_id else None
    if category is not None and not isinstance(category, discord.CategoryChannel):
        category = None

    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        interaction.user: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True
        ),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, manage_channels=True, read_message_history=True, attach_files=True
        ),
    }
    for rid in tcfg.get("support_roles", []):
        role = guild.get_role(int(rid))
        if role:
            overwrites[role] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True, attach_files=True
            )

    channel_name = f"ticket-{_sanitize_slug(opt['name'])}-{_sanitize_slug(interaction.user.name)}"
    channel = await guild.create_text_channel(
        name=channel_name,
        category=category,
        overwrites=overwrites,
        reason=f"Ticket created by {interaction.user} ({opt['name']})",
    )

    tcfg["counter"] = int(tcfg.get("counter", 0)) + 1
    tcfg.setdefault("active_tickets", {})[str(channel.id)] = {
        "creator_id": interaction.user.id,
        "option_name": opt["name"],
        "claimed_by": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    storage.update_guild(guild.id, gdata)

    support_mentions = " ".join(f"<@&{rid}>" for rid in tcfg.get("support_roles", [])) or "Staff"
    welcome_body = (
        f"Hello {interaction.user.mention}! Thank you for opening a **{opt['name']}** ticket.\n"
        f"{support_mentions} will be with you shortly.\n\n"
        "Use the buttons below to claim, manage users, or close this ticket."
    )
    await channel.send(
        view=TicketControlsView(
            title=f"<a:05_ticket:1584989116175491243> {opt['name']} Ticket",
            body=welcome_body,
            guild_id=guild.id,
        )
    )
    await interaction.response.send_message(
        view=V2ResponseView("<a:02_check:1584989118734147615> Ticket Created", f"Your ticket has been created: {channel.mention}"),
        ephemeral=True,
    )


def _make_open_ticket_button_callback(idx: int):
    async def callback(interaction: discord.Interaction):
        await _create_ticket(interaction, idx)
    return callback


async def _open_ticket_select_callback(interaction: discord.Interaction):
    values = interaction.data.get("values", [])
    if not values:
        return
    await _create_ticket(interaction, int(values[0]))


async def _refresh_live_panel(bot: commands.Bot, guild_id: int) -> bool:
    gdata = storage.get_guild(guild_id)
    tcfg = gdata["tickets"]
    cid = tcfg.get("panel_channel_id")
    mid = tcfg.get("panel_message_id")
    if not cid or not mid:
        return False
    channel = bot.get_channel(int(cid))
    if not isinstance(channel, (discord.TextChannel, discord.Thread)):
        try:
            channel = await bot.fetch_channel(int(cid))
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return False
    if not isinstance(channel, (discord.TextChannel, discord.Thread)):
        return False
    try:
        msg = await channel.fetch_message(int(mid))
        await msg.edit(view=_build_panel_view(guild_id))
        return True
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return False


# --- Inside-Ticket Controls (Persistent timeout=None) ---

class UserModifyModal(ui.Modal):
    def __init__(self, action: str):
        super().__init__(title=f"{action.title()} User")
        self.action = action
        self.user_input = ui.TextInput(
            label="User ID",
            placeholder="Enter the Discord User ID (e.g. 123456789012345678)",
            style=discord.TextStyle.short,
            required=True,
        )
        self.add_item(self.user_input)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            uid = int(self.user_input.value.strip())
        except ValueError:
            return await interaction.response.send_message(
                view=V2ResponseView("<a:01_cross:1584989113860231338> Invalid ID", "Please provide a valid numeric Discord User ID."),
                ephemeral=True,
            )
        member = interaction.guild.get_member(uid)
        if not member:
            try:
                member = await interaction.guild.fetch_member(uid)
            except discord.NotFound:
                return await interaction.response.send_message(
                    view=V2ResponseView("<a:01_cross:1584989113860231338> Not Found", f"No member found with ID `{uid}`."),
                    ephemeral=True,
                )
        if self.action == "add":
            await interaction.channel.set_permissions(member, view_channel=True, send_messages=True, read_message_history=True)
            await interaction.response.send_message(
                view=V2ResponseView("<a:06_plus:1584989121347195142> User Added", f"{member.mention} has been added to this ticket.")
            )
        else:
            await interaction.channel.set_permissions(member, overwrite=None)
            await interaction.response.send_message(
                view=V2ResponseView("<a:07_minus:1584989124086210600> User Removed", f"{member.mention} has been removed from this ticket.")
            )


class CloseConfirmView(ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        confirm_btn = ui.Button(label="Confirm Close", style=discord.ButtonStyle.danger, custom_id="breeze:ticket:confirm_close")
        cancel_btn = ui.Button(label="Cancel", style=discord.ButtonStyle.secondary, custom_id="breeze:ticket:cancel_close")
        confirm_btn.callback = self._confirm
        cancel_btn.callback = self._cancel
        self.add_item(
            build_v2_container(
                title="<a:08_lock:1584989127944839281> Confirm Ticket Closure",
                body="Are you sure you want to close this ticket? A transcript will be generated before deletion.",
                action_rows=[ui.ActionRow(confirm_btn, cancel_btn)],
            )
        )

    async def _confirm(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            view=V2ResponseView("<a:scroll:1585143156834304053> Closing Ticket", "Generating transcript and closing channel...")
        )
        channel = interaction.channel
        guild = interaction.guild
        lines = []
        async for msg in channel.history(limit=500, oldest_first=True):
            ts = msg.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")
            content = msg.content or "[Components V2 / Attachment]"
            lines.append(f"[{ts}] {msg.author}: {content}")
        transcript_text = "\n".join(lines) or "No messages recorded."
        transcript_file = discord.File(io.BytesIO(transcript_text.encode("utf-8")), filename=f"{channel.name}-transcript.txt")

        gdata = storage.get_guild(guild.id)
        tcfg = gdata["tickets"]
        log_cid = tcfg.get("log_channel_id")
        log_channel = guild.get_channel(int(log_cid)) if log_cid else None
        if isinstance(log_channel, discord.TextChannel):
            await log_channel.send(
                file=transcript_file,
                view=V2ResponseView(
                    title="<a:scroll:1585143156834304053> Ticket Closed Transcript",
                    body=f"**Channel:** `{channel.name}`\n**Closed By:** {interaction.user.mention}",
                ),
            )
        tcfg.get("active_tickets", {}).pop(str(channel.id), None)
        storage.update_guild(guild.id, gdata)
        await channel.delete(reason=f"Ticket closed by {interaction.user}")

    async def _cancel(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            view=V2ResponseView("<a:14_arrows_cycle:1584989145145802897> Cancelled", "Ticket closure cancelled."),
            ephemeral=True,
        )


class TicketControlsView(ui.LayoutView):
    def __init__(
        self,
        title: str = "<a:hammer_wrench:1585143154024255628> Support Ticket",
        body: str = "Use the controls below to manage this ticket.",
        claimed: bool = False,
        guild_id: Optional[int] = None,
    ):
        super().__init__(timeout=None)
        self.title = title
        self.body = body
        self.guild_id = guild_id
        claim = ui.Button(
            label="Claimed" if claimed else "Claim",
            emoji=discord.PartialEmoji.from_str("<a:11_raise_hand:1584989136186777610>"),
            style=discord.ButtonStyle.secondary if claimed else discord.ButtonStyle.success,
            disabled=claimed,
            custom_id="breeze:ticket:claim",
        )
        add_user = ui.Button(label="Add User", emoji=discord.PartialEmoji.from_str("<a:06_plus:1584989121347195142>"), style=discord.ButtonStyle.primary, custom_id="breeze:ticket:add_user")
        remove_user = ui.Button(label="Remove User", emoji=discord.PartialEmoji.from_str("<a:07_minus:1584989124086210600>"), style=discord.ButtonStyle.secondary, custom_id="breeze:ticket:remove_user")
        close_btn = ui.Button(label="Close", emoji=discord.PartialEmoji.from_str("<a:08_lock:1584989127944839281>"), style=discord.ButtonStyle.danger, custom_id="breeze:ticket:close")

        claim.callback = self._claim
        add_user.callback = self._add_user
        remove_user.callback = self._remove_user
        close_btn.callback = self._close

        self.add_item(
            build_v2_container(
                title=title,
                body=body,
                action_rows=[ui.ActionRow(claim, add_user, remove_user, close_btn)],
                guild_id=guild_id,
            )
        )

    async def _claim(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return
        gdata = storage.get_guild(interaction.guild.id)
        tcfg = gdata["tickets"]
        support_roles = [int(r) for r in tcfg.get("support_roles", [])]
        user_role_ids = {r.id for r in interaction.user.roles}
        is_support = interaction.user.guild_permissions.administrator or bool(user_role_ids.intersection(support_roles))
        if not is_support:
            return await interaction.response.send_message(
                view=V2ResponseView(
                    "<a:01_cross:1584989113860231338> Support Role Only",
                    "Only members with a configured **Support Role** can claim this ticket.",
                    guild_id=interaction.guild.id,
                ),
                ephemeral=True,
            )

        ticket = tcfg.get("active_tickets", {}).get(str(interaction.channel.id))
        if ticket is not None and ticket.get("claimed_by"):
            return await interaction.response.send_message(
                view=V2ResponseView(
                    "<a:01_cross:1584989113860231338> Already Claimed",
                    f"This ticket has already been claimed by <@{ticket['claimed_by']}>.",
                    guild_id=interaction.guild.id,
                ),
                ephemeral=True,
            )

        if ticket is not None:
            ticket["claimed_by"] = interaction.user.id
            storage.update_guild(interaction.guild.id, gdata)

        disabled_view = TicketControlsView(
            title=self.title,
            body=self.body,
            claimed=True,
            guild_id=interaction.guild.id,
        )
        await interaction.response.edit_message(view=disabled_view)
        await interaction.followup.send(
            view=V2ResponseView(
                "<a:11_raise_hand:1584989136186777610> Ticket Claimed",
                f"This ticket has been claimed by {interaction.user.mention}.",
                guild_id=interaction.guild.id,
            )
        )

    async def _add_user(self, interaction: discord.Interaction):
        await interaction.response.send_modal(UserModifyModal("add"))

    async def _remove_user(self, interaction: discord.Interaction):
        await interaction.response.send_modal(UserModifyModal("remove"))

    async def _close(self, interaction: discord.Interaction):
        await interaction.response.send_message(view=CloseConfirmView(), ephemeral=True)


# --- Admin Setup Modals & Dashboard ---

class EditPanelModal(ui.Modal, title="Edit Panel Title & Description"):
    def __init__(self, bot: commands.Bot, guild_id: int, current_title: str, current_desc: str):
        super().__init__()
        self.bot = bot
        self.guild_id = guild_id
        self.title_input = ui.TextInput(
            label="Panel Title",
            default=current_title,
            style=discord.TextStyle.short,
            max_length=100,
            required=True,
        )
        self.desc_input = ui.TextInput(
            label="Panel Description",
            default=current_desc,
            style=discord.TextStyle.paragraph,
            max_length=2000,
            required=True,
        )
        self.add_item(self.title_input)
        self.add_item(self.desc_input)

    async def on_submit(self, interaction: discord.Interaction):
        if not interaction.guild:
            return
        gdata = storage.get_guild(self.guild_id)
        gdata["tickets"]["title"] = self.title_input.value.strip()
        gdata["tickets"]["description"] = self.desc_input.value.strip()
        storage.update_guild(self.guild_id, gdata)
        synced = await _refresh_live_panel(self.bot, self.guild_id)
        status = "Live panel updated." if synced else "Saved. Deploy the panel when ready."
        await interaction.response.send_message(
            view=V2ResponseView("<a:02_check:1584989118734147615> Panel Updated", status),
            ephemeral=True,
        )


class BannerModal(ui.Modal, title="Set / Remove Ticket Panel Banner"):
    def __init__(self, bot: commands.Bot, guild_id: int, current_banner: Optional[str]):
        super().__init__()
        self.bot = bot
        self.guild_id = guild_id
        self.banner_input = ui.TextInput(
            label="Banner Image URL (or 'none' to remove)",
            default=current_banner or "",
            placeholder="https://example.com/banner.png or none",
            required=False,
        )
        self.add_item(self.banner_input)

    async def on_submit(self, interaction: discord.Interaction):
        if not interaction.guild:
            return
        val = self.banner_input.value.strip()
        gdata = storage.get_guild(self.guild_id)
        if not val or val.lower() == "none":
            gdata["tickets"]["banner_url"] = None
            msg = "Banner removed."
        else:
            gdata["tickets"]["banner_url"] = val
            msg = "Banner URL updated."
        storage.update_guild(self.guild_id, gdata)
        await _refresh_live_panel(self.bot, self.guild_id)
        await interaction.response.send_message(view=V2ResponseView("<a:12_framed_pic:1584989138635984968> Banner Updated", msg), ephemeral=True)


class OptionModal(ui.Modal):
    def __init__(self, bot: commands.Bot, guild_id: int, edit_index: Optional[int] = None, existing: Optional[dict] = None):
        super().__init__(title="Edit Ticket Option" if edit_index is not None else "Add Ticket Option")
        self.bot = bot
        self.guild_id = guild_id
        self.edit_index = edit_index

        self.name_input = ui.TextInput(
            label="Option Name",
            default=(existing or {}).get("name", ""),
            max_length=80,
            required=True,
        )
        self.emoji_input = ui.TextInput(
            label="Emoji (standard or <:name:id>)",
            default=(existing or {}).get("emoji", ""),
            max_length=64,
            required=False,
        )
        self.desc_input = ui.TextInput(
            label="Description (shown in Select mode only)",
            default=(existing or {}).get("description", ""),
            max_length=100,
            required=False,
        )
        self.cat_input = ui.TextInput(
            label="Optional Category ID Override",
            default=str((existing or {}).get("category_id") or ""),
            max_length=32,
            required=False,
        )
        self.add_item(self.name_input)
        self.add_item(self.emoji_input)
        self.add_item(self.desc_input)
        self.add_item(self.cat_input)

    async def on_submit(self, interaction: discord.Interaction):
        if not interaction.guild:
            return
        cat_raw = self.cat_input.value.strip()
        cat_id = int(cat_raw) if cat_raw.isdigit() else None
        new_opt = {
            "name": self.name_input.value.strip(),
            "emoji": self.emoji_input.value.strip() or None,
            "description": self.desc_input.value.strip() or None,
            "category_id": cat_id,
        }
        gdata = storage.get_guild(self.guild_id)
        opts = gdata["tickets"].setdefault("options", [])
        if self.edit_index is not None and 0 <= self.edit_index < len(opts):
            opts[self.edit_index] = new_opt
            title = "<a:hammer_wrench:1585143154024255628> Option Updated"
        else:
            opts.append(new_opt)
            title = "<a:06_plus:1584989121347195142> Option Added"
        storage.update_guild(self.guild_id, gdata)
        await _refresh_live_panel(self.bot, self.guild_id)
        await interaction.response.send_message(
            view=V2ResponseView(title, f"Option **{new_opt['name']}** saved and live panel refreshed."),
            ephemeral=True,
        )


class PickOptionView(ui.LayoutView):
    def __init__(self, bot: commands.Bot, guild_id: int, action: str):
        super().__init__(timeout=None)
        self.bot = bot
        self.guild_id = guild_id
        self.action = action
        gdata = storage.get_guild(guild_id)
        opts = gdata["tickets"].get("options", [])
        select_options = [
            discord.SelectOption(
                label=o["name"][:100],
                value=str(i),
                description=(o.get("description") or "")[:100] or None,
            )
            for i, o in enumerate(opts[:25])
        ]
        sel = ui.Select(
            placeholder=f"Pick an option to {action}...",
            options=select_options,
            custom_id=f"breeze:setup:pick_{action}",
        )
        sel.callback = self._on_pick
        self.add_item(
            build_v2_container(
                title=f"{'<a:hammer_wrench:1585143154024255628> Edit' if action == 'edit' else '<a:03_trash:1584989111729782834> Delete'} Ticket Option",
                body="Select an option from the dropdown below:",
                action_rows=[ui.ActionRow(sel)],
            )
        )

    async def _on_pick(self, interaction: discord.Interaction):
        idx = int(interaction.data["values"][0])
        gdata = storage.get_guild(self.guild_id)
        opts = gdata["tickets"].get("options", [])
        if idx < 0 or idx >= len(opts):
            return await interaction.response.send_message(
                view=V2ResponseView("<a:01_cross:1584989113860231338> Not Found", "Option no longer exists."),
                ephemeral=True,
            )
        if self.action == "edit":
            await interaction.response.send_modal(OptionModal(self.bot, self.guild_id, edit_index=idx, existing=opts[idx]))
        else:
            removed = opts.pop(idx)
            storage.update_guild(self.guild_id, gdata)
            await _refresh_live_panel(self.bot, self.guild_id)
            await interaction.response.send_message(
                view=V2ResponseView("<a:03_trash:1584989111729782834> Option Deleted", f"Removed **{removed['name']}** and refreshed the live panel."),
                ephemeral=True,
            )


class TicketDashboardView(ui.LayoutView):
    def __init__(self, bot: commands.Bot, guild_id: int):
        super().__init__(timeout=None)
        self.bot = bot
        self.guild_id = guild_id
        gdata = storage.get_guild(guild_id)
        tcfg = gdata["tickets"]

        edit_btn = ui.Button(label="Edit Title & Desc", style=discord.ButtonStyle.primary, custom_id="breeze:setup:edit_panel")
        banner_btn = ui.Button(label="Banner (Optional)", style=discord.ButtonStyle.secondary, custom_id="breeze:setup:banner")
        mode_btn = ui.Button(
            label=f"Mode: {tcfg.get('mode', 'select').title()}",
            style=discord.ButtonStyle.secondary,
            custom_id="breeze:setup:toggle_mode",
        )
        deploy_btn = ui.Button(label="Deploy Panel Here", style=discord.ButtonStyle.success, custom_id="breeze:setup:deploy")

        add_opt = ui.Button(label="Add Option", style=discord.ButtonStyle.success, custom_id="breeze:setup:add_opt")
        edit_opt = ui.Button(label="Edit Option", style=discord.ButtonStyle.primary, custom_id="breeze:setup:edit_opt")
        del_opt = ui.Button(label="Delete Option", style=discord.ButtonStyle.danger, custom_id="breeze:setup:del_opt")

        role_sel = ui.RoleSelect(
            placeholder="Select Support Roles (up to 10)...",
            min_values=0,
            max_values=10,
            custom_id="breeze:setup:roles",
        )
        cat_sel = ui.ChannelSelect(
            placeholder="Select Default Ticket Category...",
            channel_types=[discord.ChannelType.category],
            min_values=1,
            max_values=1,
            custom_id="breeze:setup:category",
        )

        edit_btn.callback = self._edit_panel
        banner_btn.callback = self._banner
        mode_btn.callback = self._toggle_mode
        deploy_btn.callback = self._deploy
        add_opt.callback = self._add_opt
        edit_opt.callback = self._edit_opt
        del_opt.callback = self._del_opt
        role_sel.callback = self._set_roles
        cat_sel.callback = self._set_category

        roles_str = ", ".join(f"<@&{r}>" for r in tcfg.get("support_roles", [])) or "None"
        cat_str = f"<#{tcfg['category_id']}>" if tcfg.get("category_id") else "None"
        opt_count = len(tcfg.get("options", []))

        body = (
            f"**Title:** {tcfg['title']}\n"
            f"**Mode:** `{tcfg.get('mode', 'select')}`\n"
            f"**Options:** {opt_count} configured\n"
            f"**Support Roles:** {roles_str}\n"
            f"**Default Category:** {cat_str}\n"
            f"**Banner (Optional):** {'Set' if tcfg.get('banner_url') else 'None (Optional)'}"
        )

        self.add_item(
            build_v2_container(
                title="<a:hammer_wrench:1585143154024255628> Ticket System Dashboard",
                body=body,
                action_rows=[
                    ui.ActionRow(edit_btn, banner_btn, mode_btn, deploy_btn),
                    ui.ActionRow(add_opt, edit_opt, del_opt),
                    ui.ActionRow(role_sel),
                    ui.ActionRow(cat_sel),
                ],
            )
        )

    async def _edit_panel(self, interaction: discord.Interaction):
        tcfg = storage.get_guild(interaction.guild.id)["tickets"]
        await interaction.response.send_modal(
            EditPanelModal(self.bot, interaction.guild.id, tcfg["title"], tcfg["description"])
        )

    async def _banner(self, interaction: discord.Interaction):
        tcfg = storage.get_guild(interaction.guild.id)["tickets"]
        await interaction.response.send_modal(
            BannerModal(self.bot, interaction.guild.id, tcfg.get("banner_url"))
        )

    async def _toggle_mode(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        gdata = storage.get_guild(interaction.guild.id)
        cur = gdata["tickets"].get("mode", "select")
        gdata["tickets"]["mode"] = "buttons" if cur == "select" else "select"
        storage.update_guild(interaction.guild.id, gdata)
        await _refresh_live_panel(self.bot, interaction.guild.id)
        await interaction.followup.send(
            view=V2ResponseView("<a:14_arrows_cycle:1584989145145802897> Mode Toggled", f"Panel mode is now **{gdata['tickets']['mode']}**."),
            ephemeral=True,
        )

    async def _deploy(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        if not interaction.guild:
            return await interaction.followup.send(
                view=V2ResponseView("<a:01_cross:1584989113860231338> Guild Only", "Use this inside a server."),
                ephemeral=True,
            )
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            gdata = storage.get_guild(interaction.guild.id)
            cid = gdata["tickets"].get("panel_channel_id")
            channel = interaction.guild.get_channel(int(cid)) if cid else None
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            return await interaction.followup.send(
                view=V2ResponseView("<a:01_cross:1584989113860231338> Channel Error", "Cannot post the ticket panel in this channel type."),
                ephemeral=True,
            )
        try:
            view = _build_panel_view(interaction.guild.id)
            msg = await channel.send(view=view)
        except discord.HTTPException as exc:
            if exc.code == 50035 and "emoji" in str(exc).lower():
                gdata = storage.get_guild(interaction.guild.id)
                for opt in gdata["tickets"].get("options", []):
                    opt["emoji"] = None
                storage.update_guild(interaction.guild.id, gdata)
                try:
                    msg = await channel.send(view=_build_panel_view(interaction.guild.id))
                except discord.HTTPException as exc2:
                    exc = exc2
                else:
                    gdata = storage.get_guild(interaction.guild.id)
                    gdata["tickets"]["panel_channel_id"] = channel.id
                    gdata["tickets"]["panel_message_id"] = msg.id
                    storage.update_guild(interaction.guild.id, gdata)
                    return await interaction.followup.send(
                        view=V2ResponseView(
                            "<a:15_rocket:1584989147939086366> Panel Deployed",
                            f"Ticket panel posted in {channel.mention} (cleared invalid option emojis so Discord accepted it).",
                        ),
                        ephemeral=True,
                    )
            return await interaction.followup.send(
                view=V2ResponseView("<a:01_cross:1584989113860231338> Deploy Failed", f"Could not send panel: `{exc}`"),
                ephemeral=True,
            )
        gdata = storage.get_guild(interaction.guild.id)
        gdata["tickets"]["panel_channel_id"] = channel.id
        gdata["tickets"]["panel_message_id"] = msg.id
        storage.update_guild(interaction.guild.id, gdata)
        await interaction.followup.send(
            view=V2ResponseView("<a:15_rocket:1584989147939086366> Panel Deployed", f"Ticket panel posted in {channel.mention}."),
            ephemeral=True,
        )

    async def _add_opt(self, interaction: discord.Interaction):
        await interaction.response.send_modal(OptionModal(self.bot, interaction.guild.id))

    async def _edit_opt(self, interaction: discord.Interaction):
        opts = storage.get_guild(interaction.guild.id)["tickets"].get("options", [])
        if not opts:
            return await interaction.response.send_message(
                view=V2ResponseView("<a:18_memo:1584989155211870360> No Options", "Add an option first using **Add Option**."),
                ephemeral=True,
            )
        await interaction.response.send_message(view=PickOptionView(self.bot, interaction.guild.id, "edit"), ephemeral=True)

    async def _del_opt(self, interaction: discord.Interaction):
        opts = storage.get_guild(interaction.guild.id)["tickets"].get("options", [])
        if not opts:
            return await interaction.response.send_message(
                view=V2ResponseView("<a:18_memo:1584989155211870360> No Options", "There are no options to delete."),
                ephemeral=True,
            )
        await interaction.response.send_message(view=PickOptionView(self.bot, interaction.guild.id, "delete"), ephemeral=True)

    async def _set_roles(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        role_ids = [int(r) for r in interaction.data.get("values", [])]
        gdata = storage.get_guild(interaction.guild.id)
        gdata["tickets"]["support_roles"] = role_ids
        storage.update_guild(interaction.guild.id, gdata)
        mentions = ", ".join(f"<@&{r}>" for r in role_ids) or "None"
        await interaction.followup.send(
            view=V2ResponseView("<a:16_shield:1584989150375968928> Support Roles Updated", f"Active support roles: {mentions}"),
            ephemeral=True,
        )

    async def _set_category(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        cat_ids = interaction.data.get("values", [])
        if not cat_ids:
            return await interaction.followup.send(
                view=V2ResponseView("<a:01_cross:1584989113860231338> No Category", "Select a category first."),
                ephemeral=True,
            )
        gdata = storage.get_guild(interaction.guild.id)
        gdata["tickets"]["category_id"] = int(cat_ids[0])
        storage.update_guild(interaction.guild.id, gdata)
        await interaction.followup.send(
            view=V2ResponseView("<a:17_open_folder:1584989152569589801> Category Updated", f"New tickets will be created under <#{cat_ids[0]}>."),
            ephemeral=True,
        )


class TicketsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="ticket-setup", description="Open the interactive Ticket System setup dashboard.")
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(banner="Optional banner image from your gallery")
    async def ticket_setup(self, interaction: discord.Interaction, banner: Optional[discord.Attachment] = None):
        if banner and interaction.guild:
            gdata = storage.get_guild(interaction.guild.id)
            gdata["tickets"]["banner_url"] = banner.url
            storage.update_guild(interaction.guild.id, gdata)
        await interaction.response.send_message(
            view=TicketDashboardView(self.bot, interaction.guild.id),
            ephemeral=True,
        )

    @app_commands.command(name="ticket-edit", description="Edit the existing Ticket System panel and options.")
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(banner="Optional banner image from your gallery")
    async def ticket_edit(self, interaction: discord.Interaction, banner: Optional[discord.Attachment] = None):
        if banner and interaction.guild:
            gdata = storage.get_guild(interaction.guild.id)
            gdata["tickets"]["banner_url"] = banner.url
            storage.update_guild(interaction.guild.id, gdata)
        await interaction.response.send_message(
            view=TicketDashboardView(self.bot, interaction.guild.id),
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(TicketsCog(bot))

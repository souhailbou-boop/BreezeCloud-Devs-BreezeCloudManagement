from typing import Optional
import discord
from discord import app_commands, ui
from discord.ext import commands
import storage
from ui_components import V2ResponseView, build_v2_container


def _ordinal(n: int) -> str:
    if 11 <= (n % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def format_greet_message(template: str, member: discord.Member) -> str:
    guild = member.guild
    created_ts = int(member.created_at.timestamp()) if member.created_at else 0
    joined_ts = int(member.joined_at.timestamp()) if member.joined_at else created_ts
    member_count = guild.member_count or 1

    replacements = {
        "{user}": member.mention,
        "{booster}": member.mention,
        "{username}": member.name,
        "{booster_name}": member.name,
        "{display_name}": member.display_name,
        "{booster_display}": member.display_name,
        "{userid}": str(member.id),
        "{booster_id}": str(member.id),
        "{user_avatar}": member.display_avatar.url,
        "{booster_avatar}": member.display_avatar.url,
        "{server}": guild.name,
        "{server_icon}": guild.icon.url if guild.icon else "",
        "{membercount}": str(member_count),
        "{membercount_ordinal}": _ordinal(member_count),
        "{boost_count}": str(guild.premium_subscription_count or 0),
        "{boost_tier}": str(guild.premium_tier or 0),
        "{created_at}": f"<t:{created_ts}:R>",
        "{joined_at}": f"<t:{joined_ts}:R>",
    }
    text = template.replace("\\n", "\n")
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text


VARIABLES_HELP = (
    "**Available Variables:**\n"
    "`{user}` `{booster}` `{username}` `{booster_name}` `{display_name}` `{booster_display}`\n"
    "`{userid}` `{booster_id}` `{user_avatar}` `{booster_avatar}`\n"
    "`{server}` `{server_icon}` `{membercount}` `{membercount_ordinal}`\n"
    "`{boost_count}` `{boost_tier}` `{created_at}` `{joined_at}`"
)


class GreetEditModal(ui.Modal):
    def __init__(self, target: str, current_msg: str, current_banner: Optional[str]):
        super().__init__(title=f"Edit {'Welcome' if target == 'welcomer' else 'Boost Greet'} Message")
        self.target = target
        self.msg_input = ui.TextInput(
            label="Message Template",
            default=current_msg,
            placeholder="Use {user}, {server}, {membercount_ordinal}, etc.",
            style=discord.TextStyle.paragraph,
            max_length=2000,
            required=True,
        )
        self.banner_input = ui.TextInput(
            label="Banner Image URL (or 'none' to clear)",
            default=current_banner or "",
            placeholder="https://example.com/banner.png or none",
            required=False,
        )
        self.add_item(self.msg_input)
        self.add_item(self.banner_input)

    async def on_submit(self, interaction: discord.Interaction):
        gdata = storage.get_guild(interaction.guild.id)
        gdata[self.target]["message"] = self.msg_input.value.strip()
        bval = self.banner_input.value.strip()
        gdata[self.target]["banner_url"] = None if (not bval or bval.lower() == "none") else bval
        storage.update_guild(interaction.guild.id, gdata)

        preview = format_greet_message(gdata[self.target]["message"], interaction.user)
        await interaction.response.send_message(
            view=V2ResponseView(
                title=f"<a:Check_mark:1584887924489461831> {'Welcome' if self.target == 'welcomer' else 'Boost Greet'} Message Saved",
                body=f"**Live Preview:**\n{preview}\n\n{VARIABLES_HELP}",
                banner_url=gdata[self.target]["banner_url"],
            ),
            ephemeral=True,
        )


class GreetEditorView(ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        edit_welcome = ui.Button(label="Edit Welcome Message", style=discord.ButtonStyle.primary, custom_id="breeze:greet:edit_welcome")
        edit_boost = ui.Button(label="Edit Boost Greet Message", style=discord.ButtonStyle.primary, custom_id="breeze:greet:edit_boost")
        test_welcome = ui.Button(label="Test Welcome Preview", style=discord.ButtonStyle.secondary, custom_id="breeze:greet:test_welcome")
        test_boost = ui.Button(label="Test Boost Preview", style=discord.ButtonStyle.secondary, custom_id="breeze:greet:test_boost")

        edit_welcome.callback = self._edit_welcome
        edit_boost.callback = self._edit_boost
        test_welcome.callback = self._test_welcome
        test_boost.callback = self._test_boost

        self.add_item(
            build_v2_container(
                title="<a:Memo:1584887694545129622> Greet Message Editor",
                body=f"Use the buttons below to edit or preview your Welcome and Boost Greet messages.\n\n{VARIABLES_HELP}",
                action_rows=[ui.ActionRow(edit_welcome, edit_boost, test_welcome, test_boost)],
            )
        )

    async def _edit_welcome(self, interaction: discord.Interaction):
        cfg = storage.get_guild(interaction.guild.id)["welcomer"]
        await interaction.response.send_modal(GreetEditModal("welcomer", cfg["message"], cfg.get("banner_url")))

    async def _edit_boost(self, interaction: discord.Interaction):
        cfg = storage.get_guild(interaction.guild.id)["boostgreet"]
        await interaction.response.send_modal(GreetEditModal("boostgreet", cfg["message"], cfg.get("banner_url")))

    async def _test_welcome(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        cfg = storage.get_guild(interaction.guild.id)["welcomer"]
        rendered = format_greet_message(cfg["message"], interaction.user)
        await interaction.followup.send(
            view=V2ResponseView("<a:Waving_hand:1584887648189816885> Welcome Preview", rendered, banner_url=cfg.get("banner_url")),
            ephemeral=True,
        )

    async def _test_boost(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        cfg = storage.get_guild(interaction.guild.id)["boostgreet"]
        rendered = format_greet_message(cfg["message"], interaction.user)
        await interaction.followup.send(
            view=V2ResponseView("<a:Rocket:1584887716355641354> Boost Preview", rendered, banner_url=cfg.get("banner_url")),
            ephemeral=True,
        )


class WelcomerCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="welcomer", description="Configure the server welcome message.")
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(message="Custom welcome message (supports variables and \n)", channel="Target channel", banner="Optional banner image")
    async def welcomer(
        self,
        interaction: discord.Interaction,
        message: str,
        channel: discord.TextChannel,
        banner: Optional[discord.Attachment] = None,
    ):
        gdata = storage.get_guild(interaction.guild.id)
        gdata["welcomer"]["message"] = message
        gdata["welcomer"]["channel_id"] = channel.id
        gdata["welcomer"]["banner_url"] = banner.url if banner else gdata["welcomer"].get("banner_url")
        storage.update_guild(interaction.guild.id, gdata)

        preview = format_greet_message(message, interaction.user)
        await interaction.response.send_message(
            view=V2ResponseView(
                title="<a:Check_mark:1584887924489461831> Welcomer Configured",
                body=f"**Channel:** {channel.mention}\n\n**Preview:**\n{preview}",
                banner_url=gdata["welcomer"]["banner_url"],
            ),
            ephemeral=True,
        )

    @app_commands.command(name="boostgreet", description="Configure the server boost thank-you message.")
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(message="Custom boost message (supports variables and \n)", channel="Target channel", banner="Optional banner image")
    async def boostgreet(
        self,
        interaction: discord.Interaction,
        message: str,
        channel: discord.TextChannel,
        banner: Optional[discord.Attachment] = None,
    ):
        gdata = storage.get_guild(interaction.guild.id)
        gdata["boostgreet"]["message"] = message
        gdata["boostgreet"]["channel_id"] = channel.id
        gdata["boostgreet"]["banner_url"] = banner.url if banner else gdata["boostgreet"].get("banner_url")
        storage.update_guild(interaction.guild.id, gdata)

        preview = format_greet_message(message, interaction.user)
        await interaction.response.send_message(
            view=V2ResponseView(
                title="<a:Rocket:1584887716355641354> Boost Greet Configured",
                body=f"**Channel:** {channel.mention}\n\n**Preview:**\n{preview}",
                banner_url=gdata["boostgreet"]["banner_url"],
            ),
            ephemeral=True,
        )

    @app_commands.command(name="greetmsg", description="Open the interactive Greet Message Editor.")
    @app_commands.default_permissions(administrator=True)
    async def greetmsg(self, interaction: discord.Interaction):
        await interaction.response.send_message(view=GreetEditorView(), ephemeral=True)

    @app_commands.command(name="testgreet", description="Send a live test welcome message to the configured channel (or here).")
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(channel="Optional target channel override")
    async def testgreet(self, interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return
        cfg = storage.get_guild(interaction.guild.id)["welcomer"]
        target_id = channel.id if channel else cfg.get("channel_id")
        target_channel = interaction.guild.get_channel(int(target_id)) if target_id else interaction.channel
        if not isinstance(target_channel, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message(
                view=V2ResponseView("<a:Cross_mark:1584887911466139679> No Channel", "Set a welcomer channel first or pick one."),
                ephemeral=True,
            )
        rendered = format_greet_message(cfg["message"], interaction.user)
        await target_channel.send(
            view=V2ResponseView(
                title=f"<a:Waving_hand:1584887648189816885> Welcome to {interaction.guild.name}!",
                body=rendered,
                banner_url=cfg.get("banner_url"),
            )
        )
        await interaction.response.send_message(
            view=V2ResponseView("<a:Check_mark:1584887924489461831> Test Sent", f"Sent test welcome message to {target_channel.mention}."),
            ephemeral=True,
        )

    @app_commands.command(name="testboostgreet", description="Send a live test boost greet message to the configured channel (or here).")
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(channel="Optional target channel override")
    async def testboostgreet(self, interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return
        cfg = storage.get_guild(interaction.guild.id)["boostgreet"]
        target_id = channel.id if channel else cfg.get("channel_id")
        target_channel = interaction.guild.get_channel(int(target_id)) if target_id else interaction.channel
        if not isinstance(target_channel, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message(
                view=V2ResponseView("<a:Cross_mark:1584887911466139679> No Channel", "Set a boost greet channel first or pick one."),
                ephemeral=True,
            )
        rendered = format_greet_message(cfg["message"], interaction.user)
        await target_channel.send(
            view=V2ResponseView(
                title="<a:Rocket:1584887716355641354> New Server Boost!",
                body=rendered,
                banner_url=cfg.get("banner_url"),
            )
        )
        await interaction.response.send_message(
            view=V2ResponseView("<a:Check_mark:1584887924489461831> Test Sent", f"Sent test boost greet to {target_channel.mention}."),
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        cfg = storage.get_guild(member.guild.id)["welcomer"]
        cid = cfg.get("channel_id")
        if not cid:
            return
        channel = member.guild.get_channel(int(cid))
        if isinstance(channel, discord.TextChannel):
            rendered = format_greet_message(cfg["message"], member)
            await channel.send(
                view=V2ResponseView(
                    title=f"<a:Waving_hand:1584887648189816885> Welcome to {member.guild.name}!",
                    body=rendered,
                    banner_url=cfg.get("banner_url"),
                )
            )

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if before.premium_since is None and after.premium_since is not None:
            await self._send_boost_greet(after)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.guild and message.type == discord.MessageType.premium_guild_subscription:
            if isinstance(message.author, discord.Member):
                await self._send_boost_greet(message.author)

    async def _send_boost_greet(self, member: discord.Member):
        cfg = storage.get_guild(member.guild.id)["boostgreet"]
        cid = cfg.get("channel_id")
        if not cid:
            return
        channel = member.guild.get_channel(int(cid))
        if isinstance(channel, discord.TextChannel):
            rendered = format_greet_message(cfg["message"], member)
            await channel.send(
                view=V2ResponseView(
                    title="<a:Rocket:1584887716355641354> New Server Boost!",
                    body=rendered,
                    banner_url=cfg.get("banner_url"),
                )
            )


async def setup(bot: commands.Bot):
    await bot.add_cog(WelcomerCog(bot))

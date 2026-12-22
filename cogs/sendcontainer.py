from typing import Optional
import discord
from discord import app_commands
from discord.ext import commands
from ui_components import V2ResponseView, normalize_banner_url


class SendCog(commands.GroupCog, group_name="send"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(
        name="container",
        description="Send a Components V2 container message with optional banner.",
    )
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.describe(
        message="Message inside the container (supports \n and #, ## headers)",
        banner="Optional banner image attachment",
    )
    async def container(
        self,
        interaction: discord.Interaction,
        message: str,
        banner: Optional[discord.Attachment] = None,
    ):
        target = interaction.channel
        if not isinstance(target, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message(
                view=V2ResponseView(
                    title="<a:01_cross:1584989113860231338> Invalid Channel",
                    body="Cannot send a container in this channel type.",
                ),
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        rendered = message.replace(r"\n", "\n")
        banner_url = normalize_banner_url(banner.url) if banner else None

        try:
            view = discord.ui.LayoutView(timeout=None)
            children = [
                discord.ui.TextDisplay(rendered if rendered else "\u200b"),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            ]
            if banner_url and (
                banner_url.startswith("http://")
                or banner_url.startswith("https://")
                or banner_url.startswith("attachment://")
            ):
                children.append(discord.ui.MediaGallery(discord.MediaGalleryItem(media=banner_url)))
            children.append(discord.ui.TextDisplay("-# Breeze Cloud™"))
            view.add_item(discord.ui.Container(*children))
            await target.send(view=view)
        except discord.HTTPException as exc:
            return await interaction.followup.send(
                view=V2ResponseView(
                    title="<a:01_cross:1584989113860231338> Send Failed",
                    body=f"Could not send container: `{exc}`",
                ),
                ephemeral=True,
            )

        await interaction.followup.send(
            view=V2ResponseView(
                title="<a:02_check:1584989118734147615> Container Sent",
                body=f"Posted container in {target.mention}.",
            ),
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(SendCog(bot))

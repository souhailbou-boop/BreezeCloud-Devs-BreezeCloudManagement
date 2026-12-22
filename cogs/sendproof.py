import discord
from discord import app_commands
from discord.ext import commands
from ui_components import V2ResponseView, normalize_banner_url

SPARKLES_EMOJI = "<a:04_sparkles:1584989108390990058>"


class SendProofCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(
        name="sendproof",
        description="Send a proof message with an image underneath.",
    )
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.describe(
        message="Proof message text (supports \n)",
        image="Proof image attachment",
    )
    async def sendproof(
        self,
        interaction: discord.Interaction,
        message: str,
        image: discord.Attachment,
    ):
        target = interaction.channel
        if not isinstance(target, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message(
                view=V2ResponseView(
                    title="<a:01_cross:1584989113860231338> Invalid Channel",
                    body="Cannot send a proof in this channel type.",
                ),
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        rendered = message.replace(r"\n", "\n")
        image_url = normalize_banner_url(image.url)

        try:
            view = discord.ui.LayoutView(timeout=None)
            children = [
                discord.ui.TextDisplay(f"{SPARKLES_EMOJI} {rendered}"),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            ]
            if image_url:
                children.append(discord.ui.MediaGallery(discord.MediaGalleryItem(media=image_url)))
            children.append(discord.ui.TextDisplay("-# Breeze Cloud™"))
            view.add_item(discord.ui.Container(*children))
            await target.send(view=view)
        except discord.HTTPException as exc:
            return await interaction.followup.send(
                view=V2ResponseView(
                    title="<a:01_cross:1584989113860231338> Send Failed",
                    body=f"Could not send proof: `{exc}`",
                ),
                ephemeral=True,
            )

        await interaction.followup.send(
            view=V2ResponseView(
                title=f"{SPARKLES_EMOJI} Proof Sent",
                body=f"Posted proof in {target.mention}.",
            ),
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(SendProofCog(bot))

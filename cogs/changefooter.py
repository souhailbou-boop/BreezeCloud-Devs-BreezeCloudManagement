import discord
from discord import app_commands
from discord.ext import commands
import storage
from config import FOOTER_TEXT
from ui_components import V2ResponseView

GEAR_EMOJI = "<a:gear:1585143149213388901>"
CROSS_EMOJI = "<a:01_cross:1584989113860231338>"


class ChangeFooterCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(
        name="changefooter",
        description="Change the bot footer text for this server only.",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(newfooter="New footer text for this server (use 'reset' to restore default)")
    async def changefooter(self, interaction: discord.Interaction, newfooter: str):
        if not interaction.guild:
            return await interaction.response.send_message(
                view=V2ResponseView(f"{CROSS_EMOJI} Server Only", "Run `/changefooter` inside a server."),
                ephemeral=True,
            )

        cleaned = newfooter.strip()
        if not cleaned:
            return await interaction.response.send_message(
                view=V2ResponseView(f"{CROSS_EMOJI} Invalid Footer", "Please provide a non-empty footer text."),
                ephemeral=True,
            )

        gdata = storage.get_guild(interaction.guild.id)
        if cleaned.lower() == "reset":
            gdata["footer_text"] = None
            storage.update_guild(interaction.guild.id, gdata)
            applied = FOOTER_TEXT
            body = f"Server footer reset to default:\n`{applied}`"
        else:
            formatted = cleaned if cleaned.startswith("-# ") else f"-# {cleaned}"
            gdata["footer_text"] = formatted
            storage.update_guild(interaction.guild.id, gdata)
            applied = formatted
            body = f"Server footer updated for **{interaction.guild.name}** only:\n{applied}"

        await interaction.response.send_message(
            view=V2ResponseView(
                title=f"{GEAR_EMOJI} Footer Updated",
                body=body,
                guild_id=interaction.guild.id,
            ),
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(ChangeFooterCog(bot))

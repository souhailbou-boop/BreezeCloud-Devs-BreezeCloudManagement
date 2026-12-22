import re
import aiohttp
import discord
from discord import app_commands
from discord.ext import commands
import storage
from ui_components import V2ResponseView

EMOJI_REGEX = re.compile(r"<(a?):([a-zA-Z0-9_]+):(\d+)>")


class StealEmojiCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="stealemoji", description="Steal one or more custom emojis and upload them to this server.")
    @app_commands.default_permissions(manage_expressions=True)
    @app_commands.describe(emoji="Custom emoji(s) to steal (space-separated)")
    async def stealemoji(self, interaction: discord.Interaction, emoji: str):
        matches = EMOJI_REGEX.findall(emoji)
        if not matches:
            return await interaction.response.send_message(
                view=V2ResponseView(
                    title="<a:Cross_mark:1584887911466139679> Invalid Emoji",
                    body="Please provide valid custom Discord emoji(s) like `<:name:id>` or `<a:name:id>`.",
                ),
                ephemeral=True,
            )

        await interaction.response.defer()
        gdata = storage.get_guild(interaction.guild.id)
        results = []
        last_url = None

        async with aiohttp.ClientSession() as session:
            for animated_flag, orig_name, emoji_id in matches:
                is_animated = bool(animated_flag)
                ext = "gif" if is_animated else "png"
                url = f"https://cdn.discordapp.com/emojis/{emoji_id}.{ext}?size=128&quality=lossless"
                last_url = url

                async with session.get(url) as resp:
                    if resp.status != 200:
                        continue
                    img_bytes = await resp.read()

                count = int(gdata.get("stealemoji_counter", 0)) + 1
                gdata["stealemoji_counter"] = count
                suffix = f"_breezesteal_{count}"
                safe_name = re.sub(r"[^a-zA-Z0-9_]", "_", orig_name)
                new_name = (safe_name[: max(1, 32 - len(suffix))] + suffix)[:32]

                created = await interaction.guild.create_custom_emoji(
                    name=new_name,
                    image=img_bytes,
                    reason=f"Stolen by {interaction.user} via /stealemoji",
                )
                raw_fmt = f"<a:{created.name}:{created.id}>" if created.animated else f"<:{created.name}:{created.id}>"
                results.append(f"{raw_fmt} — **{created.name}** (`{raw_fmt}`)")

        storage.update_guild(interaction.guild.id, gdata)

        if not results:
            return await interaction.followup.send(
                view=V2ResponseView("<a:Cross_mark:1584887911466139679> Failed", "Could not download or upload the provided emoji(s).")
            )

        await interaction.followup.send(
            view=V2ResponseView(
                title="<a:Sparkles:1584887963538423819> Emoji Stolen",
                body="\n".join(results),
                banner_url=last_url,
            )
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(StealEmojiCog(bot))

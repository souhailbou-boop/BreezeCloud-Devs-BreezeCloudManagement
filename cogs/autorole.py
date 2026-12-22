import discord
from discord import app_commands
from discord.ext import commands
import storage
from ui_components import V2ResponseView


class AutoroleCog(commands.GroupCog, group_name="autorole"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="add", description="Add a role to be automatically assigned on member join.")
    @app_commands.default_permissions(manage_roles=True)
    async def add_role(self, interaction: discord.Interaction, role: discord.Role):
        if role.is_default() or role.managed:
            return await interaction.response.send_message(
                view=V2ResponseView("<a:Cross_mark:1584887911466139679> Invalid Role", "You cannot add `@everyone` or a managed integration role."),
                ephemeral=True,
            )
        if role >= interaction.guild.me.top_role:
            return await interaction.response.send_message(
                view=V2ResponseView("<a:Cross_mark:1584887911466139679> Role Hierarchy Error", "That role must be below my highest role."),
                ephemeral=True,
            )
        gdata = storage.get_guild(interaction.guild.id)
        roles = gdata.setdefault("autoroles", [])
        if role.id not in roles:
            roles.append(role.id)
            storage.update_guild(interaction.guild.id, gdata)
        active = ", ".join(f"<@&{rid}>" for rid in roles) or "None"
        await interaction.response.send_message(
            view=V2ResponseView(
                title="<a:Check_mark:1584887924489461831> Autorole Added",
                body=f"Added {role.mention} to autoroles.\n\n**Active Autoroles:** {active}",
            )
        )

    @app_commands.command(name="remove", description="Remove a role from the autorole list.")
    @app_commands.default_permissions(manage_roles=True)
    async def remove_role(self, interaction: discord.Interaction, role: discord.Role):
        gdata = storage.get_guild(interaction.guild.id)
        roles = gdata.setdefault("autoroles", [])
        if role.id in roles:
            roles.remove(role.id)
            storage.update_guild(interaction.guild.id, gdata)
        active = ", ".join(f"<@&{rid}>" for rid in roles) or "None"
        await interaction.response.send_message(
            view=V2ResponseView(
                title="<a:Wastebasket:1584887943150178434> Autorole Removed",
                body=f"Removed {role.mention} from autoroles.\n\n**Remaining Active Autoroles:** {active}",
            )
        )

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        gdata = storage.get_guild(member.guild.id)
        role_ids = gdata.get("autoroles", [])
        if not role_ids:
            return
        to_add = [member.guild.get_role(int(rid)) for rid in role_ids]
        valid = [r for r in to_add if r and r < member.guild.me.top_role]
        if valid:
            try:
                await member.add_roles(*valid, reason="Breeze Cloud™ Autorole")
            except (discord.Forbidden, discord.HTTPException):
                pass


async def setup(bot: commands.Bot):
    await bot.add_cog(AutoroleCog(bot))

import asyncio
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import discord
from discord.ext import commands
from config import TOKEN
import storage
from cogs.tickets import TicketControlsView, CloseConfirmView, TicketDashboardView, _build_panel_view
from cogs.welcomer import GreetEditorView


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, format, *args):
        return


def _start_health_server():
    port = int(os.getenv("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), _HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


class BreezeCloudBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        extensions = [
            "cogs.tickets",
            "cogs.welcomer",
            "cogs.autorole",
            "cogs.stealemoji",
            "cogs.sendcontainer",
            "cogs.sendproof",
            "cogs.reactionrole",
            "cogs.changefooter",
            "cogs.giveaways",
        ]
        for ext in extensions:
            await self.load_extension(ext)

        # Register persistent timeout=None Components V2 views
        self.add_view(TicketControlsView())
        self.add_view(CloseConfirmView())
        self.add_view(GreetEditorView())

        for gid in storage.get_all_guild_ids():
            self.add_view(TicketDashboardView(self, gid))
            self.add_view(_build_panel_view(gid))

        await self.tree.sync()
        print("Slash commands synced and persistent views registered.")

    async def on_ready(self):
        print(f"Logged in as {self.user} (ID: {self.user.id})")


async def main():
    if not TOKEN:
        raise RuntimeError("DISCORD_TOKEN environment variable is not set.")
    _start_health_server()
    bot = BreezeCloudBot()
    async with bot:
        await bot.start(TOKEN)


if __name__ == "__main__":
    asyncio.run(main())

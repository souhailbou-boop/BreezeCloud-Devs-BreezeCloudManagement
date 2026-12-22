# Breeze Cloud™ Discord Bot

A production-ready Discord bot built with `discord.py>=2.6.0` using **100% Discord Components V2** (`LayoutView`, `Container`, `TextDisplay`, `Separator`, `MediaGallery`, `ActionRow`, `Button`, `Select`) — zero legacy `discord.Embed` objects anywhere.

## Features
- **Ticket System** (`/ticket-setup`, `/ticket-edit`): Live editable panel, empty-by-default options, Select/Button mode toggle, multi-role support, category override, persistent Claim/Add/Remove/Close controls with `.txt` transcripts.
- **Welcomer & Boost Greet** (`/welcomer`, `/boostgreet`, `/greetmsg`): Full variable support, optional banners, interactive editor & live preview.
- **Autorole** (`/autorole add`, `/autorole remove`): Multi-role automatic assignment on join.
- **Emoji Stealer** (`/stealemoji`): Static & animated custom emoji stealing with `{name}_breezesteal_{count}` naming and Components V2 preview.
- **Persistent Storage**: JSON database in `data/database.json` with atomic writes.

## Hosting on Render via GitHub
1. Push this repository to **GitHub**.
2. In **Render**, click **New + → Background Worker** (or Blueprint using `render.yaml`).
3. Connect your GitHub repo.
4. Set:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python main.py`
5. Add environment variable: `DISCORD_TOKEN` = your bot token.
6. In the **Discord Developer Portal**, enable **Server Members Intent** and **Message Content Intent**.

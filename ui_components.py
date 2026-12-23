from typing import List, Optional
import discord
from discord import ui
from discord.utils import MISSING
from config import FOOTER_TEXT
import storage


def normalize_banner_url(url: Optional[str]) -> Optional[str]:
    """Preserve GIF animation for Discord CDN / media proxy URLs."""
    if not url:
        return None
    cleaned = url.strip()
    if not (
        cleaned.startswith("http://")
        or cleaned.startswith("https://")
        or cleaned.startswith("attachment://")
    ):
        return None
    if ".gif" in cleaned.lower():
        cleaned = cleaned.replace("&format=webp", "").replace("?format=webp&", "?")
        cleaned = cleaned.replace("?format=webp", "")
        cleaned = cleaned.replace("&format=png", "").replace("?format=png&", "?")
        cleaned = cleaned.replace("?format=png", "")
    return cleaned


def build_v2_container(
    title: str,
    body: str,
    banner_url: Optional[str] = None,
    action_rows: Optional[List[ui.ActionRow]] = None,
    accent_color: Optional[int] = None,
    footer_text: Optional[str] = None,
    guild_id: Optional[int] = None,
) -> ui.Container:
    """
    Components V2 Visual Structure:
    1. Header (if non-empty) + Top Divider
    2. Main Content: TextDisplay
    3. Divider + Banner (underneath divider)
    4. Interactive Components (ActionRow(s): select menu / buttons)
    5. Footer Subtext (underneath select menu / buttons)
    """
    children: List[ui.Item] = []

    if title and title.strip():
        children.append(ui.TextDisplay(f"## {title}"))
        children.append(ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))

    children.append(ui.TextDisplay(body if body else "\u200b"))
    children.append(ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))

    safe_banner = normalize_banner_url(banner_url)
    if safe_banner:
        children.append(ui.MediaGallery(discord.MediaGalleryItem(media=safe_banner)))

    if action_rows:
        children.extend(action_rows)

    resolved_footer = footer_text or (storage.get_footer(guild_id) if guild_id else FOOTER_TEXT)
    children.append(ui.TextDisplay(resolved_footer))

    return ui.Container(*children, accent_color=accent_color if accent_color is not None else MISSING)


class V2ResponseView(ui.LayoutView):
    """Simple reusable timeout=None Components V2 LayoutView."""

    def __init__(
        self,
        title: str,
        body: str,
        banner_url: Optional[str] = None,
        action_rows: Optional[List[ui.ActionRow]] = None,
        accent_color: Optional[int] = None,
        footer_text: Optional[str] = None,
        guild_id: Optional[int] = None,
    ):
        super().__init__(timeout=None)
        self.add_item(
            build_v2_container(
                title=title,
                body=body,
                banner_url=banner_url,
                action_rows=action_rows,
                accent_color=accent_color,
                footer_text=footer_text,
                guild_id=guild_id,
            )
        )

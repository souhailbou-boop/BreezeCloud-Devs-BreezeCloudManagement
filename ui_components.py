from typing import List, Optional
import discord
from discord import ui
from discord.utils import MISSING
from config import FOOTER_TEXT


def build_v2_container(
    title: str,
    body: str,
    banner_url: Optional[str] = None,
    action_rows: Optional[List[ui.ActionRow]] = None,
    accent_color: Optional[int] = None,
) -> ui.Container:
    """
    Mandatory Components V2 Visual Structure:
    1. Big Header: TextDisplay("## {Header Title}")
    2. Top Divider: Separator(visible=True, spacing=SeparatorSpacing.small)
    3. Main Content: TextDisplay("{Body Text / Details}")
    4. Banner / Gallery (Optional): MediaGallery
    5. Bottom Divider: Separator(visible=True, spacing=SeparatorSpacing.small)
    6. Footer Subtext: TextDisplay("-# Breeze Cloud™")
    7. Interactive Components (Optional): ActionRow(s)
    """
    children: List[ui.Item] = [
        ui.TextDisplay(f"## {title}"),
        ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        ui.TextDisplay(body if body else "\u200b"),
    ]

    if banner_url and (banner_url.startswith("http://") or banner_url.startswith("https://") or banner_url.startswith("attachment://")):
        children.append(ui.MediaGallery(discord.MediaGalleryItem(banner_url)))

    children.append(ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
    children.append(ui.TextDisplay(FOOTER_TEXT))

    if action_rows:
        children.extend(action_rows)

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
    ):
        super().__init__(timeout=None)
        self.add_item(
            build_v2_container(
                title=title,
                body=body,
                banner_url=banner_url,
                action_rows=action_rows,
                accent_color=accent_color,
            )
        )

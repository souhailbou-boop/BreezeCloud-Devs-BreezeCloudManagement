import json
import os
import threading
from typing import Any, Dict
from config import DATA_DIR, DATA_FILE

_lock = threading.Lock()


def _default_guild_data() -> Dict[str, Any]:
    return {
        "tickets": {
            "panel_channel_id": None,
            "panel_message_id": None,
            "log_channel_id": None,
            "category_id": None,
            "title": "Support Tickets",
            "description": "Select an option below to open a private support ticket.",
            "banner_url": None,
            "mode": "select",  # "select" or "buttons"
            "support_roles": [],
            "options": [],  # Strictly empty by default per specification
            "active_tickets": {},  # channel_id (str) -> ticket metadata
            "counter": 0,
        },
        "welcomer": {
            "channel_id": None,
            "message": "Welcome to **{server}**, {user}! You are member **{membercount_ordinal}**.",
            "banner_url": None,
        },
        "boostgreet": {
            "channel_id": None,
            "message": "Thank you for boosting **{server}**, {booster}! We now have **{boost_count}** boosts (Tier {boost_tier}).",
            "banner_url": None,
        },
        "autoroles": [],
        "reactionroles": [],
        "stealemoji_counter": 0,
        "footer_text": None,
        "giveaways": {},
    }


def _load_all() -> Dict[str, Any]:
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(DATA_FILE):
        return {"guilds": {}}
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"guilds": {}}


def _save_all(data: Dict[str, Any]) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp_path = DATA_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, DATA_FILE)


def get_guild(guild_id: int) -> Dict[str, Any]:
    with _lock:
        data = _load_all()
        gid = str(guild_id)
        if gid not in data.setdefault("guilds", {}):
            data["guilds"][gid] = _default_guild_data()
            _save_all(data)
        return data["guilds"][gid]


def update_guild(guild_id: int, guild_data: Dict[str, Any]) -> None:
    with _lock:
        data = _load_all()
        data.setdefault("guilds", {})[str(guild_id)] = guild_data
        _save_all(data)


def get_all_guild_ids() -> list[int]:
    with _lock:
        data = _load_all()
        return [int(gid) for gid in data.get("guilds", {}).keys()]


def get_footer(guild_id: int | None) -> str:
    from config import FOOTER_TEXT
    if not guild_id:
        return FOOTER_TEXT
    gdata = get_guild(guild_id)
    custom = (gdata.get("footer_text") or "").strip()
    return custom if custom else FOOTER_TEXT

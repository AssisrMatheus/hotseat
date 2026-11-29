"""Profile pictures from the Steam Points Shop's avatar catalogue (the store's animated avatars).

The catalogue comes from Steam's public `ILoyaltyRewardsService/QueryRewardItems` web API, item
class 15 (animated avatar). The API pages by cursor but ignores search terms, so Hotseat fetches
the whole catalogue (a few thousand items, four requests), caches it for a week, and searches it
locally. Avatars from games installed on this machine come first.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import TypedDict

from .errors import HotseatError
from .tls import system_context

logger = logging.getLogger("hotseat")

API_URL = "https://api.steampowered.com/ILoyaltyRewardsService/QueryRewardItems/v1/"
IMAGE_BASE = "https://shared.fastly.steamstatic.com/community_assets/images/items/"
ANIMATED_AVATAR_CLASS = 15
PAGE_SIZE = 1000
MAX_PAGES = 20
REQUEST_TIMEOUT_SECONDS = 30
CACHE_MAX_AGE_SECONDS = 7 * 24 * 3600
SEARCH_LIMIT_MAX = 120
USER_AGENT = "Hotseat (Decky plugin)"


class AvatarError(HotseatError):
    name = "AvatarError"


class Avatar(TypedDict):
    id: str
    title: str
    appid: str
    url: str  # animated (gif)
    still: str  # static (jpg)


def is_steam_avatar_url(url: str) -> bool:
    """Profiles may only point at Steam's own avatar images, never an arbitrary URL."""
    return url == "" or (url.startswith(IMAGE_BASE) and ".." not in url)


def _fetch_page(cursor: str) -> dict[str, object]:
    params = {"community_item_classes[0]": str(ANIMATED_AVATAR_CLASS), "count": str(PAGE_SIZE)}
    if cursor:
        params["cursor"] = cursor
    request = urllib.request.Request(f"{API_URL}?{urllib.parse.urlencode(params)}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS, context=system_context()) as response:  # noqa: S310 -- fixed https URL
        payload = json.load(response)
    inner = payload.get("response") if isinstance(payload, dict) else None
    if not isinstance(inner, dict):
        raise AvatarError("Steam returned an unexpected avatar list.")
    return inner


def _parse(definition: object) -> Avatar | None:
    if not isinstance(definition, dict):
        return None
    data = definition.get("community_item_data")
    if not isinstance(data, dict):
        return None
    appid = str(definition.get("appid", ""))
    small = data.get("item_image_small")
    large = data.get("item_image_large")
    if not appid.isdigit() or not isinstance(small, str) or "/" in small:
        return None
    still = large if isinstance(large, str) and "/" not in large else small
    return Avatar(
        id=str(definition.get("defid", "")),
        title=str(data.get("item_title") or data.get("item_name") or ""),
        appid=appid,
        url=f"{IMAGE_BASE}{appid}/{small}",
        still=f"{IMAGE_BASE}{appid}/{still}",
    )


def fetch_catalogue() -> list[Avatar]:
    avatars: list[Avatar] = []
    cursor = ""
    for _ in range(MAX_PAGES):
        page = _fetch_page(cursor)
        definitions = page.get("definitions")
        for definition in definitions if isinstance(definitions, list) else []:
            avatar = _parse(definition)
            if avatar is not None:
                avatars.append(avatar)
        next_cursor = page.get("next_cursor")
        if not isinstance(next_cursor, str) or not next_cursor or next_cursor == cursor:
            break
        cursor = next_cursor
    return avatars


def load_catalogue(cache_dir: Path) -> list[Avatar]:
    """The cached catalogue, refreshed when older than a week. A stale cache beats no avatars when
    Steam can't be reached."""
    cache = cache_dir / "avatars.json"
    fresh = cache.exists() and time.time() - cache.stat().st_mtime < CACHE_MAX_AGE_SECONDS
    if not fresh:
        try:
            avatars = fetch_catalogue()
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(avatars), encoding="utf-8")
            return avatars
        except (OSError, ValueError, AvatarError) as error:
            if not cache.exists():
                raise AvatarError(f"Couldn't load Steam's avatars: {error}") from error
            logger.warning("avatar refresh failed, using the cached list: %s", error)
    loaded: list[Avatar] = json.loads(cache.read_text(encoding="utf-8"))
    return loaded


def search(
    catalogue: list[Avatar], query: str, preferred_appids: set[str], offset: int, limit: int
) -> tuple[list[Avatar], int]:
    """Avatars whose title contains every word of `query`; preferred games' avatars first."""
    words = query.lower().split()
    matches = [a for a in catalogue if all(word in a["title"].lower() for word in words)]
    matches.sort(key=lambda a: (a["appid"] not in preferred_appids, a["title"].lower()))
    limit = max(1, min(limit, SEARCH_LIMIT_MAX))
    return matches[offset : offset + limit], len(matches)

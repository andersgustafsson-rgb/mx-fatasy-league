"""Latest MX-Fantasy Podd episode via Spotify embed (no API key).

The show embed page ships __NEXT_DATA__ with the newest episode id + release date.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Any

MX_FANTASY_PODCAST_SHOW_ID = "5JHTr7FG4ExwYCsV7R8bbl"
_EMBED_URL = f"https://open.spotify.com/embed/show/{MX_FANTASY_PODCAST_SHOW_ID}"

_CACHE_TTL = 900.0
_cache: tuple[float, dict[str, Any] | None] | None = None

_NEXT_DATA_RE = re.compile(
    r'<script id="__NEXT_DATA__" type="application/json">(.+?)</script>',
    re.DOTALL,
)


def invalidate_podcast_latest_cache() -> None:
    global _cache
    _cache = None


def _fetch_embed_html() -> str:
    req = urllib.request.Request(
        _EMBED_URL,
        headers={
            "User-Agent": "MXFantasyPodcastHint/1.0 (+https://mx-fantasy.se)",
            "Accept": "text/html",
        },
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _entity_from_next_data(html: str) -> dict[str, Any] | None:
    m = _NEXT_DATA_RE.search(html)
    if not m:
        return None
    data = json.loads(m.group(1))
    state = (
        data.get("props", {})
        .get("pageProps", {})
        .get("state", {})
        .get("data", {})
    )
    entity = state.get("entity")
    if isinstance(entity, dict):
        return entity
    return None


def build_podcast_latest_payload() -> dict[str, Any] | None:
    """Return latest episode metadata or None if Spotify layout changes / fetch fails."""
    try:
        html = _fetch_embed_html()
        entity = _entity_from_next_data(html)
        if not entity or (entity.get("type") or "").lower() != "episode":
            return None

        episode_id = (entity.get("id") or "").strip()
        if not episode_id:
            return None

        rd = entity.get("releaseDate") or {}
        published_at = (rd.get("isoString") or rd.get("iso_string") or "").strip()
        title = (entity.get("name") or entity.get("title") or "").strip()
        duration_ms = entity.get("duration")
        duration_sec = int(duration_ms) // 1000 if isinstance(duration_ms, (int, float)) else None

        return {
            "showId": MX_FANTASY_PODCAST_SHOW_ID,
            "episodeId": episode_id,
            "title": title,
            "publishedAt": published_at,
            "durationSec": duration_sec,
            "episodeUrl": f"https://open.spotify.com/episode/{episode_id}",
            "showUrl": f"https://open.spotify.com/show/{MX_FANTASY_PODCAST_SHOW_ID}",
        }
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
        print(f"podcast_spotify_latest: {e}")
        return None


def get_podcast_latest_payload(*, force_refresh: bool = False) -> dict[str, Any] | None:
    global _cache
    now = time.time()
    if (
        not force_refresh
        and _cache is not None
        and now < _cache[0]
    ):
        return _cache[1]

    payload = build_podcast_latest_payload()
    _cache = (now + _CACHE_TTL, payload)
    return payload
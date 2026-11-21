"""Play a song on Spotify or YouTube Music: find the TOP search result on that platform and give back the link that opens it in Chrome.

YouTube Music: the first video of YouTube's own search results, opened on music.youtube.com (it starts playing).
Spotify: the first track/album/playlist/artist page the web search finds on open.spotify.com (Spotify's own search needs a sign-in, so a public
search engine is the way to the top hit); if nothing is found, Spotify's own search page is opened instead.
Everything goes through assistant.web, so only public https sites are ever contacted."""
import json
import re
from urllib.parse import quote, quote_plus

from assistant.web import WebError, _get, search_web

YOUTUBE_PAGE_BYTES = 3_000_000       # YouTube's results data sits late in a very large page

PLATFORMS = {"spotify": "Spotify", "youtube music": "YouTube Music"}
_ALIASES = {"spotify": "spotify", "youtube music": "youtube music", "yt music": "youtube music", "you tube music": "youtube music", "youtube": "youtube music",
            "you tube": "youtube music", "ytm": "youtube music"}
_VIDEO = re.compile(r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"')
_TITLE = re.compile(r'"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"')
_SPOTIFY = re.compile(r"^https://open\.spotify\.com/(?:intl-[a-z]+/)?(track|album|playlist|artist)/([A-Za-z0-9]{10,30})")


def platform_for(spoken: str, default: str = "spotify") -> str:
    """"on youtube music" / "using Spotify" -> a platform key; anything else -> the default."""
    return _ALIASES.get(re.sub(r"\s+", " ", (spoken or "").lower()).strip(), default)


def youtube_music_link(query: str, fetch=_get):
    """(link, title) for the top YouTube result, or (search page link, "") when the results could not be read."""
    search = f"https://music.youtube.com/search?q={quote_plus(query)}"
    try:
        html, _ = fetch(f"https://www.youtube.com/results?search_query={quote_plus(query)}", max_bytes=YOUTUBE_PAGE_BYTES)
    except WebError:
        return search, ""
    m = _VIDEO.search(html)
    if not m:
        return search, ""
    title = ""
    t = _TITLE.search(html, m.end())
    if t:
        try:
            title = json.loads(f'"{t.group(1)}"')
        except ValueError:
            title = t.group(1)
    return f"https://music.youtube.com/watch?v={m.group(1)}", title


def spotify_link(query: str, search=search_web):
    """(link, title) for the top Spotify hit, or (Spotify's search page, "")."""
    fallback = f"https://open.spotify.com/search/{quote(query)}"
    found = {}
    for q in (f"{query} spotify track", f"open.spotify.com {query}", f"site:open.spotify.com {query}"):
        try:
            hits = search(q, limit=10)
        except WebError:
            continue
        for hit in hits:
            m = _SPOTIFY.match(hit["url"])
            if m:
                found.setdefault(m.group(1), (f"https://open.spotify.com/{m.group(1)}/{m.group(2)}", hit["title"]))
        if "track" in found:
            break
    for kind in ("track", "album", "playlist", "artist"):                         # a track first; then an album, playlist or artist
        if kind in found:
            return found[kind]
    return fallback, ""


def music_link(query: str, platform: str, fetch=_get, search=search_web):
    """(link, title, platform name) for "play <query> on <platform>"."""
    query = " ".join(query.split())[:150]
    if not query:
        raise WebError("What should I play?")
    if platform == "youtube music":
        link, title = youtube_music_link(query, fetch)
    else:
        platform = "spotify"
        link, title = spotify_link(query, search)
    return link, title, PLATFORMS[platform]

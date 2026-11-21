"""Well-known websites, so "open YouTube" works even though YouTube is not an installed program."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Site:
    name: str
    url: str


_SITES = {
    "youtube": Site("YouTube", "https://www.youtube.com"), "youtubemusic": Site("YouTube Music", "https://music.youtube.com"),
    "google": Site("Google", "https://www.google.com"), "gmail": Site("Gmail", "https://mail.google.com"),
    "googlemaps": Site("Google Maps", "https://www.google.com/maps"), "maps": Site("Google Maps", "https://www.google.com/maps"),
    "googledrive": Site("Google Drive", "https://drive.google.com"), "drive": Site("Google Drive", "https://drive.google.com"),
    "googledocs": Site("Google Docs", "https://docs.google.com"), "docs": Site("Google Docs", "https://docs.google.com"),
    "googlesheets": Site("Google Sheets", "https://sheets.google.com"), "sheets": Site("Google Sheets", "https://sheets.google.com"),
    "googlecalendar": Site("Google Calendar", "https://calendar.google.com"), "calendar": Site("Google Calendar", "https://calendar.google.com"),
    "googletranslate": Site("Google Translate", "https://translate.google.com"), "translate": Site("Google Translate", "https://translate.google.com"),
    "github": Site("GitHub", "https://github.com"), "gitlab": Site("GitLab", "https://gitlab.com"),
    "stackoverflow": Site("Stack Overflow", "https://stackoverflow.com"), "reddit": Site("Reddit", "https://www.reddit.com"),
    "facebook": Site("Facebook", "https://www.facebook.com"), "instagram": Site("Instagram", "https://www.instagram.com"),
    "twitter": Site("X", "https://x.com"), "x": Site("X", "https://x.com"), "linkedin": Site("LinkedIn", "https://www.linkedin.com"),
    "whatsapp": Site("WhatsApp Web", "https://web.whatsapp.com"), "whatsappweb": Site("WhatsApp Web", "https://web.whatsapp.com"),
    "telegram": Site("Telegram Web", "https://web.telegram.org"), "discord": Site("Discord", "https://discord.com/app"),
    "teams": Site("Microsoft Teams", "https://teams.microsoft.com"), "microsoftteams": Site("Microsoft Teams", "https://teams.microsoft.com"),
    "netflix": Site("Netflix", "https://www.netflix.com"), "primevideo": Site("Prime Video", "https://www.primevideo.com"),
    "hotstar": Site("Hotstar", "https://www.hotstar.com"), "twitch": Site("Twitch", "https://www.twitch.tv"),
    "spotify": Site("Spotify", "https://open.spotify.com"), "amazon": Site("Amazon", "https://www.amazon.com"),
    "flipkart": Site("Flipkart", "https://www.flipkart.com"), "wikipedia": Site("Wikipedia", "https://en.wikipedia.org"),
    "chatgpt": Site("ChatGPT", "https://chatgpt.com"), "claude": Site("Claude", "https://claude.ai"),
    "gemini": Site("Gemini", "https://gemini.google.com"), "notion": Site("Notion", "https://www.notion.so"),
    "figma": Site("Figma", "https://www.figma.com"), "outlook": Site("Outlook", "https://outlook.live.com"),
    "pinterest": Site("Pinterest", "https://www.pinterest.com"), "news": Site("Google News", "https://news.google.com"),
    "weather": Site("Weather", "https://www.google.com/search?q=weather"),
}
_NOISE = re.compile(r"\b(?:website|web site|site|web app|app|dot com|\.com)\b")


def site_for(name: str):
    """The Site for a spoken name ("you tube", "youtube website", "git hub"), or None."""
    key = re.sub(r"[^a-z0-9]", "", _NOISE.sub("", name.lower()))
    return _SITES.get(key)

"""Channel discovery and stable identities for scheduled jobs."""
import random
import re
from urllib.parse import parse_qs, urlsplit



def channel_url(raw):
    raw = raw.strip()
    if raw.startswith("@"):
        raw = "https://www.youtube.com/" + raw
    link = urlsplit(raw if "://" in raw else "https://" + raw)
    path = link.path.rstrip("/")
    if link.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com"):
        if re.fullmatch(r"/(?:@[^/]+|(?:channel|user|c)/[^/]+)(?:/videos|/shorts)?", path):
            if not path.endswith(("/shorts", "/videos")):
                path += "/videos"
            return "https://www.youtube.com" + path
    if link.hostname in ("www.tiktok.com", "tiktok.com") and re.fullmatch(r"/@[\w.-]+", path):
        return "https://www.tiktok.com" + path
    raise ValueError("Enter a YouTube channel, its /shorts tab, or a TikTok profile.")


def video_key(url):
    link = urlsplit(url)
    host = link.hostname or ""
    if host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
        video_id = parse_qs(link.query).get("v", [""])[0]
        if host == "youtu.be" or link.path.startswith(("/shorts/", "/embed/")):
            video_id = link.path.rstrip("/").split("/")[-1]
        if video_id:
            return "yt:" + video_id
    if host == "tiktok.com" or host.endswith(".tiktok.com"):
        match = re.search(r"/video/(\d+)", link.path)
        if match:
            return "tt:" + match[1]
    return url


def short_form(url):
    link = urlsplit(url)
    host = link.hostname or ""
    return host == "tiktok.com" or host.endswith(".tiktok.com") or link.path.startswith("/shorts/")


def select_video(source, mode, seen, filters=None):
    import yt_dlp
    source = channel_url(source)
    options = dict(quiet=True, no_warnings=True, extract_flat=True, playlistend=100,
                   socket_timeout=15, retries=2, lazy_playlist=True)
    candidates = {}
    with yt_dlp.YoutubeDL(options) as client:
        feed = client.extract_info(source, download=False)
        for entry in (feed or {}).get("entries") or ():
            if not entry or not matches(entry, filters or {}) or entry.get("live_status") in ("is_live", "is_upcoming", "post_live"):
                continue
            if entry.get("availability") in ("private", "premium_only", "subscriber_only"):
                continue
            url = entry.get("webpage_url") or entry.get("url") or ""
            item_id = str(entry.get("id") or "")
            if source.startswith("https://www.youtube.com/") and re.fullmatch(r"[\w-]{11}", item_id):
                route = "shorts/" if source.endswith("/shorts") else "watch?v="
                url = "https://www.youtube.com/" + route + item_id
            elif source.startswith("https://www.tiktok.com/") and item_id.isdigit():
                url = source + "/video/" + item_id
            key = video_key(url)
            if not key.startswith(("yt:", "tt:")) or key in seen:
                continue
            if mode == "newest":
                return url
            candidates[key] = url
    return random.choice(list(candidates.values())) if candidates else None


def eligible(feed, now):
    if not feed["enabled"] or feed["due"] > now.timestamp():
        return False
    if feed.get("daily") and feed.get("day") == now.date().isoformat() and feed.get("count", 0) >= feed["daily"]:
        return False
    window = feed.get("window","any")
    if window == "any":
        return True
    start, end = map(int, window.split("-"))
    return start <= now.hour < end


def matches(entry, filters):
    title = (entry.get("title") or "").casefold()
    def terms(key):
        return [t.strip().casefold() for t in filters.get(key,"").split(",") if t.strip()]
    include = terms("include")
    if include and not any(t in title for t in include):
        return False
    if any(t in title for t in terms("exclude")):
        return False
    length = filters.get("length","all")
    duration = entry.get("duration")
    return length=="all" or (duration is not None and (duration <= 180) == (length=="short"))

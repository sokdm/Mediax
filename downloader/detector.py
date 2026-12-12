from urllib.parse import urlparse

PLATFORMS = {
    "tiktok.com": "TikTok",
    "instagram.com": "Instagram",
    "youtube.com": "YouTube",
    "youtu.be": "YouTube",
    "facebook.com": "Facebook",
    "fb.watch": "Facebook",
    "pinterest.com": "Pinterest",
    "pin.it": "Pinterest",
    "x.com": "X",
    "twitter.com": "X",
}


def detect_platform(url):
    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return None

        host = (parsed.hostname or "").lower()

        if not host:
            return None

        for domain, platform in PLATFORMS.items():
            if host == domain or host.endswith("." + domain):
                return platform

        return None

    except (ValueError, TypeError):
        return None

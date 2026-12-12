import ipaddress
import logging
import shutil
import socket
import subprocess
import tempfile

from pathlib import Path
from urllib.parse import urlsplit

import yt_dlp


logger = logging.getLogger("MediaX.Downloader")

MAX_FILES = 20
MAX_FILE_SIZE = 45 * 1024 * 1024
MAX_TOTAL_SIZE = 120 * 1024 * 1024

RENDER_COOKIES_FILE = Path("/etc/secrets/cookies.txt")
LOCAL_COOKIES_FILE = Path.home() / "cookies.txt"

COOKIES_FILE = (
    RENDER_COOKIES_FILE
    if RENDER_COOKIES_FILE.is_file()
    else LOCAL_COOKIES_FILE
)

MEDIA_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp", ".gif",
    ".mp4", ".mov", ".m4v", ".webm", ".mkv"
}


def validate_url(url):
    parsed = urlsplit(url)

    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only HTTP and HTTPS links are supported.")

    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Invalid URL.")

    try:
        addresses = socket.getaddrinfo(parsed.hostname, None)

        if not addresses:
            raise ValueError("Could not resolve website address.")

        for result in addresses:
            ip = ipaddress.ip_address(result[4][0])

            if not ip.is_global:
                raise ValueError("Website address is not allowed.")

    except socket.gaierror:
        raise ValueError("Could not resolve website address.")


def platform_name(url):
    host = (urlsplit(url).hostname or "").lower()

    if (
        host == "instagram.com"
        or host.endswith(".instagram.com")
        or host == "instagr.am"
    ):
        return "instagram"

    if host == "pin.it" or host.endswith(".pinterest.com"):
        return "pinterest"

    return "video"


def collect_files(folder):
    files = [
        p for p in folder.rglob("*")
        if (
            p.is_file()
            and p.suffix.lower() in MEDIA_EXTENSIONS
            and p.stat().st_size > 0
        )
    ]

    files.sort()

    if not files:
        raise ValueError("No downloadable media was found.")

    if len(files) > MAX_FILES:
        raise ValueError("Maximum of 20 files per link.")

    total = 0

    for file in files:
        size = file.stat().st_size

        if size > MAX_FILE_SIZE:
            raise ValueError("A media file exceeds the size limit.")

        total += size

        if total > MAX_TOTAL_SIZE:
            raise ValueError("Total download exceeds the size limit.")

    return files


def download_gallery(url, folder, platform):
    logger.info("Cookies file found: %s (%s)", COOKIES_FILE.is_file(), COOKIES_FILE)
    command = [
        "gallery-dl",
        "-D", str(folder),
        "--no-mtime",
        "--range", "1-20",
        "--sleep-request", "1",
        "-R", "2",
        "--http-timeout", "20",
    ]

    if platform == "instagram" and COOKIES_FILE.is_file():
        command += ["--cookies", str(COOKIES_FILE)]

    command.append(url)

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=240
        )

    except FileNotFoundError:
        raise RuntimeError("gallery-dl is not installed.")

    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"{platform.title()} download timed out. Try again."
        )

    try:
        files = collect_files(folder)

        return files, {
            "title": f"{platform.title()} media",
            "extractor": "gallery-dl"
        }

    except ValueError:
        error_text = (
            (result.stderr or "") + "\n" +
            (result.stdout or "")
        ).lower()

        if "401" in error_text or "unauthorized" in error_text:
            raise RuntimeError(
                f"{platform.title()} denied access to this post (401). "
                "Cookies may be missing or expired."
            )

        if "429" in error_text or "too many requests" in error_text:
            raise RuntimeError(
                f"{platform.title()} is temporarily limiting requests."
            )

        if result.returncode != 0:
            logger.warning(
                "%s gallery-dl failed with exit code %s",
                platform,
                result.returncode
            )

            raise RuntimeError(
                f"{platform.title()} could not download this link. "
                "The post may be unavailable or unsupported."
            )

        raise RuntimeError(
            f"{platform.title()} returned no downloadable media."
        )


def download_video(url, folder):
    options = {
        "outtmpl": str(folder / "%(id)s.%(ext)s"),
        "format": "best[ext=mp4]/best",
        "noplaylist": True,
        "max_filesize": MAX_FILE_SIZE,
        "socket_timeout": 20,
        "retries": 2,
        "extractor_retries": 2,
        "fragment_retries": 2,
        "concurrent_fragment_downloads": 4,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "cachedir": False,
        "restrictfilenames": True,
        "merge_output_format": "mp4",
        "logger": logger
    }

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)

    except Exception as error:
        raise RuntimeError(
            "Video download failed. The link may be unavailable "
            "or unsupported."
        ) from error

    return collect_files(folder), info or {}


def download_media(url):
    validate_url(url)

    folder = Path(tempfile.mkdtemp(prefix="mediax_"))

    try:
        platform = platform_name(url)

        if platform in ("instagram", "pinterest"):
            files, info = download_gallery(
                url, folder, platform
            )
        else:
            files, info = download_video(url, folder)

        return files, info, folder

    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

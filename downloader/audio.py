import logging
import shutil
import subprocess
import tempfile

from pathlib import Path

import yt_dlp

from downloader.engine import (
    MAX_FILE_SIZE,
    download_gallery,
    platform_name,
    validate_url
)

logger = logging.getLogger("MediaX.Audio")

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}


def _ffmpeg():
    path = shutil.which("ffmpeg")

    if not path:
        raise RuntimeError(
            "Audio extraction is not available (ffmpeg missing)."
        )

    return path


def _convert(source, folder):
    output = folder / (source.stem + ".mp3")

    try:
        subprocess.run(
            [
                _ffmpeg(), "-y",
                "-i", str(source),
                "-vn",
                "-acodec", "libmp3lame",
                "-q:a", "4",
                str(output)
            ],
            capture_output=True,
            timeout=180,
            check=True
        )

    except subprocess.TimeoutExpired:
        raise RuntimeError("Audio conversion timed out.")

    except subprocess.CalledProcessError:
        raise RuntimeError(
            "This media has no audio or could not be converted."
        )

    return output


def download_audio(url):
    validate_url(url)
    _ffmpeg()

    folder = Path(tempfile.mkdtemp(prefix="mediax_audio_"))

    try:
        platform = platform_name(url)

        if platform in ("instagram", "pinterest"):
            files, _ = download_gallery(url, folder, platform)

            videos = [
                f for f in files
                if f.suffix.lower() in VIDEO_EXTENSIONS
            ]

            if not videos:
                raise RuntimeError(
                    "No video found in this post to extract audio from."
                )

            audio = _convert(videos[0], folder)
            info = {"title": f"{platform.title()} audio"}

        else:
            options = {
                "outtmpl": str(folder / "%(id)s.%(ext)s"),
                "format": "bestaudio/best",
                "noplaylist": True,
                "max_filesize": MAX_FILE_SIZE,
                "socket_timeout": 20,
                "retries": 2,
                "quiet": True,
                "no_warnings": True,
                "noprogress": True,
                "cachedir": False,
                "restrictfilenames": True,
                "postprocessors": [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "128"
                }],
                "logger": logger
            }

            try:
                with yt_dlp.YoutubeDL(options) as ydl:
                    info = ydl.extract_info(url, download=True)

            except Exception as error:
                raise RuntimeError(
                    "Audio download failed. The link may be "
                    "unavailable or unsupported."
                ) from error

            found = sorted(folder.glob("*.mp3"))

            if not found:
                raise RuntimeError("No audio could be extracted.")

            audio = found[0]

        if audio.stat().st_size > MAX_FILE_SIZE:
            raise RuntimeError("Audio file exceeds the size limit.")

        return [audio], info or {}, folder

    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

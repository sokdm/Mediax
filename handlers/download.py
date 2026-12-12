import asyncio
import html
import json
import logging
import re
import shutil
import time

from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlsplit

from telegram import (
    Update,
    InputMediaPhoto,
    InputMediaVideo
)
from telegram.constants import ChatAction, ChatType, ParseMode
from telegram.error import TimedOut, NetworkError
from telegram.ext import ContextTypes

from config import (
    COOLDOWN_SECONDS,
    DAILY_LIMIT,
    DEV_NAME,
    MAX_LINKS_PER_MESSAGE,
    OWNER_ID
)
from downloader.audio import download_audio
from downloader.engine import download_media, platform_name
from utils import storage

logger = logging.getLogger("MediaX")

DOWNLOAD_LIMIT = asyncio.Semaphore(2)
URL_PATTERN = re.compile(r"https?://[^\s<>]+")

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")
VIDEO_EXT = (".mp4", ".m4v")
AUDIO_EXT = (".mp3", ".m4a")

# In groups, links from these sites download automatically.
# Any other site needs /dl.
AUTO_HOSTS = (
    "instagram.com", "instagr.am", "pin.it", "pinterest.com",
    "tiktok.com", "youtube.com", "youtu.be", "twitter.com",
    "x.com", "facebook.com", "fb.watch", "reddit.com", "vimeo.com"
)

CACHE_FILE = Path(__file__).resolve().parent.parent / "cache.json"
CACHE_MAX = 500
LAST_REQUEST = {}


def load_cache():
    try:
        return json.loads(CACHE_FILE.read_text())
    except Exception:
        return {}


CACHE = load_cache()


def save_cache():
    try:
        extra = len(CACHE) - CACHE_MAX

        if extra > 0:
            for key in list(CACHE)[:extra]:
                CACHE.pop(key, None)

        CACHE_FILE.write_text(json.dumps(CACHE))

    except Exception:
        logger.warning("Could not save cache.")


def cache_key(url):
    parts = urlsplit(url)

    if platform_name(url) in ("instagram", "pinterest"):
        host = parts.netloc.lower().replace("www.", "")
        return f"{host}{parts.path.rstrip('/')}"

    return url.split("#")[0]


def is_owner(user_id):
    return bool(OWNER_ID and user_id == OWNER_ID)


def is_auto_host(url):
    host = (urlsplit(url).hostname or "").lower()

    return any(
        host == name or host.endswith("." + name)
        for name in AUTO_HOSTS
    )


def source_label(url):
    platform = platform_name(url)

    if platform != "video":
        return platform

    host = (urlsplit(url).hostname or "other").lower()

    return host[4:] if host.startswith("www.") else host


def check_cooldown(user_id):
    if is_owner(user_id):
        return 0

    now = time.monotonic()
    wait = COOLDOWN_SECONDS - (now - LAST_REQUEST.get(user_id, 0))

    if wait > 0:
        return wait

    LAST_REQUEST[user_id] = now
    return 0


class ChatActionLoop:
    """Keeps 'typing...' / 'sending photo...' visible under the bot name."""

    def __init__(self, chat):
        self.chat = chat
        self.action = ChatAction.TYPING
        self.task = None

    async def _run(self):
        while True:
            try:
                await self.chat.send_chat_action(self.action)
            except Exception:
                pass

            await asyncio.sleep(4)

    def start(self):
        self.task = asyncio.create_task(self._run())

    def stop(self):
        if self.task:
            self.task.cancel()


async def update_status(status, text):
    try:
        await status.edit_text(text, parse_mode=ParseMode.HTML)

    except (TimedOut, NetworkError):
        logger.warning("Could not update progress message.")

    except Exception:
        logger.warning("Progress message update failed.")


async def finish_status(status, text, clean):
    if clean:
        try:
            await status.delete()
        except Exception:
            pass
    else:
        await update_status(status, text)


def make_caption(title):
    return f"📥 {html.escape(title[:200])}\n\nDownloaded with MediaX"


def done_text(count, elapsed, cached=False):
    suffix = " (cached)" if cached else ""

    return (
        "✅ <b>DOWNLOAD COMPLETED</b>\n\n"
        f"📦 Files delivered: {count}\n"
        f"⏱ Time: {elapsed:.1f}s{suffix}\n"
        f"⚡ Powered by MediaX | {html.escape(DEV_NAME)}"
    )


def extract_item(msg):
    if msg.photo:
        return {"kind": "photo", "id": msg.photo[-1].file_id}

    if msg.video:
        return {"kind": "video", "id": msg.video.file_id}

    if msg.audio:
        return {"kind": "audio", "id": msg.audio.file_id}

    if msg.document:
        return {"kind": "document", "id": msg.document.file_id}

    return None


async def send_one(message, file, caption, force_document=False):
    ext = file.suffix.lower()

    options = {
        "caption": caption,
        "parse_mode": ParseMode.HTML if caption else None,
        "read_timeout": 90,
        "write_timeout": 180,
        "connect_timeout": 30
    }

    with file.open("rb") as media:
        if ext in AUDIO_EXT:
            sent = await message.reply_audio(audio=media, **options)

        elif force_document:
            sent = await message.reply_document(
                document=media, **options
            )

        elif ext in IMAGE_EXT:
            sent = await message.reply_photo(photo=media, **options)

        elif ext in VIDEO_EXT:
            sent = await message.reply_video(
                video=media,
                supports_streaming=True,
                **options
            )

        else:
            sent = await message.reply_document(
                document=media, **options
            )

    return extract_item(sent)


async def send_album(message, files, title, settings):
    caption = make_caption(title) if settings["caption"] else None
    parse = ParseMode.HTML if caption else None
    items = []

    if settings["as_files"]:
        for index, file in enumerate(files):
            item = await send_one(
                message,
                file,
                caption if index == 0 else None,
                force_document=True
            )

            if item:
                items.append(item)

        return items

    supported = [
        f for f in files
        if f.suffix.lower() in IMAGE_EXT + VIDEO_EXT
    ]

    other_files = [f for f in files if f not in supported]

    for start in range(0, len(supported), 10):
        batch = supported[start:start + 10]

        if len(batch) == 1:
            item = await send_one(message, batch[0], caption)

            if item:
                items.append(item)

            continue

        with ExitStack() as stack:
            media_group = []

            for index, file in enumerate(batch):
                opened = stack.enter_context(file.open("rb"))
                item_caption = caption if index == 0 else None

                if file.suffix.lower() in VIDEO_EXT:
                    media_group.append(
                        InputMediaVideo(
                            media=opened,
                            caption=item_caption,
                            parse_mode=parse,
                            supports_streaming=True
                        )
                    )
                else:
                    media_group.append(
                        InputMediaPhoto(
                            media=opened,
                            caption=item_caption,
                            parse_mode=parse
                        )
                    )

            sent = await message.reply_media_group(
                media=media_group,
                read_timeout=90,
                write_timeout=180,
                connect_timeout=30
            )

        for msg in sent:
            item = extract_item(msg)

            if item:
                items.append(item)

    for file in other_files:
        item = await send_one(message, file, caption)

        if item:
            items.append(item)

    return items


async def send_cached(message, entry, settings):
    caption = make_caption(entry["title"]) if settings["caption"] else None
    parse = ParseMode.HTML if caption else None
    items = entry["items"]

    media_items = [i for i in items if i["kind"] in ("photo", "video")]
    others = [i for i in items if i["kind"] not in ("photo", "video")]

    for start in range(0, len(media_items), 10):
        batch = media_items[start:start + 10]

        if len(batch) == 1:
            item = batch[0]

            if item["kind"] == "photo":
                await message.reply_photo(
                    photo=item["id"],
                    caption=caption,
                    parse_mode=parse
                )
            else:
                await message.reply_video(
                    video=item["id"],
                    caption=caption,
                    parse_mode=parse,
                    supports_streaming=True
                )

            continue

        group = []

        for index, item in enumerate(batch):
            item_caption = caption if index == 0 else None

            if item["kind"] == "photo":
                group.append(
                    InputMediaPhoto(
                        media=item["id"],
                        caption=item_caption,
                        parse_mode=parse
                    )
                )
            else:
                group.append(
                    InputMediaVideo(
                        media=item["id"],
                        caption=item_caption,
                        parse_mode=parse,
                        supports_streaming=True
                    )
                )

        await message.reply_media_group(media=group)

    for index, item in enumerate(others):
        item_caption = caption if index == 0 else None

        if item["kind"] == "audio":
            await message.reply_audio(
                audio=item["id"],
                caption=item_caption,
                parse_mode=parse
            )
        else:
            await message.reply_document(
                document=item["id"],
                caption=item_caption,
                parse_mode=parse
            )


async def process_link(message, user, url, settings, audio):
    label = source_label(url)
    display = label.title() if label in ("instagram", "pinterest") else label

    key = ("mp3:" if audio else "") + cache_key(url)

    if settings["as_files"] and not audio:
        key += "|doc"

    started = time.monotonic()
    success = False

    status = await message.reply_text(
        "🔎 <b>MEDIAX LINK DETECTED</b>\n\n"
        "⏳ Processing your link...",
        parse_mode=ParseMode.HTML
    )

    actions = ChatActionLoop(message.chat)
    actions.start()

    folder = None

    try:
        entry = CACHE.get(key)

        if entry:
            actions.action = ChatAction.UPLOAD_DOCUMENT

            await update_status(
                status,
                "⚡ <b>FOUND IN CACHE</b>\n\n"
                "📤 Sending instantly..."
            )

            try:
                await send_cached(message, entry, settings)

                count = len(entry["items"])
                elapsed = time.monotonic() - started

                storage.record_download(user.id, label, count)

                await finish_status(
                    status,
                    done_text(count, elapsed, cached=True),
                    settings["clean"]
                )

                success = True

            except (TimedOut, NetworkError):
                raise

            except Exception as error:
                logger.warning(
                    "Cache send failed (%s), downloading again.",
                    type(error).__name__
                )
                CACHE.pop(key, None)
                save_cache()

        if not success:
            async with DOWNLOAD_LIMIT:
                await update_status(
                    status,
                    f"⏳ <b>DOWNLOADING "
                    f"{'AUDIO' if audio else 'MEDIA'}</b>\n\n"
                    f"📡 Source: {html.escape(display)}\n"
                    "📥 Extracting your media..."
                )

                worker = download_audio if audio else download_media

                files, info, folder = await asyncio.to_thread(
                    worker, url
                )

            title = info.get("title") or "MediaX Download"

            has_video = any(
                f.suffix.lower() in (
                    ".mp4", ".m4v", ".mov", ".webm", ".mkv"
                )
                for f in files
            )

            if audio:
                actions.action = ChatAction.UPLOAD_VOICE
            elif settings["as_files"]:
                actions.action = ChatAction.UPLOAD_DOCUMENT
            elif has_video:
                actions.action = ChatAction.UPLOAD_VIDEO
            else:
                actions.action = ChatAction.UPLOAD_PHOTO

            await update_status(
                status,
                "📤 <b>SENDING MEDIA</b>\n\n"
                f"📦 Files ready: {len(files)}\n"
                "🚀 Uploading to Telegram..."
            )

            items = await send_album(message, files, title, settings)

            if items:
                CACHE[key] = {"title": title, "items": items}
                save_cache()

            elapsed = time.monotonic() - started

            storage.record_download(user.id, label, len(files))

            await finish_status(
                status,
                done_text(len(files), elapsed),
                settings["clean"]
            )

            success = True

    except TimedOut:
        logger.warning("Telegram request timed out.")

        await update_status(
            status,
            "⚠️ <b>TELEGRAM TIMEOUT</b>\n\n"
            "Telegram took too long to respond.\n"
            "Try again with a smaller file or better connection."
        )

    except NetworkError:
        logger.warning("Telegram network error.")

        await update_status(
            status,
            "⚠️ <b>NETWORK ERROR</b>\n\n"
            "Connection interrupted. Please try again."
        )

    except Exception as error:
        logger.warning(
            "Download failed: %s",
            type(error).__name__
        )

        reason = html.escape(str(error)[:250])

        await update_status(
            status,
            "❌ <b>DOWNLOAD FAILED</b>\n\n"
            f"Reason: {reason}\n\n"
            "Try another publicly accessible link."
        )

    finally:
        actions.stop()

        if folder:
            shutil.rmtree(folder, ignore_errors=True)

    return success


async def run_links(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text,
    audio=False,
    explicit=False
):
    message = update.effective_message
    user = update.effective_user
    chat = update.effective_chat

    if not message or not user or not chat or user.is_bot:
        return

    private = chat.type == ChatType.PRIVATE

    urls = []

    for match in URL_PATTERN.findall(text or ""):
        url = match.rstrip(".,!?;:'\")]}")

        if url not in urls:
            urls.append(url)

    if not private and not explicit:
        urls = [u for u in urls if is_auto_host(u)]

    if not urls:
        if private or explicit:
            await message.reply_text("❌ Please send a valid media link.")

        return

    urls = urls[:MAX_LINKS_PER_MESSAGE]

    wait = check_cooldown(user.id)

    if wait:
        await message.reply_text(
            f"⏳ Please wait {wait:.0f}s before your next request."
        )
        return

    storage.touch_user(user)

    if not private:
        storage.touch_group(chat)

    settings = storage.get_settings(user.id)

    for url in urls:
        if (
            DAILY_LIMIT
            and not is_owner(user.id)
            and storage.used_today(user.id) >= DAILY_LIMIT
        ):
            await message.reply_text(
                f"🚫 Daily limit reached ({DAILY_LIMIT} downloads). "
                "Try again tomorrow."
            )
            break

        await process_link(message, user, url, settings, audio)


async def handle_download(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    message = update.effective_message

    if not message or not message.text:
        return

    await run_links(update, context, message.text)


async def _command_links(update, context, audio):
    message = update.effective_message

    if not message:
        return

    text = " ".join(context.args or [])

    if not URL_PATTERN.search(text) and message.reply_to_message:
        reply = message.reply_to_message
        text = reply.text or reply.caption or ""

    if not URL_PATTERN.search(text):
        command = "/mp3" if audio else "/dl"

        await message.reply_text(
            f"Usage: {command} <link>\n"
            f"Or reply to a message that has a link with {command}."
        )
        return

    await run_links(update, context, text, audio=audio, explicit=True)


async def dl_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _command_links(update, context, audio=False)


async def mp3_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _command_links(update, context, audio=True)

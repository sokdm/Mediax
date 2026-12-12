import asyncio
import html
import logging
import time

from telegram import Update
from telegram.constants import ChatType, ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from config import DAILY_LIMIT, OWNER_ID
from handlers.start import GROUP_WELCOME, about, help_command
from utils import storage
from utils.keyboards import settings_menu

logger = logging.getLogger("MediaX")

SETTINGS_TEXT = (
    "⚙️ <b>SETTINGS</b>\n\n"
    "Tap an option to switch it on or off.\n\n"
    "• <b>Captions</b> – add a caption to delivered media\n"
    "• <b>Send as files</b> – full quality, no compression\n"
    "• <b>Clean chat</b> – remove the status message when done"
)


def is_owner(user):
    return bool(user and OWNER_ID and user.id == OWNER_ID)


def stats_text(user):
    storage.touch_user(user)
    info = storage.get_user(user.id) or {}
    platforms = info.get("platforms", {})

    if platforms:
        top = max(platforms, key=platforms.get)
    else:
        top = "—"

    if DAILY_LIMIT:
        today = f"{info.get('today', 0)}/{DAILY_LIMIT}"
    else:
        today = f"{info.get('today', 0)} (unlimited)"

    return (
        "📊 <b>YOUR STATISTICS</b>\n\n"
        f"👤 {html.escape(user.full_name or 'User')}\n"
        f"📅 Member since: {info.get('joined', '—')}\n\n"
        f"📥 Total downloads: <b>{info.get('downloads', 0)}</b>\n"
        f"📦 Files received: <b>{info.get('files', 0)}</b>\n"
        f"🔥 Today: <b>{today}</b>\n"
        f"⭐ Favourite source: <b>{html.escape(top)}</b>"
    )


async def send_settings(message, user):
    storage.touch_user(user)
    settings = storage.get_settings(user.id)

    await message.reply_text(
        SETTINGS_TEXT,
        parse_mode=ParseMode.HTML,
        reply_markup=settings_menu(settings)
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if not user:
        return

    await update.effective_message.reply_text(
        stats_text(user),
        parse_mode=ParseMode.HTML
    )


async def settings_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    user = update.effective_user

    if not user:
        return

    await send_settings(update.effective_message, user)


async def ping_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    started = time.monotonic()
    sent = await update.effective_message.reply_text("🏓 Pinging...")
    elapsed = (time.monotonic() - started) * 1000

    try:
        await sent.edit_text(f"🏓 Pong! {elapsed:.0f} ms")
    except TelegramError:
        pass


async def id_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    await update.effective_message.reply_text(
        f"🆔 Your ID: <code>{user.id}</code>\n"
        f"💬 Chat ID: <code>{chat.id}</code>",
        parse_mode=ParseMode.HTML
    )


async def users_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user):
        return

    data = storage.totals()

    await update.effective_message.reply_text(
        "👥 <b>BOT USAGE</b>\n\n"
        f"Users: <b>{data['users']}</b>\n"
        f"Groups: <b>{data['groups']}</b>\n"
        f"Total downloads: <b>{data['downloads']}</b>\n"
        f"Total files: <b>{data['files']}</b>",
        parse_mode=ParseMode.HTML
    )


async def broadcast_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if not is_owner(update.effective_user):
        return

    message = update.effective_message
    text = (message.text or "").partition(" ")[2].strip()

    if not text:
        await message.reply_text("Usage: /broadcast your message here")
        return

    ids = storage.private_user_ids()
    sent = 0
    failed = 0

    await message.reply_text(f"📣 Sending to {len(ids)} users...")

    for user_id in ids:
        try:
            await context.bot.send_message(user_id, text)
            sent += 1
        except TelegramError:
            failed += 1

        await asyncio.sleep(0.05)

    await message.reply_text(
        f"✅ Broadcast finished.\nDelivered: {sent}\nFailed: {failed}"
    )


async def clearcache_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if not is_owner(update.effective_user):
        return

    from handlers.download import CACHE, save_cache

    count = len(CACHE)
    CACHE.clear()
    save_cache()

    await update.effective_message.reply_text(
        f"🧹 Cache cleared ({count} entries)."
    )


async def callback_router(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    data = query.data or ""
    user = update.effective_user

    await query.answer()

    if user:
        storage.touch_user(user)

    if data == "download":
        await query.message.reply_text(
            "📥 Send me a public media link, or use /dl <link>."
        )

    elif data == "help":
        await help_command(update, context)

    elif data == "about":
        await about(update, context)

    elif data == "stats" and user:
        await query.message.reply_text(
            stats_text(user),
            parse_mode=ParseMode.HTML
        )

    elif data == "settings" and user:
        await send_settings(query.message, user)

    elif data.startswith("set:") and user:
        settings = storage.toggle_setting(user.id, data[4:])

        if settings:
            try:
                await query.edit_message_reply_markup(
                    reply_markup=settings_menu(settings)
                )
            except TelegramError:
                pass


async def on_my_chat_member(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    change = update.my_chat_member
    chat = change.chat

    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    old = change.old_chat_member.status
    new = change.new_chat_member.status

    if new in ("member", "administrator") and old in ("left", "kicked"):
        storage.touch_group(chat)

        try:
            await context.bot.send_message(
                chat.id,
                GROUP_WELCOME,
                parse_mode=ParseMode.HTML
            )
        except TelegramError:
            logger.warning("Could not send group welcome message.")

    elif new in ("left", "kicked"):
        storage.remove_group(chat.id)

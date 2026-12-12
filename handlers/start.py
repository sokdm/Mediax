from telegram import Update
from telegram.constants import ChatType, ParseMode
from telegram.ext import ContextTypes

from config import BOT_VERSION, DEV_NAME, TIKTOK_HANDLE
from utils import storage
from utils.keyboards import dev_buttons, main_menu

LINE = "━━━━━━━━━━━━━━━━━━"

CREDIT = (
    f"👨‍💻 Developed by <b>{DEV_NAME}</b>\n"
    f"🎵 TikTok: <b>@{TIKTOK_HANDLE}</b>"
)

WELCOME_MESSAGE = f"""🚀 <b>MEDIAX PROFESSIONAL</b>

Welcome to your personal media assistant.

{LINE}

📥 <b>WHAT I CAN DO</b>

• Instagram posts, reels and carousels
• Pinterest pins
• Videos from many other sites
• Audio extraction with /mp3
• Instant re-delivery of repeated links
• Works in groups too

{LINE}

📎 Send me a public link to get started.

{CREDIT}
⚡ Powered by MediaX"""

GROUP_WELCOME = f"""👋 <b>MediaX is ready!</b>

Post a public Instagram, Pinterest, TikTok or YouTube link and I'll download it.

• /dl &lt;link&gt; – download any link (or reply to one)
• /mp3 &lt;link&gt; – audio only
• /help – all commands

{CREDIT}"""

HELP_TEXT = f"""📖 <b>HOW TO USE MEDIAX</b>

1. Copy a public link (Instagram, Pinterest, TikTok, YouTube and more).
2. Send it to me.
3. Wait a moment while I fetch it.
4. Receive your media in Telegram.

<b>Commands</b>
/dl &lt;link&gt; – download a link (or reply to one)
/mp3 &lt;link&gt; – extract audio only
/stats – your statistics
/settings – captions, file mode, clean chat
/ping – check bot speed
/id – show your Telegram ID

<b>In groups</b>
Post a supported link and I'll reply with the media. For other sites use /dl.

{CREDIT}"""


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    chat = update.effective_chat

    if user:
        storage.touch_user(user)

    if chat and chat.type != ChatType.PRIVATE:
        await message.reply_text(
            GROUP_WELCOME,
            parse_mode=ParseMode.HTML
        )
        return

    await message.reply_text(
        WELCOME_MESSAGE,
        parse_mode=ParseMode.HTML,
        reply_markup=main_menu()
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        HELP_TEXT,
        parse_mode=ParseMode.HTML,
        reply_markup=dev_buttons()
    )


async def about(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "💎 <b>MEDIAX PROFESSIONAL</b>\n\n"
        f"Version: {BOT_VERSION}\n"
        "Built with Python.\n"
        "Powered by Telegram.\n\n"
        f"{CREDIT}",
        parse_mode=ParseMode.HTML,
        reply_markup=dev_buttons()
    )

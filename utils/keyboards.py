from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from config import TIKTOK_HANDLE, TIKTOK_URL


def _tiktok_button():
    return InlineKeyboardButton(
        f"🎵 TikTok @{TIKTOK_HANDLE}",
        url=TIKTOK_URL
    )


def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "📥 Download Media", callback_data="download"
        )],
        [
            InlineKeyboardButton(
                "📊 My Statistics", callback_data="stats"
            ),
            InlineKeyboardButton(
                "⚙️ Settings", callback_data="settings"
            )
        ],
        [
            InlineKeyboardButton("❓ Help", callback_data="help"),
            InlineKeyboardButton("ℹ️ About", callback_data="about")
        ],
        [_tiktok_button()]
    ])


def dev_buttons():
    return InlineKeyboardMarkup([[_tiktok_button()]])


def _flag(value):
    return "✅" if value else "❌"


def settings_menu(settings):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            f"{_flag(settings['caption'])} Captions",
            callback_data="set:caption"
        )],
        [InlineKeyboardButton(
            f"{_flag(settings['as_files'])} Send as files (full quality)",
            callback_data="set:as_files"
        )],
        [InlineKeyboardButton(
            f"{_flag(settings['clean'])} Clean chat (hide status)",
            callback_data="set:clean"
        )]
    ])

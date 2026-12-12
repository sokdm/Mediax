import logging
import os
import socket

import httpx

from telegram import BotCommand, Update
from telegram.error import Conflict, NetworkError, TimedOut
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters
)
from telegram.request import HTTPXRequest

from config import BOT_NAME, BOT_TOKEN, BOT_VERSION
from handlers.download import dl_command, handle_download, mp3_command
from handlers.extras import (
    broadcast_command,
    callback_router,
    clearcache_command,
    id_command,
    on_my_chat_member,
    ping_command,
    settings_command,
    stats_command,
    users_command
)
from handlers.start import about, help_command, start


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
)

# Never print Telegram API URLs containing the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)
logging.getLogger("telegram.ext").setLevel(logging.INFO)
logging.getLogger("telegram.ext.Updater").setLevel(logging.INFO)

logger = logging.getLogger("MediaX")

COMMANDS = [
    BotCommand("start", "Open the main menu"),
    BotCommand("dl", "Download a link"),
    BotCommand("mp3", "Extract audio from a link"),
    BotCommand("stats", "Your statistics"),
    BotCommand("settings", "Your settings"),
    BotCommand("help", "How to use MediaX"),
    BotCommand("about", "About this bot"),
    BotCommand("ping", "Check bot speed"),
    BotCommand("id", "Show your Telegram ID")
]


def log_worker_identity():
    logger.info("========== WORKER IDENTITY ==========")
    logger.info("Hostname: %s", socket.gethostname())
    logger.info("Process ID: %s", os.getpid())
    logger.info("Platform: %s", os.getenv("RENDER", "Local"))
    logger.info("=====================================")


async def post_init(app):
    logger.info("Telegram initialization successful.")

    try:
        bot_info = await app.bot.get_me()
        logger.info(
            "Connected bot: @%s | Telegram ID: %s",
            bot_info.username,
            bot_info.id
        )
    except Exception:
        logger.exception("Could not retrieve Telegram bot information.")

    try:
        await app.bot.set_my_commands(COMMANDS)
        logger.info("Telegram command menu configured.")
    except Exception:
        logger.exception("Could not set the command menu.")


async def post_shutdown(app):
    logger.info("Telegram application shutdown completed.")


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    error = context.error

    if isinstance(error, Conflict):
        logger.critical(
            "TELEGRAM POLLING CONFLICT detected. "
            "Another process may be using getUpdates with this bot token."
        )
        logger.exception("Polling conflict details:", exc_info=error)
        return

    if isinstance(error, (TimedOut, NetworkError)):
        logger.warning("Network problem talking to Telegram: %s", error)
        return

    logger.exception("Unhandled application error:", exc_info=error)


def ipv4_transport():
    return httpx.AsyncHTTPTransport(local_address="0.0.0.0")


def main():
    log_worker_identity()

    logger.info("%s v%s starting...", BOT_NAME, BOT_VERSION)

    bot_request = HTTPXRequest(
        connection_pool_size=20,
        connect_timeout=30,
        read_timeout=90,
        write_timeout=180,
        pool_timeout=30,
        media_write_timeout=180,
        httpx_kwargs={"transport": ipv4_transport()}
    )

    updates_request = HTTPXRequest(
        connection_pool_size=10,
        connect_timeout=30,
        read_timeout=60,
        write_timeout=60,
        pool_timeout=30,
        httpx_kwargs={"transport": ipv4_transport()}
    )

    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .request(bot_request)
        .get_updates_request(updates_request)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("about", about))
    app.add_handler(CommandHandler("dl", dl_command))
    app.add_handler(CommandHandler("mp3", mp3_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("settings", settings_command))
    app.add_handler(CommandHandler("ping", ping_command))
    app.add_handler(CommandHandler("id", id_command))
    app.add_handler(CommandHandler("users", users_command))
    app.add_handler(CommandHandler("broadcast", broadcast_command))
    app.add_handler(CommandHandler("clearcache", clearcache_command))

    app.add_handler(CallbackQueryHandler(callback_router))

    app.add_handler(
        ChatMemberHandler(
            on_my_chat_member,
            ChatMemberHandler.MY_CHAT_MEMBER
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_download
        )
    )

    app.add_error_handler(on_error)

    logger.info("All handlers registered.")
    logger.info("Starting Telegram polling...")

    try:
        app.run_polling(
            allowed_updates=Update.ALL_TYPES,
            bootstrap_retries=5,
            timeout=30
        )
    except Exception:
        logger.exception("MediaX stopped because of an unexpected exception.")
        raise
    finally:
        logger.warning("MediaX main process is exiting.")


if __name__ == "__main__":
    main()

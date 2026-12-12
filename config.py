import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
BOT_NAME = "MediaX"
BOT_VERSION = "2.0.0"

DEV_NAME = "Dev Wiz"
TIKTOK_HANDLE = "loner4777"
TIKTOK_URL = f"https://www.tiktok.com/@{TIKTOK_HANDLE}"

MAX_LINKS_PER_MESSAGE = 5
COOLDOWN_SECONDS = 8
DAILY_LIMIT = 50  # downloads per user per day, 0 = unlimited


def _owner_id():
    try:
        return int(os.getenv("OWNER_ID", ""))
    except ValueError:
        return None


OWNER_ID = _owner_id()

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is missing. Check your .env file.")

import json
import logging
import threading
from datetime import date
from pathlib import Path

logger = logging.getLogger("MediaX.Storage")

DATA_FILE = Path(__file__).resolve().parent.parent / "data.json"
LOCK = threading.Lock()

DEFAULT_SETTINGS = {
    "caption": True,
    "as_files": False,
    "clean": False
}


def _load():
    try:
        data = json.loads(DATA_FILE.read_text())
    except Exception:
        data = {}

    data.setdefault("users", {})
    data.setdefault("groups", {})
    return data


DATA = _load()


def _save():
    try:
        tmp = DATA_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(DATA))
        tmp.replace(DATA_FILE)
    except Exception:
        logger.warning("Could not save data file.")


def _today():
    return date.today().isoformat()


def _roll_day(entry):
    today = _today()

    if entry.get("day") != today:
        entry["day"] = today
        entry["today"] = 0


def touch_user(user):
    uid = str(user.id)

    with LOCK:
        entry = DATA["users"].get(uid)
        changed = False

        if entry is None:
            entry = {
                "joined": _today(),
                "downloads": 0,
                "files": 0,
                "platforms": {},
                "day": _today(),
                "today": 0,
                "settings": dict(DEFAULT_SETTINGS)
            }
            DATA["users"][uid] = entry
            changed = True

        name = user.full_name or user.username or uid

        if entry.get("name") != name:
            entry["name"] = name
            changed = True

        if changed:
            _save()


def get_user(user_id):
    with LOCK:
        entry = DATA["users"].get(str(user_id))

        if not entry:
            return None

        _roll_day(entry)
        return dict(entry)


def get_settings(user_id):
    with LOCK:
        settings = dict(DEFAULT_SETTINGS)
        entry = DATA["users"].get(str(user_id))

        if entry:
            settings.update(entry.get("settings", {}))

        return settings


def toggle_setting(user_id, key):
    if key not in DEFAULT_SETTINGS:
        return None

    with LOCK:
        entry = DATA["users"].get(str(user_id))

        if entry is None:
            return None

        settings = entry.setdefault("settings", dict(DEFAULT_SETTINGS))
        current = settings.get(key, DEFAULT_SETTINGS[key])
        settings[key] = not current
        _save()

        merged = dict(DEFAULT_SETTINGS)
        merged.update(settings)
        return merged


def used_today(user_id):
    with LOCK:
        entry = DATA["users"].get(str(user_id))

        if not entry:
            return 0

        _roll_day(entry)
        return entry.get("today", 0)


def record_download(user_id, platform, file_count):
    with LOCK:
        entry = DATA["users"].get(str(user_id))

        if not entry:
            return

        _roll_day(entry)
        entry["downloads"] = entry.get("downloads", 0) + 1
        entry["files"] = entry.get("files", 0) + file_count
        entry["today"] = entry.get("today", 0) + 1

        platforms = entry.setdefault("platforms", {})
        platforms[platform] = platforms.get(platform, 0) + 1
        _save()


def touch_group(chat):
    key = str(chat.id)
    title = chat.title or key

    with LOCK:
        entry = DATA["groups"].get(key)

        if entry is None or entry.get("title") != title:
            added = entry["added"] if entry else _today()
            DATA["groups"][key] = {"title": title, "added": added}
            _save()


def remove_group(chat_id):
    with LOCK:
        if DATA["groups"].pop(str(chat_id), None) is not None:
            _save()


def private_user_ids():
    with LOCK:
        return [int(key) for key in DATA["users"]]


def totals():
    with LOCK:
        users = DATA["users"].values()

        return {
            "users": len(DATA["users"]),
            "groups": len(DATA["groups"]),
            "downloads": sum(u.get("downloads", 0) for u in users),
            "files": sum(u.get("files", 0) for u in users)
        }

import asyncio
import logging
import os
from datetime import datetime, timezone

from pymongo import MongoClient
from pyrogram import Client, filters
from pyrogram.errors import (
    FloodWait,
    PeerIdInvalid,
    UserIsBlocked,
    InputUserDeactivated,
    UserDeactivated,
    RPCError,
)

# -------------------- CONFIG --------------------
API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
BOT_TOKEN = os.environ["BOT_TOKEN"]
MONGO_URI = os.environ["MONGO_URI"]
DB_NAME = os.getenv("DB_NAME", "DoraCloneBot")
USERS_COLLECTION = os.getenv("USERS_COLLECTION", "Users")
ADMIN_IDS = {
    int(x.strip()) for x in os.environ["ADMIN_IDS"].split(",") if x.strip()
}

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
PROGRESS_EVERY = int(os.getenv("PROGRESS_EVERY", "100"))
DELAY_SECONDS = float(os.getenv("DELAY_SECONDS", "0.05"))

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger("broadcast-bot")

mongo = MongoClient(MONGO_URI, serverSelectionTimeoutMS=15000)
db = mongo[DB_NAME]
users_col = db[USERS_COLLECTION]

app = Client(
    "broadcast_manager",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
)

broadcast_cancel = asyncio.Event()
broadcast_running = False


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def get_user_ids():
    """Supports the old collection format where Telegram IDs are stored in _id."""
    seen = set()
    cursor = users_col.find({}, {"_id": 1})
    for doc in cursor:
        value = doc.get("_id")
        try:
            user_id = int(value)
        except (TypeError, ValueError):
            continue
        if user_id > 0:
            seen.add(user_id)
    return sorted(seen)


def progress_text(total, sent, blocked, failed, skipped):
    done = sent + blocked + failed + skipped
    percent = (done / total * 100) if total else 100
    return (
        "Broadcast in progress\n"
        f"Progress: {done}/{total} ({percent:.1f}%)\n"
        f"Delivered: {sent}\n"
        f"Blocked/deactivated: {blocked}\n"
        f"Failed: {failed}\n"
        f"Skipped: {skipped}"
    )


@app.on_message(filters.private & filters.command("start"))
async def start_handler(_, message):
    if message.from_user and is_admin(message.from_user.id):
        await message.reply_text(
            "Broadcast Manager is online.\n\n"
            "Reply to any message (text, photo, video, document, etc.) "
            "with /broadcast to send it to the saved users.\n"
            "Use /stats to check the user count.\n"
            "Use /cancel to stop an active broadcast."
        )
    else:
        await message.reply_text("This bot is used for announcements.")


@app.on_message(filters.private & filters.command("stats"))
async def stats_handler(_, message):
    if not message.from_user or not is_admin(message.from_user.id):
        return
    try:
        count = users_col.count_documents({})
        await message.reply_text(
            f"Database: {DB_NAME}\n"
            f"Collection: {USERS_COLLECTION}\n"
            f"Stored documents: {count}"
        )
    except Exception as exc:
        log.exception("Stats failed")
        await message.reply_text(f"Could not read MongoDB: {exc}")


@app.on_message(filters.private & filters.command("cancel"))
async def cancel_handler(_, message):
    if not message.from_user or not is_admin(message.from_user.id):
        return
    if broadcast_running:
        broadcast_cancel.set()
        await message.reply_text("Cancellation requested. The current send will finish first.")
    else:
        await message.reply_text("No broadcast is running.")


@app.on_message(filters.private & filters.command("broadcast"))
async def broadcast_handler(_, message):
    global broadcast_running

    if not message.from_user or not is_admin(message.from_user.id):
        return

    if broadcast_running:
        await message.reply_text("A broadcast is already running.")
        return

    source = message.reply_to_message
    if not source:
        await message.reply_text(
            "To broadcast, send the content first, then reply to that message with /broadcast.\n"
            "Supported: text, photo, video, document, audio, animation, stickers, and captions."
        )
        return

    # A bot cannot copy service messages or messages without a supported payload.
    if source.service:
        await message.reply_text("That message type cannot be broadcast.")
        return

    try:
        user_ids = get_user_ids()
    except Exception:
        log.exception("Could not read users")
        await message.reply_text("Could not read the Users collection. Check MongoDB settings.")
        return

    if not user_ids:
        await message.reply_text("No valid user IDs found in the configured collection.")
        return

    broadcast_running = True
    broadcast_cancel.clear()

    total = len(user_ids)
    sent = blocked = failed = skipped = 0
    status = await message.reply_text(
        f"Starting broadcast to {total} saved user IDs..."
    )
    started = datetime.now(timezone.utc)

    try:
        for index, user_id in enumerate(user_ids, start=1):
            if broadcast_cancel.is_set():
                skipped = total - (index - 1)
                break

            try:
                await app.copy_message(
                    chat_id=user_id,
                    from_chat_id=source.chat.id,
                    message_id=source.id,
                    reply_markup=source.reply_markup,
                )
                sent += 1

            except FloodWait as exc:
                # Respect Telegram's requested wait time, then retry once.
                await asyncio.sleep(exc.value + 1)
                try:
                    await app.copy_message(
                        chat_id=user_id,
                        from_chat_id=source.chat.id,
                        message_id=source.id,
                        reply_markup=source.reply_markup,
                    )
                    sent += 1
                except (UserIsBlocked, InputUserDeactivated, UserDeactivated, PeerIdInvalid):
                    blocked += 1
                except Exception:
                    failed += 1

            except (UserIsBlocked, InputUserDeactivated, UserDeactivated, PeerIdInvalid):
                blocked += 1
            except RPCError as exc:
                failed += 1
                log.warning("Telegram RPC failure for %s: %s", user_id, exc)
            except Exception:
                failed += 1
                log.exception("Unexpected send failure for %s", user_id)

            if index % PROGRESS_EVERY == 0:
                try:
                    await status.edit_text(progress_text(total, sent, blocked, failed, skipped))
                except Exception:
                    pass

            if DELAY_SECONDS > 0:
                await asyncio.sleep(DELAY_SECONDS)

    finally:
        broadcast_running = False
        broadcast_cancel.clear()

    elapsed = datetime.now(timezone.utc) - started
    completed = sent + blocked + failed + skipped
    await status.edit_text(
        "Broadcast finished" if skipped == 0 else "Broadcast stopped",
        )
    await message.reply_text(
        "Broadcast report\n"
        f"Total users: {total}\n"
        f"Delivered: {sent}\n"
        f"Blocked/deactivated: {blocked}\n"
        f"Failed: {failed}\n"
        f"Not attempted: {skipped}\n"
        f"Processed: {completed}/{total}\n"
        f"Time: {str(elapsed).split('.')[0]}"
    )


if __name__ == "__main__":
    log.info("Connecting to MongoDB database=%s collection=%s", DB_NAME, USERS_COLLECTION)
    mongo.admin.command("ping")
    log.info("MongoDB connection successful")
    app.run()

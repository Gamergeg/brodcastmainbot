# Telegram Broadcast Bot

A small admin-only broadcast bot for a Telegram bot you own. It reads Telegram user IDs from MongoDB and copies an admin-selected message to those users.

## Project files

- `bot.py` — bot commands and broadcast engine
- `requirements.txt` — Python dependencies
- `Procfile` — worker start command for compatible hosts
- `runtime.txt` — Python runtime hint
- `.gitignore` — prevents local secrets/session files from being committed

## Required environment variables

Set these in your hosting provider's Variables / Environment section:

| Variable | Value |
|---|---|
| `API_ID` | Telegram API ID from my.telegram.org |
| `API_HASH` | Telegram API Hash from my.telegram.org |
| `BOT_TOKEN` | The **same old bot token** used by the original bot |
| `MONGO_URI` | Your MongoDB connection URI |
| `ADMIN_IDS` | Your Telegram numeric user ID |
| `DB_NAME` | `DoraCloneBot` |
| `USERS_COLLECTION` | `Users` |

Optional variables:

| Variable | Default | Purpose |
|---|---:|---|
| `PROGRESS_EVERY` | `100` | Update progress every N users |
| `DELAY_SECONDS` | `0.05` | Small delay between sends |
| `LOG_LEVEL` | `INFO` | Logging level |

Do not put quotes around values in the hosting dashboard. Never publish `BOT_TOKEN`, `API_HASH`, or `MONGO_URI`.

## MongoDB format expected

This project expects the existing collection:

- Database: `DoraCloneBot`
- Collection: `Users`
- Each document's `_id` must contain the Telegram user ID, e.g. `_id: Long("5013424797")`

It only reads the `Users` collection. It does not delete, rewrite, or migrate existing user records.

## How to use

1. Stop the old hosting instance before starting this deployment. Do not run two polling instances with the same bot token at once.
2. Upload these files to a new GitHub repository.
3. Add the environment variables above in your hosting provider.
4. Set the start command to `python bot.py` (or use the included `Procfile` on a compatible host).
5. Start the service and open your bot in Telegram.
6. Send `/start` as the admin.
7. Send the message/media you want to broadcast to the bot.
8. Reply to that message with `/broadcast`.
9. Use `/stats` to check stored document count. Use `/cancel` to request cancellation.

## Message and button support

The bot uses Telegram's copy-message operation and passes through the source message's inline keyboard. Text, captions, photos, videos, documents, audio, animation, and other copyable message types are supported. URL buttons remain links to their configured URLs. Buttons that rely on callbacks or another bot's private state may not behave as intended after copying; test with a small audience first.

## Important Telegram limitations

- The same bot token must be used, because users started the old bot identity.
- The bot can only message users who have not blocked it and are still reachable under Telegram's rules.
- A MongoDB record is not proof that Telegram will accept a message. The report separates delivered, blocked/deactivated, failed, and not attempted.
- Telegram rate limits apply. The bot waits when Telegram returns `FloodWait`.
- This bot does not automatically remove blocked users from MongoDB.
- Only admins listed in `ADMIN_IDS` can broadcast or view stats.

## Before the first full broadcast

Test with a small message and a few known users. Confirm that the configured database and collection are correct, and take a MongoDB backup first.

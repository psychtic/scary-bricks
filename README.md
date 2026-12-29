# scary-bricks

Writes a scary toy-block story, voices it, draws it, builds a 5-minute video and short parts,
previews them on Telegram, and posts to YouTube unless you tap Reject.

Run: Actions -> Scary Bricks robot -> Run workflow (`test-pictures` first, then `episode`).
It also runs by itself on Fridays.

Secrets: CF_ACCOUNT_ID, CF_API_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, GEMINI_API_KEY,
and for posting YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN.
Use a new Telegram bot that no other robot reads.

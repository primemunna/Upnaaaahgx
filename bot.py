import asyncio
import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# একাধিক ছবি/ভিডিও একসাথে (Album) ফরওয়ার্ড করলে সেগুলো ধরে রাখার জন্য
media_groups: dict[tuple[int, str], list[int]] = {}


# Render-এর Free Web Service চালু রাখার জন্য ছোট একটি ওয়েব সার্ভার
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain")
        self.end_headers()
        self.wfile.write(b"Bot is running!")

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain")
        self.end_headers()

    def log_message(self, format, *args):
        return


def run_web_server() -> None:
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    logger.info("Health check server running on port %s", port)
    server.serve_forever()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_text(
            "আমি চালু আছি! আমাকে আপনার চ্যানেলে Admin হিসেবে যুক্ত করুন (Post ও Delete পারমিশনসহ)।"
        )


async def process_media_group(
    key: tuple[int, str], context: ContextTypes.DEFAULT_TYPE
) -> None:
    await asyncio.sleep(1.5)
    msg_ids = sorted(media_groups.pop(key, []))
    if not msg_ids:
        return

    chat_id = key[0]
    try:
        # ফরওয়ার্ড ট্যাগ ছাড়া অ্যালবাম কপি করে পোস্ট করা
        await context.bot.copy_messages(
            chat_id=chat_id,
            from_chat_id=chat_id,
            message_ids=msg_ids,
        )
        # আগের ফরওয়ার্ড করা মেসেজগুলো ডিলিট করা
        await context.bot.delete_messages(
            chat_id=chat_id,
            message_ids=msg_ids,
        )
    except Exception as e:
        logger.error("Media group repost failed in %s: %s", chat_id, e)


async def handle_forwarded_channel_post(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    msg = update.channel_post
    if not msg or not msg.forward_origin:
        return

    # যদি অ্যালবাম (একাধিক ছবি/ভিডিও একসাথে) হয়
    if msg.media_group_id:
        key = (msg.chat_id, msg.media_group_id)
        if key not in media_groups:
            media_groups[key] = [msg.message_id]
            asyncio.create_task(process_media_group(key, context))
        else:
            media_groups[key].append(msg.message_id)
        return

    # সিঙ্গেল মেসেজ (Text, Photo, Video, Audio, Document ইত্যাদি)
    try:
        # copy_message ব্যবহার করলে Forwarded from লেখা থাকে না
        await context.bot.copy_message(
            chat_id=msg.chat_id,
            from_chat_id=msg.chat_id,
            message_id=msg.message_id,
        )
        await msg.delete()
    except Exception as e:
        logger.error("Message repost failed in %s: %s", msg.chat_id, e)


def main() -> None:
    bot_token = os.environ.get("BOT_TOKEN")
    if not bot_token:
        raise ValueError("BOT_TOKEN environment variable সেট করা হয়নি!")

    # Render-এর জন্য পোর্ট ওপেন রাখা
    threading.Thread(target=run_web_server, daemon=True).start()

    app = ApplicationBuilder().token(bot_token).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(
        MessageHandler(
            filters.UpdateType.CHANNEL_POST & filters.FORWARDED,
            handle_forwarded_channel_post,
        )
    )

    logger.info("Bot polling started...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

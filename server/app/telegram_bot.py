"""Telegram bot: nut bam, go chu, va gui VOICE (tieng Viet) de dieu khien."""
import asyncio
import logging
import subprocess
import tempfile
from pathlib import Path

import speech_recognition as sr
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

from .assistant import handle_text, run_command, status_text
from .config import Config
from .mqtt_bridge import MqttBridge

log = logging.getLogger("telegram")

KEYBOARD = InlineKeyboardMarkup([
    [InlineKeyboardButton("💡 Bật đèn", callback_data="light:on"),
     InlineKeyboardButton("💡 Tắt đèn", callback_data="light:off")],
    [InlineKeyboardButton("🌀 Bật quạt", callback_data="fan:on"),
     InlineKeyboardButton("🌀 Tắt quạt", callback_data="fan:off")],
    [InlineKeyboardButton("🚪 Mở cửa", callback_data="door:open"),
     InlineKeyboardButton("🚪 Đóng cửa", callback_data="door:close"),
     InlineKeyboardButton("🤖 Tự động", callback_data="door:auto")],
    [InlineKeyboardButton("⛔ Tắt hết", callback_data="all:off"),
     InlineKeyboardButton("🔄 Trạng thái", callback_data="status:")],
])


def transcribe_ogg(ogg_path: str) -> str:
    """Telegram voice (ogg/opus) -> wav -> Google Speech (vi-VN, mien phi)."""
    wav = ogg_path + ".wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", ogg_path,
                    "-ar", "16000", "-ac", "1", wav], check=True)
    r = sr.Recognizer()
    with sr.AudioFile(wav) as src:
        audio = r.record(src)
    return r.recognize_google(audio, language="vi-VN")


def build(cfg: Config, bridge: MqttBridge) -> Application:
    app = Application.builder().token(cfg.telegram_token).build()

    async def allowed(update: Update) -> bool:
        chat_id = update.effective_chat.id
        if chat_id in cfg.allowed_chat_ids:
            return True
        await update.effective_message.reply_text(
            f"🔒 Chưa được cấp quyền.\nChat ID của bạn: {chat_id}\n"
            f"Thêm vào ALLOWED_CHAT_IDS trong server/.env rồi khởi động lại server.")
        return False

    async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not await allowed(update):
            return
        await update.message.reply_text(
            "🏠 Smart Home AIoT\nBấm nút, gõ lệnh (vd: “bật đèn và quạt”) "
            "hoặc gửi tin nhắn thoại 🎤.\n\n" + status_text(bridge),
            reply_markup=KEYBOARD)

    async def status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if await allowed(update):
            await update.message.reply_text(status_text(bridge), reply_markup=KEYBOARD)

    async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        q = update.callback_query
        await q.answer()
        if not await allowed(update):
            return
        device, state = q.data.split(":")
        msg = status_text(bridge) if device == "status" else await run_command(bridge, device, state)
        await q.message.reply_text(msg, reply_markup=KEYBOARD)

    async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if await allowed(update):
            await update.message.reply_text(await handle_text(bridge, update.message.text))

    async def on_voice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not await allowed(update):
            return
        f = await update.message.voice.get_file()
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "voice.ogg")
            await f.download_to_drive(path)
            try:
                text = await asyncio.to_thread(transcribe_ogg, path)
            except sr.UnknownValueError:
                await update.message.reply_text("🎤 Không nghe rõ, bạn nói lại nhé.")
                return
            except Exception as e:  # mat mang, thieu ffmpeg...
                log.exception("voice")
                await update.message.reply_text(f"🎤 Lỗi nhận giọng nói: {e}")
                return
        reply = await handle_text(bridge, text)
        await update.message.reply_text(f"🎤 “{text}”\n{reply}")

    app.add_handler(CommandHandler(["start", "menu"], start))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.VOICE, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    return app

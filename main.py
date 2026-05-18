import os
import logging
import tempfile
from telegram import Update, Chat
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    filters, ContextTypes
)
from openai import OpenAI

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
PORT = int(os.environ.get("PORT", 8080))

openai_client = OpenAI(api_key=OPENAI_API_KEY)

# ==========================================
# ПРАВИЛА ДЛЯ КАЖДОГО ТОПИКА
# ==========================================
RULES = {
    "проекты": """
📁 *ZIZ | Проекты — Правила*

1. Каждый проект — отдельное обсуждение
2. Указывай название проекта в начале
3. Дедлайны и статусы обновляй регулярно
4. Проблемы пиши сразу — не откладывай
5. Оффтоп → в Общий чат
""",
    "идеи": """
💡 *ZIZ | Идеи и Предложения — Правила*

1. Любые идеи приветствуются!
2. Описывай идею чётко: что + зачем
3. Критикуй конструктивно
4. Голосуй за идеи реакциями 👍👎
5. Принятые идеи → в Проекты
""",
    "созвоны": """
📅 *ZIZ | Созвоны и Онлайн встречи — Правила*

1. Анонс созвона минимум за 1 час
2. Указывай: тема, время, участники
3. После созвона — краткое резюме сюда
4. Записи встреч тоже сюда
5. Опоздание → предупреди заранее
""",
    "общий": """
💬 *ZIZ | Общий чат — Правила*

1. Для всей команды ZIZ
2. Уважение к каждому
3. Рабочие темы — приоритет
4. Без спама и рекламы
5. Личные вопросы → в личку
""",
    "договора": """
📝 *ZIZ | Договора и Сертификаты — Правила*

1. Только официальные документы
2. Указывай: тип документа, дата, стороны
3. Сертификаты команды тоже сюда 🎓
4. Конфиденциальные данные — осторожно
5. Вопросы по документам → сюда
""",
    "встречи": """
🔵 *ZIZ | Встречи — Правила*

1. Расписание встреч команды
2. Указывай: место, время, повестка
3. Подтверждение участия обязательно
4. Итоги встречи → публикуй здесь
5. Перенос → предупреди за 2 часа
"""
}

WELCOME_MESSAGES = {
    "проекты": "📁 Добро пожаловать в *ZIZ | Проекты*!\nНапиши /rules для правил.",
    "идеи": "💡 Добро пожаловать в *ZIZ | Идеи и Предложения*!\nНапиши /rules для правил.",
    "созвоны": "📅 Добро пожаловать в *ZIZ | Созвоны и Онлайн встречи*!\nНапиши /rules для правил.",
    "общий": "💬 Добро пожаловать в *ZIZ | Общий чат*!\nНапиши /rules для правил.",
    "договора": "📝 Добро пожаловать в *ZIZ | Договора и Сертификаты*!\nНапиши /rules для правил.",
    "встречи": "🔵 Добро пожаловать в *ZIZ | Встречи*!\nНапиши /rules для правил."
}

def get_chat_type(title: str) -> str:
    t = (title or "").lower()
    if "проект" in t: return "проекты"
    if "иде" in t: return "идеи"
    if "созвон" in t: return "созвоны"
    if "общий" in t: return "общий"
    if "договор" in t or "сертификат" in t: return "договора"
    if "встреч" in t: return "встречи"
    return None

# ==========================================
# ГОЛОСОВЫЕ → ТЕКСТ
# ==========================================
async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    if not message or not message.voice:
        return

    await message.reply_text("🎤 Распознаю голосовое сообщение...")

    try:
        voice_file = await context.bot.get_file(message.voice.file_id)

        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as tmp:
            tmp_path = tmp.name

        await voice_file.download_to_drive(tmp_path)

        with open(tmp_path, "rb") as audio_file:
            transcript = openai_client.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                language="ru"
            )

        text = transcript.text
        os.unlink(tmp_path)

        sender = message.from_user.first_name or "Участник"
        await message.reply_text(
            f"📝 *Расшифровка от {sender}:*\n\n{text}",
            parse_mode="Markdown"
        )

    except Exception as e:
        logger.error(f"Voice error: {e}")
        await message.reply_text("❌ Не удалось распознать. Попробуй ещё раз.")

# ==========================================
# КОМАНДЫ
# ==========================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type in [Chat.GROUP, Chat.SUPERGROUP]:
        ct = get_chat_type(chat.title or "")
        msg = WELCOME_MESSAGES.get(ct, "👋 *ZIZ Bot* активирован!\nНапиши /rules для правил.")
    else:
        msg = (
            "👋 Привет! Я *ZIZ Manager Bot*\n\n"
            "Что умею:\n"
            "🎤 Голосовые → текст (автоматически)\n"
            "📋 /rules — правила чата\n"
            "💬 /chats — список топиков\n"
            "❓ /help — помощь"
        )
    await update.message.reply_text(msg, parse_mode="Markdown")

async def rules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    ct = get_chat_type(chat.title or "")
    msg = RULES.get(ct, "ℹ️ Правила не настроены. Свяжись с администратором.")
    await update.message.reply_text(msg, parse_mode="Markdown")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "*ZIZ Bot — Команды:*\n\n"
        "/start — приветствие\n"
        "/rules — правила этого топика\n"
        "/chats — все топики ZIZ\n"
        "/help — список команд\n\n"
        "🎤 Отправь голосовое — получишь текст!",
        parse_mode="Markdown"
    )

async def chats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "*Топики ZIZ INC:*\n\n"
        "📁 ZIZ | Проекты\n"
        "💡 ZIZ | Идеи и Предложения\n"
        "📅 ZIZ | Созвоны и Онлайн встречи\n"
        "💬 ZIZ | Общий чат\n"
        "📝 ZIZ | Договора и Сертификаты\n"
        "🔵 ZIZ | Встречи",
        parse_mode="Markdown"
    )

async def welcome_new_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    for member in update.message.new_chat_members:
        if member.is_bot:
            continue
        name = member.first_name or "Новый участник"
        await update.message.reply_text(
            f"👋 *{name}* присоединился к ZIZ INC!\n"
            f"Напиши /rules чтобы ознакомиться с правилами.",
            parse_mode="Markdown"
        )

# ==========================================
# ЗАПУСК
# ==========================================
def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("rules", rules))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("chats", chats))
    app.add_handler(MessageHandler(filters.VOICE, handle_voice))
    app.add_handler(MessageHandler(
        filters.StatusUpdate.NEW_CHAT_MEMBERS,
        welcome_new_member
    ))

    if WEBHOOK_URL:
        logger.info("Starting with webhook...")
        app.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            webhook_url=f"{WEBHOOK_URL}/{BOT_TOKEN}"
        )
    else:
        logger.info("Starting with polling...")
        app.run_polling()

if __name__ == "__main__":
    main()

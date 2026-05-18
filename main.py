import os
import html
import logging
import tempfile

from telegram import Update, Chat
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
from openai import OpenAI


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").strip().rstrip("/")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
PORT = int(os.environ.get("PORT", "8080"))

openai_client: OpenAI | None = None


RULES = {
    "проекты": """
📁 ZIZ | Проекты: Правила

1. Каждый проект: отдельное обсуждение
2. Указывай название проекта в начале
3. Дедлайны и статусы обновляй регулярно
4. Проблемы пиши сразу, не откладывай
5. Оффтоп отправляй в Общий чат
""",
    "идеи": """
💡 ZIZ | Идеи и Предложения: Правила

1. Любые идеи приветствуются
2. Описывай идею чётко: что и зачем
3. Критикуй конструктивно
4. Голосуй за идеи реакциями 👍👎
5. Принятые идеи переносим в Проекты
""",
    "созвоны": """
📅 ZIZ | Созвоны и Онлайн встречи: Правила

1. Анонс созвона минимум за 1 час
2. Указывай тему, время и участников
3. После созвона отправляй краткое резюме
4. Записи встреч тоже сюда
5. Если опаздываешь, предупреди заранее
""",
    "общий": """
💬 ZIZ | Общий чат: Правила

1. Для всей команды ZIZ
2. Уважение к каждому
3. Рабочие темы в приоритете
4. Без спама и рекламы
5. Личные вопросы лучше писать в личку
""",
    "договора": """
📝 ZIZ | Договора и Сертификаты: Правила

1. Только официальные документы
2. Указывай тип документа, дату и стороны
3. Сертификаты команды тоже сюда 🎓
4. С конфиденциальными данными аккуратно
5. Вопросы по документам писать сюда
""",
    "встречи": """
🔵 ZIZ | Встречи: Правила

1. Расписание встреч команды
2. Указывай место, время и повестку
3. Подтверждение участия обязательно
4. Итоги встречи публикуй здесь
5. О переносе предупреждай заранее
""",
}


WELCOME_MESSAGES = {
    "проекты": "📁 Добро пожаловать в ZIZ | Проекты!\nНапиши /rules для правил.",
    "идеи": "💡 Добро пожаловать в ZIZ | Идеи и Предложения!\nНапиши /rules для правил.",
    "созвоны": "📅 Добро пожаловать в ZIZ | Созвоны и Онлайн встречи!\nНапиши /rules для правил.",
    "общий": "💬 Добро пожаловать в ZIZ | Общий чат!\nНапиши /rules для правил.",
    "договора": "📝 Добро пожаловать в ZIZ | Договора и Сертификаты!\nНапиши /rules для правил.",
    "встречи": "🔵 Добро пожаловать в ZIZ | Встречи!\nНапиши /rules для правил.",
}


def get_required_env(name: str, value: str) -> str:
    if not value:
        raise RuntimeError(f"Environment variable {name} is not set")
    return value


def get_openai_client() -> OpenAI:
    global openai_client

    if openai_client is not None:
        return openai_client

    if not OPENAI_API_KEY:
        raise RuntimeError("Environment variable OPENAI_API_KEY is not set")

    openai_client = OpenAI(api_key=OPENAI_API_KEY)
    return openai_client


def get_chat_type(title: str) -> str | None:
    text = (title or "").lower()

    if "проект" in text:
        return "проекты"

    if "иде" in text:
        return "идеи"

    if "созвон" in text:
        return "созвоны"

    if "общий" in text:
        return "общий"

    if "договор" in text or "сертификат" in text:
        return "договора"

    if "встреч" in text:
        return "встречи"

    return None


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message

    if not message or not message.voice:
        return

    await message.reply_text("🎤 Распознаю голосовое сообщение...")

    tmp_path: str | None = None

    try:
        client = get_openai_client()

        voice_file = await context.bot.get_file(message.voice.file_id)

        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as tmp:
            tmp_path = tmp.name

        await voice_file.download_to_drive(tmp_path)

        with open(tmp_path, "rb") as audio_file:
            transcript = client.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                language="ru",
            )

        sender = message.from_user.first_name if message.from_user else "Участник"
        safe_sender = html.escape(sender or "Участник")
        safe_text = html.escape(transcript.text or "")

        await message.reply_text(
            f"📝 <b>Расшифровка от {safe_sender}:</b>\n\n{safe_text}",
            parse_mode=ParseMode.HTML,
        )

    except Exception as error:
        logger.exception("Voice recognition error: %s", error)
        await message.reply_text("❌ Не удалось распознать. Попробуй ещё раз.")

    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    message = update.message

    if not message:
        return

    if chat and chat.type in (Chat.GROUP, Chat.SUPERGROUP):
        chat_type = get_chat_type(chat.title or "")
        text = WELCOME_MESSAGES.get(
            chat_type,
            "👋 ZIZ Bot активирован!\nНапиши /rules для правил.",
        )
    else:
        text = (
            "👋 Привет! Я ZIZ Manager Bot\n\n"
            "Что умею:\n"
            "🎤 Голосовые в текст автоматически\n"
            "📋 /rules: правила чата\n"
            "💬 /chats: список топиков\n"
            "❓ /help: помощь"
        )

    await message.reply_text(text)


async def rules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    message = update.message

    if not message:
        return

    chat_type = get_chat_type(chat.title if chat else "")
    text = RULES.get(chat_type, "ℹ️ Правила не настроены. Свяжись с администратором.")

    await message.reply_text(text)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message

    if not message:
        return

    await message.reply_text(
        "ZIZ Bot: Команды\n\n"
        "/start: приветствие\n"
        "/rules: правила этого топика\n"
        "/chats: все топики ZIZ\n"
        "/help: список команд\n\n"
        "🎤 Отправь голосовое сообщение, и я верну текст."
    )


async def chats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message

    if not message:
        return

    await message.reply_text(
        "Топики ZIZ INC:\n\n"
        "📁 ZIZ | Проекты\n"
        "💡 ZIZ | Идеи и Предложения\n"
        "📅 ZIZ | Созвоны и Онлайн встречи\n"
        "💬 ZIZ | Общий чат\n"
        "📝 ZIZ | Договора и Сертификаты\n"
        "🔵 ZIZ | Встречи"
    )


async def welcome_new_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message

    if not message or not message.new_chat_members:
        return

    for member in message.new_chat_members:
        if member.is_bot:
            continue

        name = html.escape(member.first_name or "Новый участник")

        await message.reply_text(
            f"👋 <b>{name}</b> присоединился к ZIZ INC!\n"
            "Напиши /rules чтобы ознакомиться с правилами.",
            parse_mode=ParseMode.HTML,
        )


def main() -> None:
    token = get_required_env("BOT_TOKEN", BOT_TOKEN)

    application = Application.builder().token(token).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("rules", rules))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("chats", chats))
    application.add_handler(MessageHandler(filters.VOICE, handle_voice))
    application.add_handler(
        MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_member)
    )

    if WEBHOOK_URL:
        webhook_path = token
        full_webhook_url = f"{WEBHOOK_URL}/{webhook_path}"

        logger.info("Starting webhook on 0.0.0.0:%s", PORT)

        application.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path=webhook_path,
            webhook_url=full_webhook_url,
            drop_pending_updates=True,
        )
    else:
        logger.info("Starting polling")
        application.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

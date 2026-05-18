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


# ==========================================
# ID ТОПИКОВ TELEGRAM
# ==========================================
# У тебя точно:
# ZIZ | Общий чат = 5
#
# Если какой-то топик покажет неправильные правила,
# зайди в этот топик и напиши /topic
# бот покажет ID топика.
TOPIC_TYPES = {
    1: "проекты",
    2: "проекты",
    3: "встречи",
    4: "договора",
    5: "общий",
    6: "созвоны",
    7: "идеи",
}


# ==========================================
# ПРАВИЛА ДЛЯ КАЖДОГО ТОПИКА
# ==========================================
RULES = {
    "проекты": """
📁 <b>ZIZ | Проекты — Правила</b>

1. Каждый проект обсуждаем в отдельной ветке или сообщении
2. В начале сообщения указываем название проекта
3. По задачам пишем статус: todo, in progress, done
4. Дедлайны указываем сразу
5. Проблемы и блокеры пишем без задержки
6. Оффтоп переносим в Общий чат
""",

    "идеи": """
💡 <b>ZIZ | Идеи и Предложения — Правила</b>

1. Любую идею можно предлагать свободно
2. Пиши коротко: проблема, решение, польза
3. Критикуем идею, а не человека
4. За хорошие идеи ставим реакции
5. Принятые идеи переносим в Проекты
""",

    "созвоны": """
📅 <b>ZIZ | Созвоны и Онлайн встречи — Правила</b>

1. Созвон анонсируем заранее
2. Указываем тему, время и участников
3. Ссылку на встречу отправляем сюда
4. После созвона пишем краткие итоги
5. Если опаздываешь, предупреди заранее
""",

    "общий": """
💬 <b>ZIZ | Общий чат — Правила</b>

1. Общаемся уважительно
2. Рабочие вопросы пишем понятно и по делу
3. Без спама, рекламы и лишнего флуда
4. Срочные вопросы отмечаем отдельно
5. Личные вопросы лучше писать в личку
""",

    "договора": """
📝 <b>ZIZ | Договора и Сертификаты — Правила</b>

1. Сюда отправляем только документы
2. Указываем название, дату и ответственного
3. Конфиденциальные данные не публикуем без необходимости
4. Финальные версии подписываем понятно
5. Вопросы по документам пишем в этом топике
""",

    "встречи": """
🔵 <b>ZIZ | Встречи — Правила</b>

1. Указываем дату, время и место встречи
2. Пишем повестку заранее
3. Участники подтверждают участие
4. После встречи отправляем итоги
5. О переносе предупреждаем заранее
"""
}


WELCOME_MESSAGES = {
    "проекты": "📁 Добро пожаловать в <b>ZIZ | Проекты</b>!\nНапиши /rules для правил.",
    "идеи": "💡 Добро пожаловать в <b>ZIZ | Идеи и Предложения</b>!\nНапиши /rules для правил.",
    "созвоны": "📅 Добро пожаловать в <b>ZIZ | Созвоны и Онлайн встречи</b>!\nНапиши /rules для правил.",
    "общий": "💬 Добро пожаловать в <b>ZIZ | Общий чат</b>!\nНапиши /rules для правил.",
    "договора": "📝 Добро пожаловать в <b>ZIZ | Договора и Сертификаты</b>!\nНапиши /rules для правил.",
    "встречи": "🔵 Добро пожаловать в <b>ZIZ | Встречи</b>!\nНапиши /rules для правил.",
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


def get_chat_type_by_title(title: str | None) -> str | None:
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


def get_chat_type_from_update(update: Update) -> str | None:
    message = update.message
    chat = update.effective_chat

    if not message:
        return None

    thread_id = message.message_thread_id

    if thread_id in TOPIC_TYPES:
        return TOPIC_TYPES[thread_id]

    by_title = get_chat_type_by_title(chat.title if chat else None)

    if by_title:
        return by_title

    if chat and chat.type in (Chat.GROUP, Chat.SUPERGROUP) and thread_id is None:
        return "проекты"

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
        chat_type = get_chat_type_from_update(update)

        text = WELCOME_MESSAGES.get(
            chat_type,
            "👋 <b>ZIZ Bot</b> активирован!\nНапиши /rules для правил.",
        )

    else:
        text = (
            "👋 Привет! Я <b>ZIZ Manager Bot</b>\n\n"
            "Что умею:\n"
            "🎤 Голосовые в текст автоматически\n"
            "📋 /rules — правила чата или топика\n"
            "💬 /chats — список топиков\n"
            "🧩 /topic — узнать ID текущего топика\n"
            "❓ /help — помощь"
        )

    await message.reply_text(text, parse_mode=ParseMode.HTML)


async def rules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message

    if not message:
        return

    chat_type = get_chat_type_from_update(update)

    if chat_type and chat_type in RULES:
        await message.reply_text(RULES[chat_type], parse_mode=ParseMode.HTML)
        return

    thread_id = message.message_thread_id

    await message.reply_text(
        "ℹ️ Правила не настроены для этого топика.\n\n"
        f"ID этого топика: <code>{thread_id}</code>\n\n"
        "Напиши этот ID в TOPIC_TYPES в main.py.",
        parse_mode=ParseMode.HTML,
    )


async def topic(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message

    if not message:
        return

    thread_id = message.message_thread_id
    chat_type = get_chat_type_from_update(update)

    await message.reply_text(
        f"🧩 ID этого топика: <code>{thread_id}</code>\n"
        f"Тип по коду: <b>{html.escape(chat_type or 'не найден')}</b>",
        parse_mode=ParseMode.HTML,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message

    if not message:
        return

    await message.reply_text(
        "<b>ZIZ Bot — Команды</b>\n\n"
        "/start — приветствие\n"
        "/rules — правила этого топика\n"
        "/chats — все топики ZIZ\n"
        "/topic — узнать ID текущего топика\n"
        "/help — список команд\n\n"
        "🎤 Отправь голосовое сообщение, и я верну текст.",
        parse_mode=ParseMode.HTML,
    )


async def chats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message

    if not message:
        return

    await message.reply_text(
        "<b>Топики ZIZ INC</b>\n\n"
        "📁 ZIZ | Проекты\n"
        "💡 ZIZ | Идеи и Предложения\n"
        "📅 ZIZ | Созвоны и Онлайн встречи\n"
        "💬 ZIZ | Общий чат\n"
        "📝 ZIZ | Договора и Сертификаты\n"
        "🔵 ZIZ | Встречи",
        parse_mode=ParseMode.HTML,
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

    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("rules", rules))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("chats", chats))
    app.add_handler(CommandHandler("topic", topic))
    app.add_handler(MessageHandler(filters.VOICE, handle_voice))
    app.add_handler(
        MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_member)
    )

    if WEBHOOK_URL:
        webhook_path = token
        full_webhook_url = f"{WEBHOOK_URL}/{webhook_path}"

        logger.info("Starting webhook on 0.0.0.0:%s", PORT)

        app.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path=webhook_path,
            webhook_url=full_webhook_url,
            drop_pending_updates=True,
        )
    else:
        logger.info("Starting polling")
        app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

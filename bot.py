"""Telegram group assistant & referee bot for CS2 LAN tournament (aiogram 3.x)."""

from __future__ import annotations

import asyncio
import logging
import os
import re
from collections import defaultdict

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatType, ParseMode
from aiogram.filters import Command
from aiogram.types import Message
from dotenv import load_dotenv
from google import genai
from google.genai import types

from database import TournamentDB

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("cs2_bot")

router = Router()

# Initialized at startup
_db: TournamentDB | None = None
_llm_client: genai.Client | None = None
_bot_username: str = ""
_bot_id: int = 0


def get_db() -> TournamentDB:
    global _db
    if _db is None:
        _db = TournamentDB()
    return _db


def get_app_url() -> str:
    return os.getenv("STREAMLIT_APP_URL", "https://your-app.streamlit.app")


def get_llm_client() -> genai.Client | None:
    global _llm_client
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    if _llm_client is None:
        _llm_client = genai.Client(api_key=api_key)
    return _llm_client


# ------------------------------------------------------------------
# Formatting helpers
# ------------------------------------------------------------------


def format_info_text(db: TournamentDB) -> str:
    info = db.get_tournament_info()
    return (
        f"🎯 <b>{info['title']}</b>\n\n"
        f"🕒 <b>Когда:</b> {info['date_time']}\n"
        f"📍 <b>Где:</b> {info['location']}\n"
        f"💰 <b>Взнос:</b> {info['budget']}\n"
        f"🏆 <b>Формат:</b> {info['format_rules']}\n"
        f"🔌 <b>Подключение:</b> <code>{info['server_connect']}</code>\n\n"
        f"📋 <b>Чек-лист перед выходом:</b>\n{info['checklist']}"
    )


def format_players_text(db: TournamentDB) -> str:
    players = db.get_players()
    going = [p for p in players if p.get("status") == "Идет"]
    thinking = [p for p in players if p.get("status") == "Думает"]
    passed = [p for p in players if p.get("status") == "Пас"]

    lines = [f"✅ <b>Идут ({len(going)} чел.):</b>"]
    if going:
        lines.extend(
            f"• {p['name']} (рейтинг {p['player_rating']})" for p in going
        )
    else:
        lines.append("Пока никто не подтвердил участие.")

    if thinking:
        lines.append(f"\n🤔 <b>Думают ({len(thinking)} чел.):</b>")
        lines.append(", ".join(p["name"] for p in thinking))

    if passed:
        lines.append(f"\n❌ <b>Пас ({len(passed)} чел.):</b>")
        lines.append(", ".join(p["name"] for p in passed))

    return "\n".join(lines)


def format_teams_text(db: TournamentDB) -> str:
    teams_rows = db.get_teams()
    if not teams_rows:
        return "⚔️ Составы команд еще не сформированы. Ждем завершения чекина!"

    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in teams_rows:
        grouped[row["team_name"]].append(row)

    lines = ["⚔️ <b>Актуальные составы команд:</b>"]
    for team_name, members in grouped.items():
        avg = sum(int(m["rating"]) for m in members) / len(members)
        lines.append(f"\n<b>{team_name}</b> (ср. рейтинг: {avg:.2f}):")
        for idx, m in enumerate(members, start=1):
            lines.append(f"  {idx}. {m['player_name']} — {m['rating']}")
    return "\n".join(lines)


def build_llm_system_prompt(db: TournamentDB) -> str:
    info = db.get_tournament_info()
    players = db.get_players()
    teams_rows = db.get_teams()
    app_url = get_app_url()

    going = [f"{p['name']} (рейтинг {p['player_rating']})" for p in players if p.get("status") == "Идет"]
    thinking = [p["name"] for p in players if p.get("status") == "Думает"]
    passed = [p["name"] for p in players if p.get("status") == "Пас"]

    grouped: dict[str, list[str]] = defaultdict(list)
    for row in teams_rows:
        grouped[row["team_name"]].append(f"{row['player_name']} ({row['rating']})")

    teams_summary = (
        "\n".join(f"- {name}: {', '.join(members)}" for name, members in grouped.items())
        if grouped
        else "Составы еще не сформированы."
    )

    return (
        "Ты — дружелюбный бот-судья и ассистент дружеского LAN-турнира по Counter-Strike 2 (CS2).\n"
        "Отвечай кратко, дружелюбно, по делу и в легкой киберспортивной стилистике CS2 "
        "(можно умеренно использовать термины вроде GLHF, на эко, раскидка, флешка, но без перебора).\n"
        "Отвечай строго на основе актуальных данных турнира ниже. Если информации нет, честно скажи об этом "
        "и предложи уточнить у организатора.\n\n"
        "=== АКТУАЛЬНЫЕ ДАННЫЕ ТУРНИРА ===\n"
        f"Название: {info['title']}\n"
        f"Дата и время: {info['date_time']}\n"
        f"Место / клуб: {info['location']}\n"
        f"Стоимость / бюджет: {info['budget']}\n"
        f"Формат и правила: {info['format_rules']}\n"
        f"Подключение к серверу/лобби: {info['server_connect']}\n"
        f"Чек-лист перед выходом:\n{info['checklist']}\n"
        f"Ссылка на веб-панель чекина: {app_url}\n\n"
        f"Подтвердили участие (Идет, {len(going)} чел.): {', '.join(going) if going else 'пока никого'}\n"
        f"Думают ({len(thinking)} чел.): {', '.join(thinking) if thinking else 'нет'}\n"
        f"Пас ({len(passed)} чел.): {', '.join(passed) if passed else 'нет'}\n\n"
        f"Сформированные команды:\n{teams_summary}\n"
    )


# ------------------------------------------------------------------
# Slash commands
# ------------------------------------------------------------------


@router.message(Command("info"))
async def cmd_info(message: Message) -> None:
    db = get_db()
    await message.reply(format_info_text(db))


@router.message(Command("players"))
async def cmd_players(message: Message) -> None:
    db = get_db()
    await message.reply(format_players_text(db))


@router.message(Command("teams"))
async def cmd_teams(message: Message) -> None:
    db = get_db()
    await message.reply(format_teams_text(db))


@router.message(Command("link"))
async def cmd_link(message: Message) -> None:
    url = get_app_url()
    await message.reply(
        f"🌐 <b>Веб-панель турнира (чекин, рейтинг, составы):</b>\n{url}"
    )


# ------------------------------------------------------------------
# Mentions & replies -> LLM
# ------------------------------------------------------------------


def _is_triggered_in_group(message: Message) -> bool:
    """Return True if bot is mentioned by @username or message replies to the bot."""
    if message.chat.type == ChatType.PRIVATE:
        return True

    if (
        message.reply_to_message
        and message.reply_to_message.from_user
        and message.reply_to_message.from_user.id == _bot_id
    ):
        return True

    text = message.text or message.caption or ""
    if _bot_username and f"@{_bot_username.lower()}" in text.lower():
        return True

    return False


def _strip_bot_mention(text: str) -> str:
    if not _bot_username:
        return text.strip()
    pattern = re.compile(rf"@{re.escape(_bot_username)}\b", re.IGNORECASE)
    return pattern.sub("", text).strip()


@router.message(F.text)
async def handle_text_message(message: Message) -> None:
    if not message.text or message.text.startswith("/"):
        return

    if not _is_triggered_in_group(message):
        return

    user_question = _strip_bot_mention(message.text)
    if not user_question:
        await message.reply(
            "На связи! Спроси что-нибудь о турнире или используй /info, /players, /teams, /link."
        )
        return

    client = get_llm_client()
    if client is None:
        await message.reply(
            "LLM-модуль не настроен (не задан GEMINI_API_KEY). "
            "Используй команды /info, /players, /teams, /link."
        )
        return

    db = get_db()
    system_prompt = build_llm_system_prompt(db)
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    try:
        response = await client.aio.models.generate_content(
            model=model,
            contents=user_question,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.5,
                max_output_tokens=450,
            ),
        )
        answer = (response.text or "").strip()
        if not answer:
            answer = "Не удалось сформулировать ответ, попробуй спросить иначе!"
        await message.reply(answer, parse_mode=None)
    except Exception as exc:
        logger.exception("LLM request failed: %s", exc)
        await message.reply(
            "Небольшой лаг на сервере ИИ-судьи 😅 Попробуй еще раз или нажми /info."
        )


async def main() -> None:
    global _bot_username, _bot_id

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Не задан TELEGRAM_BOT_TOKEN в переменных окружения / .env")

    bot = Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    me = await bot.get_me()
    _bot_username = me.username or ""
    _bot_id = me.id
    logger.info("Bot started as @%s (id=%s), storage=%s", _bot_username, _bot_id, get_db().backend_name)

    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

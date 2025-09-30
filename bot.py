import base64
import datetime
import os
import re
from io import BytesIO
import subprocess
from typing import List, Optional
import httpx
from aiogram import Bot, Dispatcher
from aiogram import types
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, InlineQuery, InlineQueryResultArticle, InputTextMessageContent, BufferedInputFile
import hashlib
from aiogram.filters import Command
import asyncio
import sqlite3
from dotenv import load_dotenv
import logging

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
BACKEND_URL = os.getenv("BACKEND_URL")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("bot")

DB_PATH = "bot.db"

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

BOT_USERNAME = None

WORD_PATTERN = re.compile(r"^[\wа-яА-ЯёЁ-]{2,}$")


async def ensure_bot_username():
    global BOT_USERNAME
    if not BOT_USERNAME:
        me = await bot.get_me()
        BOT_USERNAME = (me.username or "").lower()

class Database:
    """
    A class for managing user data and streaks in SQLite database.


    This class creates and maintains a simple database with a subscribers table
    that stores information about chat IDs, streaks, last answers, and current words.
    """
    def __init__(self, db_path: str = DB_PATH):
        """
        Initialize database connection and ensure required tables exist.


        :param db_path: Path to SQLite database file.
        """
        self.db_path = db_path
        self._init_tables()

    def _init_tables(self):
        """
        Create the subscribers table if it does not exist.
        Table schema includes:
        - chat_id (PRIMARY KEY)
        - streak (consecutive correct answers)
        - last_answer_date (date of last answer)
        - current_word (daily assigned word)
        """
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("""
            CREATE TABLE IF NOT EXISTS subscribers (
                chat_id INTEGER PRIMARY KEY,
                streak INTEGER DEFAULT 0,
                last_answer_date TEXT,
                current_word TEXT
            );
            """)
            conn.commit()

    def add_subscriber(self, chat_id: int):
        """
        Add a new subscriber to the database.


        :param chat_id: Telegram chat ID of the subscriber.
        """
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("INSERT INTO subscribers (chat_id) VALUES (?)", (chat_id,))
            conn.commit()

    def remove_subscriber(self, chat_id: int):
        """
        Remove a subscriber from the database.


        :param chat_id: Telegram chat ID to be removed.
        """
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM subscribers WHERE chat_id = ?", (chat_id,))
            conn.commit()

    def get_subscribers(self) -> List[int]:
        """
        Retrieve all subscribers.


        :return: List of chat IDs.
        """
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("SELECT chat_id FROM subscribers")
            rows = cur.fetchall()
        return [row[0] for row in rows]

    def set_daily_word(self, chat_id: int, word: str):
        """
        Assign a daily word to a subscriber.


        :param chat_id: Telegram chat ID.
        :param word: Word of the day.
        """

        today = datetime.date.today().isoformat()
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("UPDATE subscribers SET last_answer_date = ?, current_word = ? WHERE chat_id = ?",
                        (today, word, chat_id))
            conn.commit()

    def get_daily_word(self, chat_id: int) -> Optional[str]:
        """
        Get the daily word for a subscriber.


        :param chat_id: Telegram chat ID.
        :return: Word of the day or None if not set.
        """
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("SELECT current_word FROM subscribers WHERE chat_id = ?", (chat_id,))
            row = cur.fetchone()
            return row[0] if row else None

    def get_streak(self, chat_id: int) -> int:
        """
        Get the current streak for a subscriber.


        :param chat_id: Telegram chat ID.
        :return: Streak count.
        """
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("SELECT streak FROM subscribers WHERE chat_id = ?", (chat_id,))
            row = cur.fetchone()
            return row[0] if row else 0

    def update_streak(self, chat_id: int, correct: bool):
        """
        Update a subscriber's streak based on their answer.


        - If answer is correct, increment streak.
        - If answer is incorrect or missed, reset streak.


        :param chat_id: Telegram chat ID.
        :param correct: True if answer was correct, False otherwise.
        """
        today = datetime.date.today()
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("SELECT streak, last_answer_date FROM subscribers WHERE chat_id = ?", (chat_id,))
            row = cur.fetchone()
            if row:
                streak, last_date = row
                last_date_obj = datetime.date.fromisoformat(last_date) if last_date else None
                if last_date_obj and (today - last_date_obj).days > 1:
                    streak = 0
                if correct:
                    streak += 1
                else:
                    streak = 0
                cur.execute("UPDATE subscribers SET streak = ?, last_answer_date = ? WHERE chat_id = ?",
                            (streak, today.isoformat(), chat_id))
                conn.commit()

async def translate(text: str) -> tuple[str, Optional[bytes]]:
    """
    Translate text using backend API.


    :param text: Input text to translate.
    :return: Translated text or error message.
    """
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{BACKEND_URL}/translate", json={"text": text}, timeout=30)
        if resp.status_code == 200:
            data = resp.json()
            reply = data.get("reply", "")
            tts_64 = data.get("tts_base64", "")
            audio_bytes = base64.b64decode(tts_64)
            return reply, audio_bytes
        return f"Ошибка: {resp.text}", None

async def simple_translate(word: str) -> list[str]:
    """
    Get simple translations for a word.


    :param word: Word to translate.
    :return: List of translations.
    """
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{BACKEND_URL}/simple_translate", json={"word": word}, timeout=30)
        if resp.status_code == 200:
            return resp.json().get("translations", [])
        return []




def mp3_to_ogg_opus(mp3_bytes: bytes) -> bytes | None:
    p = subprocess.Popen(["ffmpeg", "-i", "pipe:0", "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "pipe:1"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = p.communicate(input=mp3_bytes)
    return out if p.returncode == 0 else None

db  = Database()

@dp.message(Command("subscribe"))
async def subscribe(message: Message):
    """
    Command: /subscribe
    Add current chat to the subscriber list.
    """
    if message.chat.type in ["group", "supergroup", "channel"]:
       return
    db.add_subscriber(message.chat.id)
    await message.answer("Subscribed!")

@dp.message(Command("unsubscribe"))
async def unsubscribe(message: Message):
    """
    Command: /unsubscribe
    Remove current chat from the subscriber list.
    """
    if message.chat.type in ["group", "supergroup", "channel"]:
       return
    db.remove_subscriber(message.chat.id)
    await message.answer("Unsubscribed!")

@dp.message(Command("start"))
async def start_cmd(message: Message):
    """
    Command: /start
    Send a welcome message with instructions.
    """
    if message.chat.type in ["group", "supergroup", "channel"]:
       return
    await message.answer("Hi! Write a phrase or word and I'll translate it into Ukrainian and give contextual examples.")

@dp.message(Command("help"))
async def help(message: Message):
    """
    Command: /help
    Display available commands.
    """
    if message.chat.type in ["group", "supergroup", "channel"]:
       return
    help_text = ("Available commands:\n"
                "/start - get started\n"
                "/subscribe - subscribe to the word of the day\n"
                "/unsubscribe - unsubscribe from the word of the day\n"
                "/streak - check your current streak\n"
                "/flashcards - flashcard practice\n"
                "/dialogue - start a short dialogue\n"
                "/help - show this list")
    await message.answer(help_text)

dialogue_session = {}

@dp.message(Command("dialogue"))
async def dialogue_start(message: types.Message):
    """
    Command: /dialogue
    Start a dialogue session by asking user to choose difficulty level.
    """
    if message.chat.type in ["group", "supergroup", "channel"]:
       return
    chat_id = message.chat.id
    kb = ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="Low")],
        [KeyboardButton(text="Middle")],
        [KeyboardButton(text="Advanced")],
    ], resize_keyboard=True, one_time_keyboard=True)

    dialogue_session[chat_id] = {"active": True, "waiting_level": True}
    await message.answer("Select dialogue level:", reply_markup=kb)


flash_session = {}

@dp.message(Command("flashcards"))
async def flashcards_start(message: Message):
    """
    Command: /flashcards
    Start a flashcard training session by asking user to choose level.
    """
    if message.chat.type in ["group", "supergroup", "channel"]:
       return
    chat_id = message.chat.id
    kb = ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="Low")],
        [KeyboardButton(text="Middle")],
        [KeyboardButton(text="Advanced")],
    ], resize_keyboard=True, one_time_keyboard=True)

    flash_session[chat_id] = {"active": True, "waiting_level": True, "stage": "level"}
    await message.answer("Select card level: ", reply_markup=kb)

@dp.message(Command("streak"))
async def streak(message: Message):
    """
    Command: /streak
    Show the user's current streak if subscribed.
    """
    if message.chat.type in ["group", "supergroup", "channel"]:
       return
    chat_id = message.chat.id
    if chat_id not in db.get_subscribers():
            await message.answer("You are not subscribed yet. Use /subscribe")
            return
    streak_value = db.get_streak(chat_id)
    await message.answer(f"Your current streak: {streak_value}")

@dp.message(Command("synonyms"))
async def synonyms(message: Message):
    """
    Command: /synonyms <word>
    Fetch synonyms for a given word from backend API.
    """
    if message.chat.type in ["group", "supergroup", "channel"]:
       return
    parts = message.text.split(maxsplit=1)

    if len(parts) < 2:
        await message.answer("Write the word after the command (For example, /synonyms happy)")
        return

    word = parts[1].strip()
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{BACKEND_URL}/synonyms", json={"word": word}, timeout=30)
        if resp.status_code == 200:
            synonyms = resp.json().get("synonyms", [])
            if synonyms:
                await message.answer(f"Synonyms for '{word}': {', '.join(synonyms)}'")
            else:
                await message.answer(f"Synonyms for '{word}' not found")
        else:
            await message.answer("Error getting synonyms")

@dp.message()
async def handle_message(message: Message):
    """
    Handle any non-command message.


    - If user is subscribed, check if they answered daily word correctly.
    - If flashcard session is active, continue training flow.
    - If dialogue session is active, continue dialogue.
    - Otherwise, attempt translation using backend API.
    """
    user = message.from_user
    logger.info(f"Message from {user.first_name} {user.last_name}: {message.text})")
    chat_id = message.chat.id

    if message.from_user.is_bot:
        return

    await ensure_bot_username()
    bot_username = BOT_USERNAME

    text = message.text.strip().lower()
    if not text:
        return

    if message.chat.type in ["group", "supergroup", "channel"]:
       return

    if chat_id in flash_session:
        session = flash_session[chat_id]

        if session["stage"] == "level":
            session["level"] = text.lower()
            session["stage"] = "topic"
            await message.answer("Enter the topic of the cards (For example: Food, Travel, Work):")
            return

        if session["stage"] == "topic":
            session["topic"] = text.lower()
            async with httpx.AsyncClient() as client:
                resp = await client.post(f"{BACKEND_URL}/flashcards", json={"action": "start", "level": session["level"], "topic": session["topic"]}, timeout=30)
                data = resp.json()
                session["words"] = data.get("words", [])
                session["index"] = 0
                session["stage"] = "quiz"
                session["results"] = []
                await message.answer(f"Great! Let's start with {session['topic']}-themed flashcards.")
                if session["words"]:
                    await message.answer(f"Translate the word: {session['words'][0]}")
                else:
                    await message.answer("Unable to generate words. Try another topic.")
                    del flash_session[chat_id]
            return

        if session["stage"] == "quiz": 
            idx = session["index"]
            word = session["words"][idx]

            translations = await simple_translate(word)

            correct = text in translations or text == word.lower()
            session["results"].append(correct)

            if correct:
                await message.answer("Right!")
            else:
                await message.answer(f"Incorrect, correct answer: {word} ({', '.join(translations) or 'no translation'})")

            session["index"] += 1
            if session["index"] < len(session["words"]):
                await message.answer(f"Translate the word: {session['words'][session ['index']]}")
            else:
                async with httpx.AsyncClient() as client:
                    resp = await client.post(f"{BACKEND_URL}/flashcards", json={"action": "finish", "results": session["results"]}, timeout=30)
                feedback = resp.json().get("feedback", "")
                await message.answer(f"We're out of cards!\nResult: {feedback}")
                del flash_session[chat_id]
            return

    if chat_id in dialogue_session and dialogue_session[chat_id].get("active"):
        session = dialogue_session[chat_id]

        if session.get("waiting_level"):
            if text.lower() in ["low", "middle", "advanced"]:
                level = text.lower()
                async with httpx.AsyncClient() as client:
                    resp = await client.post(f"{BACKEND_URL}/dialogue", json={"action": "start", "level": level},
                                             timeout=30)
                    bot_line = resp.json().get("reply", "")

                dialogue_session[chat_id] = {
                    "active": True,
                    "waiting_level": False,
                    "level": level,
                    "steps": [f"Bot: {bot_line}"],
                    "index": 1
                }
                await message.answer(bot_line)
                return
            else:
                await message.answer("Select your dialogue level: Low | Middle | Advanced")
                return

        session = dialogue_session[chat_id]
        session["steps"].append(f"Student: {message.text}")
        idx = session["index"]
        level = session["level"]

        if idx < 4:
            async with httpx.AsyncClient() as client:
                resp = await client.post(f"{BACKEND_URL}/dialogue",
                                         json={"action": "next", "user_text": message.text, "step_index": idx,
                                               "level": level}, timeout=30)
                bot_line = resp.json().get("reply", "")
            session["steps"].append(f"Bot: {bot_line}:")
            session["index"] += 1
            await message.answer(bot_line)
            return
        else:
            async with httpx.AsyncClient() as client:
                resp = await client.post(f"{BACKEND_URL}/dialogue",
                                         json={"action": "finish", "dialogue": session["steps"], "level": level},
                                         timeout=30)
                feedback = resp.json().get("reply", "")
            await message.answer(f"Dialogue ended\n Rating and errors:\n{feedback}")
            print("The dialogue is over")
            del dialogue_session[chat_id]
            return

    reply, audio_bytes = await translate(text)
    await message.reply(reply)


    ogg_bytes = mp3_to_ogg_opus(audio_bytes)
    voice_file = BufferedInputFile(ogg_bytes, filename="tts.ogg")
    await bot.send_voice(
        chat_id = message.chat.id,
            voice=voice_file,
            caption="Voiceover"
        )


async def send_daily_word():
    """
    Background task that sends a daily word to all subscribers at 10:00 AM.


    - Picks a random word from backend API.
    - Saves it in the database for each subscriber.
    - Sends the word with a request to translate it.
    """
    while True:
        now = datetime.datetime.now()
        if now.hour == 10 and now.minute == 0:
            for chat_id in db.get_subscribers():
                async with httpx.AsyncClient() as client:
                    resp = await client.post(f"{BACKEND_URL}/flashcards", json={"action": "start", "level": "низкий", "topic": "random"}, timeout=30)
                    words = resp.json().get("words", [])
                    word = words[0] if words else "apple"
                    db.set_daily_word(chat_id, word)

                    await bot.send_message(chat_id, f"Word of the day: {word}\nTranslate it")
            await asyncio.sleep(60)
        await asyncio.sleep(30)


@dp.inline_query()
async def inline_translate(inline_query: InlineQuery):
    query_text = inline_query.query.strip()
    if not query_text or not WORD_PATTERN.match(query_text):
        await bot.answer_inline_query(
            inline_query.id,
            results=[],
            cache_time=0,
            is_personal=True,
            switch_pm_text="Enter a word to translate",
            switch_pm_parameter="need_word",
        )
        return

    word = query_text.split()[0]

    translation = "Translation error"
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{BACKEND_URL}/translate",
                json={"text": word},
                timeout=30)
            if resp.status_code == 200:
                translation = resp.json().get("reply", "") or translation
    except Exception:
        pass

    preview = translation.replace("\n", " ").strip()
    if len(preview) > 200:
        preview = preview[:100] + "..."

    result_id = hashlib.md5(word.encode()).hexdigest()
    result = InlineQueryResultArticle(
        id = result_id,
        title = f"Translation {word}",
        description = preview,
        input_message_content = InputTextMessageContent(
            message_text = translation
        )
    )

    await bot.answer_inline_query(
        inline_query.id,
        results=[result],
        cache_time=10,
        is_personal=True,
    )


if __name__ == "__main__":
    async def main():
        await dp.start_polling(bot)
    asyncio.run(main())
# Telegram Language Teacher Bot

---

## Features

- **Translation**: Translate words or phrases into Ukrainian with examples.
- **Synonyms**: Retrieve synonyms for a given word.
- **Flashcards**: Practice vocabulary using topic-based flashcards.
- **Dialogue Practice**: Simulate short dialogues in Ukrainian at different difficulty levels (Low, Middle, Advanced).
- **Daily Word**: Subscribers receive a daily word for practice.
- **Voice Feedback**: TTS audio of translations is available in OGG/Opus format.
- **Inline Queries**: Translate words directly in inline mode in Telegram.

---

## Tech Stack

- Python 3.10+
- [Aiogram](https://docs.aiogram.dev/) - Telegram Bot framework
- [FastAPI](https://fastapi.tiangolo.com/) - Backend API
- SQLite - Local database for storing subscribers and streaks
- [Vertex AI](https://cloud.google.com/vertex-ai) - Generative AI for translation and dialogue
- gTTS - Text-to-speech for voice feedback
- FFmpeg - Convert MP3 to OGG/Opus format

---

## Installation

1. Clone the repository:

        cd telegram-language-bot


2. Install dependencies:

        pip install -r requirements.txt

4. Create a .env file with the following variables:

         BOT_TOKEN=your_telegram_bot_token
         BACKEND_URL=http://localhost:8000
         GEMINI_MODEL=your_vertexai_model_name
         GOOGLE_CLOUD_PROJECT=your_project_id
         GOOGLE_CLOUD_LOCATION=your_project_location

    Make sure FFmpeg is installed and available in your PATH.

## Usage
Start the backend

    uvicorn backend:app --reload

Run the Telegram bot

    python bot.py

Commands

    /start - Welcome message and instructions

    /help - List available commands

    /subscribe - Subscribe to the daily word

    /unsubscribe - Unsubscribe from the daily word

    /streak - Check your current streak

    /flashcards - Start flashcard practice

    /dialogue - Start a short dialogue session

    /synonyms <word> - Get synonyms for a word

Architecture

    bot.py: Handles Telegram bot commands, sessions, and interactions. Connects to backend API for translations, dialogues, and flashcards.

    backend.py: FastAPI backend that uses Vertex AI to generate translations, synonyms, dialogues, and flashcards. Provides TTS audio encoded in Base64.

    Database: SQLite database bot.db stores subscribers, streaks, and daily words.

Notes

    Daily words are sent automatically at 10:00 AM to subscribed users.

    Inline queries allow quick translation without sending a command.

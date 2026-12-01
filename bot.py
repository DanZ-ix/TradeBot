"""Entry point for the Telegram trading quiz bot."""

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode

from tradebot.config import BOT_TOKEN, DB_PATH
from tradebot.database import Database
from tradebot.handlers import build_router


async def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "Не задан BOT_TOKEN. Укажи токен через переменную окружения BOT_TOKEN."
        )

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    db = Database(DB_PATH)
    await db.connect()

    session = AiohttpSession()
    session._connector_init["ssl"] = False
    bot = Bot(
        token=BOT_TOKEN,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(build_router(db))

    try:
        logging.info("Bot started. SQLite database: %s", DB_PATH)
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())

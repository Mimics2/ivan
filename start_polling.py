#!/usr/bin/env python3
"""
Альтернативный запуск в режиме polling
Используйте этот файл если не настраиваете вебхук
"""

import asyncio
import logging
from main import dp, bot, on_startup, on_shutdown, init_db
from config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def main_polling():
    """Запуск бота в режиме polling"""
    logger.info("🚀 Запуск бота в режиме polling...")
    
    # Инициализация БД
    init_db()
    
    # Запускаем действия при старте
    await on_startup()
    
    try:
        # Удаляем вебхук если был установлен
        await bot.delete_webhook(drop_pending_updates=True)
        
        # Запускаем polling
        logger.info("📡 Начинаю поллинг обновлений...")
        await dp.start_polling(bot)
        
    except Exception as e:
        logger.error(f"❌ Ошибка при поллинге: {e}")
    finally:
        await on_shutdown()

if __name__ == "__main__":
    asyncio.run(main_polling())

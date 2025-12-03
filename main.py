import os
import asyncio
import logging
import sqlite3
import re
import sys
from datetime import datetime
from pathlib import Path

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import Message, WebhookInfo
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError, PhoneNumberInvalidError

from config import settings

# Настройка логирования
logging.basicConfig(
    level=logging.INFO if not settings.DEBUG else logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Проверка обязательных переменных
if not settings.BOT_TOKEN:
    logger.error("❌ BOT_TOKEN не установлен")
    sys.exit(1)

# Создаем директорию для данных
Path(settings.DATA_DIR).mkdir(exist_ok=True)

# Инициализация бота
bot = Bot(
    token=settings.BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
dp = Dispatcher()

# Словарь для хранения активных клиентов Telethon
active_clients = {}

# Простой флуд-контроль
user_last_message = {}

# ... ВСЕ ФУНКЦИИ ИЗ ВАШЕГО КОДА ОСТАЮТСЯ БЕЗ ИЗМЕНЕНИЙ ...
# (init_db, get_db_connection, is_user_allowed, add_user_to_whitelist, 
#  remove_user_from_whitelist, get_allowed_users, get_user_sessions,
#  save_user_session, add_user_keywords, add_user_exceptions,
#  get_user_keywords, get_user_exceptions, delete_user_keyword,
#  delete_user_exception, clear_all_keywords, clear_all_exceptions,
#  save_user_message, check_keywords_for_user, test_session,
#  process_message_for_user, start_user_session, stop_user_session,
#  safe_send_message - все эти функции остаются БЕЗ ИЗМЕНЕНИЙ)

# Middleware для проверки доступа
@dp.message.middleware()
async def check_access_middleware(handler, event: Message, data):
    """Проверка доступа пользователя"""
    user_id = event.from_user.id
    
    # Автоматически добавляем пользователя
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
                      (user_id, event.from_user.username, event.from_user.first_name))
        conn.commit()
        conn.close()
    except Exception as e:
        logger.error(f"❌ Ошибка добавления пользователя: {e}")
    
    # Проверяем доступ для команд кроме start
    if event.text and not event.text.startswith('/start'):
        if not is_user_allowed(user_id):
            await safe_send_message(user_id, "❌ Доступ запрещен. Обратитесь к администратору.")
            return
    
    return await handler(event, data)

# ... ВСЕ КОМАНДЫ БОТА ОСТАЮТСЯ БЕЗ ИЗМЕНЕНИЙ ...
# (cmd_start, cmd_add_session, cmd_my_sessions, cmd_start_session,
#  cmd_stop_session, cmd_add_keyword, cmd_add_exception, cmd_keywords,
#  cmd_exceptions, cmd_del_keyword, cmd_del_exception, cmd_clear_keywords,
#  cmd_clear_exceptions, cmd_add_user, cmd_remove_user, cmd_users,
#  cmd_my_stats, cmd_my_alerts, cmd_status - все эти функции остаются)

async def start_all_sessions():
    """Запуск всех активных сессий при старте бота"""
    try:
        logger.info("🔄 Запуск всех сохраненных сессий...")
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT user_id FROM user_sessions WHERE is_active = 1")
        users = cursor.fetchall()
        
        total_sessions = 0
        successful_sessions = 0
        
        for (user_id,) in users:
            cursor.execute("SELECT id, session_name, session_string FROM user_sessions WHERE user_id = ? AND is_active = 1", (user_id,))
            sessions = cursor.fetchall()
            
            for session_id, session_name, session_string in sessions:
                total_sessions += 1
                # Проверяем сессию перед запуском
                is_valid, _ = await test_session(session_string)
                if is_valid:
                    success = await start_user_session(user_id, session_id, session_name, session_string)
                    if success:
                        successful_sessions += 1
                    await asyncio.sleep(2)  # Задержка между запусками сессий
                else:
                    logger.error(f"❌ Невалидная сессия {session_name} для {user_id}")
        
        conn.close()
        logger.info(f"✅ Запущено {successful_sessions}/{total_sessions} сессий")
        
    except Exception as e:
        logger.error(f"❌ Ошибка запуска сессий при старте: {e}")

async def stop_all_sessions():
    """Остановка всех активных сессий"""
    try:
        logger.info("🛑 Остановка всех сессий...")
        
        # Создаем копию ключей, чтобы избежать изменения во время итерации
        client_keys = list(active_clients.keys())
        
        for client_key in client_keys:
            try:
                client = active_clients[client_key]
                await client.disconnect()
                del active_clients[client_key]
                logger.debug(f"⏹️ Остановлена сессия: {client_key}")
            except Exception as e:
                logger.error(f"❌ Ошибка остановки сессии {client_key}: {e}")
        
        logger.info(f"✅ Все сессии остановлены")
        
    except Exception as e:
        logger.error(f"❌ Ошибка при остановке всех сессий: {e}")

async def on_startup():
    """Действия при запуске бота"""
    logger.info("🚀 Запуск системы мониторинга...")
    
    # Инициализация БД
    init_db()
    
    # Настройка вебхука для Timeweb
    if settings.TIME_WEBHOOK_URL:
        try:
            # Удаляем старый вебхук
            await bot.delete_webhook()
            
            # Устанавливаем новый вебхук
            await bot.set_webhook(
                url=settings.TIME_WEBHOOK_URL,
                drop_pending_updates=True
            )
            
            webhook_info = await bot.get_webhook_info()
            logger.info(f"🌐 Вебхук установлен: {webhook_info.url}")
            logger.info(f"📡 Ожидание обновлений...")
            
        except Exception as e:
            logger.error(f"❌ Ошибка настройки вебхука: {e}")
    
    # Запуск всех сессий пользователей с задержкой
    await asyncio.sleep(3)
    asyncio.create_task(start_all_sessions())
    
    logger.info("✅ Бот запущен и готов к работе!")

async def on_shutdown():
    """Действия при остановке бота"""
    logger.info("🛑 Остановка системы мониторинга...")
    
    # Останавливаем все сессии
    await stop_all_sessions()
    
    # Удаляем вебхук
    if settings.TIME_WEBHOOK_URL:
        try:
            await bot.delete_webhook()
            logger.info("🌐 Вебхук удален")
        except Exception as e:
            logger.error(f"❌ Ошибка удаления вебхука: {e}")
    
    # Закрываем сессию бота
    await bot.session.close()
    
    logger.info("👋 Бот остановлен")

async def health_check(request):
    """Проверка здоровья приложения"""
    return web.Response(
        text=f"✅ Monitoring Bot is running!\n"
             f"🤖 Active sessions: {len(active_clients)}\n"
             f"📊 Database: {os.path.exists(settings.DB_PATH)}",
        status=200
    )

async def main():
    """Основная функция запуска"""
    
    # Инициализируем aiohttp приложение
    app = web.Application()
    
    # Добавляем маршруты для проверки здоровья
    app.router.add_get('/', health_check)
    app.router.add_get('/health', health_check)
    
    # Создаем обработчик для вебхуков
    webhook_requests_handler = SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=settings.BOT_TOKEN[:10]
    )
    
    # Регистрируем вебхук
    if settings.TIME_WEBHOOK_URL:
        webhook_requests_handler.register(app, path=settings.TIME_WEBHOOK_PATH)
    
    # Настраиваем приложение
    setup_application(app, dp, bot=bot)
    
    # Запускаем приложение
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, settings.HOST, settings.PORT)
    
    logger.info(f"🌐 HTTP сервер запущен на {settings.HOST}:{settings.PORT}")
    
    if settings.TIME_WEBHOOK_URL:
        logger.info(f"🔗 Вебхук: {settings.TIME_WEBHOOK_URL}")
    else:
        logger.info("📡 Режим: Long Polling")
    
    try:
        await site.start()
        
        # Запускаем действия при старте
        await on_startup()
        
        # Бесконечно ждем, пока приложение не будет остановлено
        await asyncio.Event().wait()
        
    except KeyboardInterrupt:
        logger.info("👋 Получен сигнал остановки...")
    finally:
        await on_shutdown()
        await runner.cleanup()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("👋 Приложение остановлено пользователем")
    except Exception as e:
        logger.error(f"❌ Критическая ошибка: {e}")
        sys.exit(1)

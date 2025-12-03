import os
from typing import List
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

load_dotenv()

class Settings(BaseSettings):
    # Настройки бота
    BOT_TOKEN: str
    ADMIN_IDS: List[int] = []
    
    # Настройки Timeweb
    TIME_WEBHOOK_HOST: str = ""
    TIME_WEBHOOK_PATH: str = f"/webhook/{os.getenv('BOT_TOKEN', '')}"
    TIME_WEBHOOK_URL: str = ""
    
    # Настройки приложения
    PORT: int = 8080
    HOST: str = "0.0.0.0"
    DEBUG: bool = False
    
    # Настройки Telethon
    API_ID: int = 2040
    API_HASH: str = "b18441a1ff607e10a989891a5462e627"
    
    # Пути
    DATA_DIR: str = "data"
    DB_PATH: str = "data/monitoring.db"
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Преобразуем ADMIN_IDS из строки в список
        if isinstance(self.ADMIN_IDS, str):
            self.ADMIN_IDS = [int(x.strip()) for x in self.ADMIN_IDS.split(',') if x.strip()]
        
        # Формируем URL вебхука для Timeweb
        if self.TIME_WEBHOOK_HOST and not self.TIME_WEBHOOK_URL:
            self.TIME_WEBHOOK_URL = f"https://{self.TIME_WEBHOOK_HOST}{self.TIME_WEBHOOK_PATH}"

settings = Settings()

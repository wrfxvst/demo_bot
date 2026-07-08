import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    bot_token: str = os.getenv("BOT_TOKEN", "")
    db_path: str = os.getenv("DB_PATH", "./salon.db")
    admin_chat_id: int = int(os.getenv("ADMIN_CHAT_ID", "0"))
    salon_tz: str = os.getenv("SALON_TZ", "Europe/Moscow")
    demo_mode: bool = os.getenv("DEMO_MODE", "true").lower() == "true"
    admin_tg_id: int = int(os.getenv("ADMIN_TG_ID", "0"))


config = Config()

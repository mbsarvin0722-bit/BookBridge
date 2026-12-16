
import os
from dotenv import load_dotenv
from logger import logger

load_dotenv()

# تنظیمات ربات
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

# تنظیمات وب‌هوک
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").rstrip("/")
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH", "/telegram/webhook")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()

# تنظیمات سرور
PORT = int(os.getenv("PORT", "10000"))
LISTEN = os.getenv("LISTEN", "0.0.0.0")

# تنظیمات دیتابیس
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()


# بررسی تنظیمات ضروری
if not BOT_TOKEN:
    logger.critical("BOT_TOKEN تنظیم نشده است.")
    raise RuntimeError("BOT_TOKEN تنظیم نشده.")

if not WEBHOOK_URL:
    logger.critical("WEBHOOK_URL تنظیم نشده است.")
    raise RuntimeError("WEBHOOK_URL تنظیم نشده.")

if not DATABASE_URL:
    logger.critical("DATABASE_URL تنظیم نشده است.")
    raise RuntimeError("DATABASE_URL تنظیم نشده.")


# ثبت گزارش تنظیمات
logger.info("تنظیمات با موفقیت بارگذاری شد.")
logger.info(f"WEBHOOK_URL = {WEBHOOK_URL}{WEBHOOK_PATH}")
logger.info(f"LISTEN = {LISTEN}:{PORT}")

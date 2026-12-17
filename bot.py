from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
)

import handlers

from config import BOT_TOKEN

from database import (
    connect_database,
    close_database,
    init_database,
)

from logger import logger


# توابع اصلی هندلرها
start = handlers.start
on_message = handlers.on_message
on_media = handlers.on_media
on_error = handlers.on_error
admin_decision = handlers.admin_decision
on_callback = handlers.on_callback

# برای فعال‌شدن /cancel باید این تابع در handlers.py تعریف شده باشد.
cancel_command = getattr(handlers, "cancel_command", None)


async def post_init(application: Application) -> None:
    """اتصال به دیتابیس و آماده‌سازی جدول‌ها هنگام شروع ربات."""
    logger.info("در حال اتصال به دیتابیس...")

    pool = await connect_database()
    application.bot_data["db_pool"] = pool

    await init_database(pool)

    logger.info("اتصال دیتابیس برقرار شد و جدول‌ها آماده‌اند.")


async def post_shutdown(application: Application) -> None:
    """بستن اتصال دیتابیس هنگام خاموش‌شدن ربات."""
    pool = application.bot_data.get("db_pool")

    if pool is not None:
        await close_database(pool)
        application.bot_data.pop("db_pool", None)


def build_application() -> Application:
    """ساخت اپلیکیشن و ثبت تمام هندلرهای ربات."""
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN در تنظیمات تعریف نشده است.")

    logger.info("در حال ساخت اپلیکیشن ربات...")

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    # دستور شروع ربات
    application.add_handler(CommandHandler("start", start))

    # لغو عملیات جاری؛ نیازمند تعریف cancel_command در handlers.py
    if callable(cancel_command):
        application.add_handler(CommandHandler("cancel", cancel_command))
        logger.info("دستور /cancel ثبت شد.")
    else:
        logger.warning(
            "تابع cancel_command در handlers.py پیدا نشد؛ "
            "دستور /cancel تا زمان اضافه‌شدن آن فعال نیست."
        )

    # تصمیم مدیر برای تأیید یا رد آگهی
    application.add_handler(
        CallbackQueryHandler(
            admin_decision,
            pattern=r"^(approve|reject):\d+$",
        )
    )

    # دکمه‌های حذف آگهی و پاسخ پشتیبانی
    application.add_handler(
        CallbackQueryHandler(
            on_callback,
            pattern=r"^(delete|supportreply):\d+$",
        )
    )

    # دریافت عکس، ویدئو و ویدئومسیج
    application.add_handler(
        MessageHandler(
            filters.PHOTO | filters.VIDEO | filters.VIDEO_NOTE,
            on_media,
        )
    )

    # دریافت پیام‌های متنی معمولی
    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            on_message,
        )
    )

    # ثبت مدیریت خطا
    application.add_error_handler(on_error)

    logger.info("تمام هندلرهای اصلی ربات ثبت شدند.")
    return application
    

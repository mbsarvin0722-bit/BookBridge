
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ContextTypes
from logger import logger


MAIN_MENU = [
    [KeyboardButton("🎁 دیوار مهربانی | اهدای رایگان کتاب")],
    [KeyboardButton("🛍️ بازار کتاب | خرید و فروش")],
    [KeyboardButton("✨ ثبت کتاب برای اهدا یا فروش")],
    [KeyboardButton("📚 کتاب‌های من")],
    [KeyboardButton("👤 پروفایل من")],
    [KeyboardButton("💌 پشتیبانی")],
]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user

    logger.info(
        f"/start از کاربر {user.id} (@{user.username}) دریافت شد."
    )

    keyboard = ReplyKeyboardMarkup(
        MAIN_MENU,
        resize_keyboard=True
    )

    await update.message.reply_text(
        "🌸 به BookBridge خوش اومدی!\n\n"
        "اینجا می‌تونی کتاب‌هات رو رایگان اهدا کنی "
        "یا کتاب‌های موردنیازت رو بخری و بفروشی.\n\n"
        "از منوی زیر بخش موردنظرت رو انتخاب کن:",
        reply_markup=keyboard
    )


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    text = update.message.text.strip()

    logger.info(
        f"پیام از {update.effective_user.id}: {text!r}"
    )

    responses = {
        "🎁 دیوار مهربانی | اهدای رایگان کتاب":
            "🎁 به دیوار مهربانی خوش اومدی!\nاینجا فقط کتاب‌های رایگان برای اهدا نمایش داده می‌شن.",
        "🛍️ بازار کتاب | خرید و فروش":
            "🛍️ به بازار کتاب خوش اومدی!\nاینجا می‌تونی کتاب‌های قابل خرید و فروش رو ببینی.",
        "✨ ثبت کتاب برای اهدا یا فروش":
            "✨ از این بخش می‌تونی کتابت رو برای اهدای رایگان یا فروش ثبت کنی.",
        "📚 کتاب‌های من":
            "📚 اینجا فهرست کتاب‌هایی که ثبت کردی نمایش داده می‌شه.",
        "👤 پروفایل من":
            "👤 بخش پروفایل به‌زودی تکمیل می‌شه.",
        "💌 پشتیبانی":
            "💌 بخش پشتیبانی به‌زودی فعال می‌شه.",
    }

    reply = responses.get(
        text,
        "لطفاً یکی از گزینه‌های منوی اصلی رو انتخاب کن. 🌷"
    )

    await update.message.reply_text(reply)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error(
        f"خطا در پردازش آپدیت: {context.error}",
        exc_info=context.error
    )
    

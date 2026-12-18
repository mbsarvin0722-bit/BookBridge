from __future__ import annotations

from typing import Any, Optional

from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    InputMediaPhoto,
)
from telegram.ext import ContextTypes
from telegram.error import TelegramError

from logger import logger


CHANNEL_ID = "@bookloop_k"
ADMIN_ID = 8509009997

PROFILE_FIELDS = [
    ("phone", "شماره تلفن"),
    ("province", "استان"),
    ("county", "شهرستان"),
    ("city", "شهر یا روستا"),
    ("address", "نشانی کامل"),
    ("postal_code", "کد پستی"),
]

STEP_PROMPTS = {
    "title": "📚 نام کتاب رو وارد کن:",
    "subject": "📖 موضوع کتاب رو وارد کن:",
    "publisher": "🏢 نام ناشر رو وارد کن:",
    "publication_year": "📅 سال چاپ کتاب رو وارد کن:",
    "book_condition": "✨ وضعیت کتاب رو بنویس:",
    "price": "💰 قیمت فروش کتاب رو به تومان وارد کن:",
    "description": "📝 توضیحات تکمیلی رو بنویس. اگر توضیحی نداری، علامت - رو بفرست:",
}

MAIN_MENU = [
    ["🎁 دیوار مهربانی | اهدای رایگان کتاب"],
    ["🛍️ بازار کتاب | خرید و فروش"],
    ["✨ ثبت کتاب برای اهدا یا فروش"],
    ["📚 کتاب‌های من"],
    ["👤 پروفایل من"],
    ["💌 پشتیبانی"],
]
MAIN_KEYBOARD = ReplyKeyboardMarkup(MAIN_MENU, resize_keyboard=True)
CANCEL_KEYBOARD = ReplyKeyboardMarkup([["❌ لغو"]], resize_keyboard=True)
TYPE_KEYBOARD = ReplyKeyboardMarkup(
    [["🎁 اهدای رایگان"], ["🛍️ فروش کتاب"], ["❌ لغو"]],
    resize_keyboard=True,
)
METHOD_KEYBOARD = ReplyKeyboardMarkup(
    [["📝 ثبت یک‌جای اطلاعات"], ["✍️ ثبت مرحله‌به‌مرحله"], ["❌ لغو"]],
    resize_keyboard=True,
)
FINISH_KEYBOARD = ReplyKeyboardMarkup(
    [["✅ پایان و ثبت کتاب"], ["❌ لغو"]],
    resize_keyboard=True,
)
PROFILE_KEYBOARD = ReplyKeyboardMarkup(
    [["✏️ ویرایش پروفایل"], ["🔙 بازگشت به منوی اصلی"]],
    resize_keyboard=True,
)
CHAT_KEYBOARD = ReplyKeyboardMarkup(
    [["⛔ پایان گفت‌وگوی ناشناس"], ["🔙 منوی اصلی"]],
    resize_keyboard=True,
)


# ---------------------------------------------------------------------------
# ابزارهای عمومی
# ---------------------------------------------------------------------------

def convert_digits(value: Any) -> str:
    value = str(value)
    for i, char in enumerate("۰۱۲۳۴۵۶۷۸۹"):
        value = value.replace(char, str(i))
    for i, char in enumerate("٠١٢٣٤٥٦٧٨٩"):
        value = value.replace(char, str(i))
    return value


def parse_number(value: Any) -> Optional[int]:
    value = convert_digits(value)
    for token in (",", "٬", " ", "تومان", "تومن"):
        value = value.replace(token, "")
    return int(value) if value.isdigit() else None


def normalize_year(value: Any) -> Optional[int]:
    year = parse_number(value)
    if year is None:
        return None
    if 0 <= year <= 99:
        year += 1400 if year <= 30 else 1300
    return year if 1000 <= year <= 2100 else None


def clear_user_states(context: ContextTypes.DEFAULT_TYPE) -> None:
    for key in (
        "book_draft",
        "profile_state",
        "support_wait",
        "support_reply_user",
        "support_reply_id",
        "rejecting_book_id",
    ):
        context.user_data.pop(key, None)


def get_pool(context: ContextTypes.DEFAULT_TYPE):
    return context.application.bot_data.get("db_pool")


async def ensure_extra_tables(pool) -> None:
    """جداول تکمیلی ارتباط ناشناس؛ بدون نیاز به تغییر دستی database.py."""
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS anonymous_chats (
                chat_id BIGSERIAL PRIMARY KEY,
                book_id BIGINT REFERENCES books(book_id) ON DELETE SET NULL,
                buyer_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                seller_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'closed')),
                photo_count INTEGER NOT NULL DEFAULT 0,
                video_note_count INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                closed_at TIMESTAMPTZ
            );
        """)
        await conn.execute("""
            ALTER TABLE anonymous_chats
            ADD COLUMN IF NOT EXISTS photo_count INTEGER NOT NULL DEFAULT 0;
        """)
        await conn.execute("""
            ALTER TABLE anonymous_chats
            ADD COLUMN IF NOT EXISTS video_note_count INTEGER NOT NULL DEFAULT 0;
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_anonymous_chats_buyer_status
            ON anonymous_chats(buyer_id, status);
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_anonymous_chats_seller_status
            ON anonymous_chats(seller_id, status);
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS book_channel_posts (
                book_id BIGINT PRIMARY KEY REFERENCES books(book_id) ON DELETE CASCADE,
                chat_id TEXT NOT NULL,
                message_ids BIGINT[] NOT NULL DEFAULT '{}',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """)


async def is_admin(user_id: int, pool) -> bool:
    if user_id == ADMIN_ID:
        return True
    if not pool:
        return False
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM admins WHERE telegram_id=$1)",
            user_id,
        ))


async def ensure_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    pool = get_pool(context)
    if not user or not pool:
        return
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO users (telegram_id, first_name, last_name)
            VALUES ($1, $2, $3)
            ON CONFLICT (telegram_id) DO UPDATE SET
                first_name=EXCLUDED.first_name,
                last_name=EXCLUDED.last_name
            """,
            user.id,
            user.first_name or "",
            user.last_name or "",
        )


async def get_active_chat(pool, user_id: int):
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            """
            SELECT * FROM anonymous_chats
            WHERE status='active' AND (buyer_id=$1 OR seller_id=$1)
            ORDER BY created_at DESC LIMIT 1
            """,
            user_id,
        )


async def get_chat_partner(chat, user_id: int) -> Optional[int]:
    if not chat:
        return None
    if chat["buyer_id"] == user_id:
        return chat["seller_id"]
    if chat["seller_id"] == user_id:
        return chat["buyer_id"]
    return None


async def get_bot_username(context: ContextTypes.DEFAULT_TYPE) -> str:
    cached = context.application.bot_data.get("bot_username")
    if cached:
        return cached
    me = await context.bot.get_me()
    username = me.username or ""
    context.application.bot_data["bot_username"] = username
    return username


def contact_keyboard(book_id: int, bot_username: str) -> InlineKeyboardMarkup:
    # ارتباط از طریق deep-link ربات است؛ آیدی یا نام کاربری فروشنده افشا نمی‌شود.
    url = f"https://t.me/{bot_username}?start=contact_{book_id}"
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("💌 گفت‌وگوی ناشناس با صاحب کتاب", url=url)
    ]])


def get_steps(listing_type: str) -> list[str]:
    steps = ["title", "subject", "publisher", "publication_year", "book_condition"]
    if listing_type == "sale":
        steps.append("price")
    steps.append("description")
    return steps


def parse_all_details(message: str, listing_type: str):
    aliases = {
        "نام کتاب": "title", "نام": "title", "عنوان": "title",
        "موضوع": "subject", "ناشر": "publisher",
        "سال چاپ": "publication_year", "وضعیت کتاب": "book_condition",
        "وضعیت": "book_condition", "قیمت": "price",
        "قیمت فروش": "price", "توضیحات": "description",
    }
    details = {}
    for line in message.replace("：", ":").splitlines():
        if ":" not in line:
            continue
        label, value = line.split(":", 1)
        key = aliases.get(label.strip())
        if key:
            details[key] = value.strip()

    required = ["title", "subject", "publisher", "publication_year", "book_condition"]
    if listing_type == "sale":
        required.append("price")
    missing = [key for key in required if not details.get(key)]
    if missing:
        return None, missing, "missing"

    year = normalize_year(details["publication_year"])
    if year is None:
        return None, [], "year"

    price = 0
    if listing_type == "sale":
        price = parse_number(details["price"])
        if price is None or price <= 0:
            return None, [], "price"

    description = details.get("description", "").strip()
    if description in ("-", "ـ"):
        description = ""
    details.update(
        publication_year=year,
        price=price,
        description=description,
    )
    return details, [], None


# ---------------------------------------------------------------------------
# شروع و ثبت کتاب
# ---------------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    clear_user_states(context)
    await ensure_user(update, context)

    # لینک ناشناس روی کارت هر کتاب به این مسیر می‌رسد.
    if context.args and context.args[0].startswith("contact_"):
        raw_id = context.args[0].replace("contact_", "", 1)
        if raw_id.isdigit():
            await begin_anonymous_chat(update, context, int(raw_id))
            return

    await update.message.reply_text(
        "🌼 به ربات BookLoop خوش اومدی!\n\n"
        "اینجا می‌تونی کتاب‌هات رو رایگان اهدا کنی "
        "یا کتاب‌های موردنیازت رو بخری و بفروشی.\n\n"
        "از منوی زیر بخش موردنظرت رو انتخاب کن:",
        reply_markup=MAIN_KEYBOARD,
    )


async def begin_registration(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    clear_user_states(context)
    context.user_data["book_draft"] = {
        "state": "await_type",
        "details": {},
        "media": [],
    }
    await update.message.reply_text(
        "✨ می‌خوای کتابت رو چطور ثبت کنی؟",
        reply_markup=TYPE_KEYBOARD,
    )


async def begin_method(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    draft = context.user_data.get("book_draft")
    if not draft or not draft.get("listing_type"):
        await update.message.reply_text("اول نوع ثبت کتاب رو انتخاب کن.")
        return
    draft["state"] = "await_method"
    await update.message.reply_text(
        "روش ثبت اطلاعات رو انتخاب کن:\n\n"
        "📝 ثبت یک‌جا: مشخصات رو با قالبی که می‌فرستم در یک پیام بفرست.\n"
        "✍️ مرحله‌به‌مرحله: هر مشخصات رو جدا وارد می‌کنی.",
        reply_markup=METHOD_KEYBOARD,
    )


async def begin_step_registration(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    draft = context.user_data["book_draft"]
    draft["state"] = "await_step"
    draft["steps"] = get_steps(draft["listing_type"])
    draft["step_index"] = 0
    await update.message.reply_text(
        "✍️ ثبت مرحله‌به‌مرحله شروع شد.\n\n"
        + STEP_PROMPTS[draft["steps"][0]],
        reply_markup=CANCEL_KEYBOARD,
    )


async def begin_media_step(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    draft = context.user_data["book_draft"]
    draft["state"] = "await_media"
    await update.message.reply_text(
        "📸 حالا عکس و ویدئوهای کتاب رو بفرست.\n\n"
        "شرایط ثبت:\n"
        "• حداقل ۲ عکس از کتاب\n"
        "• حداقل ۱ ویدئومسیج گرد تلگرام\n"
        "• ویدئوی کوتاه معمولی اختیاریه\n\n"
        "بعد از ارسال موارد ضروری، روی پایان و ثبت کتاب بزن.",
        reply_markup=FINISH_KEYBOARD,
    )


async def next_step(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    draft = context.user_data["book_draft"]
    draft["step_index"] += 1
    if draft["step_index"] >= len(draft["steps"]):
        await begin_media_step(update, context)
        return
    key = draft["steps"][draft["step_index"]]
    await update.message.reply_text(
        STEP_PROMPTS[key],
        reply_markup=CANCEL_KEYBOARD,
    )


async def on_media(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    message = update.message
    draft = context.user_data.get("book_draft")

    if draft and draft.get("state") == "await_media":
        if message.photo:
            item = {"type": "photo", "file_id": message.photo[-1].file_id}
        elif message.video_note:
            item = {"type": "video_note", "file_id": message.video_note.file_id}
        elif message.video:
            item = {"type": "video", "file_id": message.video.file_id}
        else:
            return

        draft["media"].append(item)
        photos = sum(x["type"] == "photo" for x in draft["media"])
        notes = sum(x["type"] == "video_note" for x in draft["media"])
        await message.reply_text(
            f"✅ فایل دریافت شد.\n\n📸 تعداد عکس‌ها: {photos}\n"
            f"🎥 تعداد ویدئومسیج‌ها: {notes}\n\n"
            "بعد از تکمیل موارد ضروری، پایان و ثبت کتاب رو بزن.",
            reply_markup=FINISH_KEYBOARD,
        )
        return

    # رسانه در گفت‌وگوی ناشناس
    pool = get_pool(context)
    user = update.effective_user
    if not pool or not user:
        return
    chat = await get_active_chat(pool, user.id)
    if not chat:
        return
    partner_id = await get_chat_partner(chat, user.id)
    if not partner_id:
        return

    try:
        if message.photo:
            async with pool.acquire() as conn:
                allowed = await conn.fetchval(
                    """
                    UPDATE anonymous_chats
                    SET photo_count=photo_count+1
                    WHERE chat_id=$1 AND status='active' AND photo_count < 2
                    RETURNING photo_count
                    """,
                    chat["chat_id"],
                )
            if not allowed:
                await message.reply_text(
                    "⛔ در هر گفت‌وگوی ناشناس حداکثر ۲ عکس قابل ارسال است.",
                    reply_markup=CHAT_KEYBOARD,
                )
                return
            await context.bot.send_photo(
                partner_id,
                photo=message.photo[-1].file_id,
                caption="📷 عکس دریافتی از گفت‌وگوی ناشناس",
            )
        elif message.video_note:
            async with pool.acquire() as conn:
                allowed = await conn.fetchval(
                    """
                    UPDATE anonymous_chats
                    SET video_note_count=video_note_count+1
                    WHERE chat_id=$1 AND status='active' AND video_note_count < 1
                    RETURNING video_note_count
                    """,
                    chat["chat_id"],
                )
            if not allowed:
                await message.reply_text(
                    "⛔ در هر گفت‌وگوی ناشناس فقط ۱ ویدئومسیج قابل ارسال است.",
                    reply_markup=CHAT_KEYBOARD,
                )
                return
            await context.bot.send_video_note(
                partner_id,
                video_note=message.video_note.file_id,
            )
        elif message.video:
            await message.reply_text(
                "برای حفظ قالب گفت‌وگو، فقط عکس و ویدئومسیج گرد قابل ارسال است.",
                reply_markup=CHAT_KEYBOARD,
            )
            return
        else:
            return
        await message.reply_text("✅ رسانه به‌صورت ناشناس ارسال شد.", reply_markup=CHAT_KEYBOARD)
    except TelegramError:
        logger.exception("ارسال رسانه در گفت‌وگوی ناشناس ناموفق بود.")
        await message.reply_text("❌ ارسال رسانه انجام نشد. ممکنه طرف مقابل ربات رو مسدود کرده باشه.")


async def save_book(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    draft = context.user_data.get("book_draft")
    if not draft:
        await update.message.reply_text(
            "ثبت کتاب فعالی وجود نداره.",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    media = draft.get("media", [])
    photos = sum(x["type"] == "photo" for x in media)
    notes = sum(x["type"] == "video_note" for x in media)
    if photos < 2 or notes < 1:
        await update.message.reply_text(
            f"⚠️ شرایط ثبت کامل نشده.\n📸 عکس‌ها: {photos} از ۲\n"
            f"🎥 ویدئومسیج‌ها: {notes} از ۱",
            reply_markup=FINISH_KEYBOARD,
        )
        return

    user = update.effective_user
    pool = get_pool(context)
    if not pool or not user:
        await update.message.reply_text("❌ ارتباط با دیتابیس برقرار نیست.")
        return

    details = draft["details"]
    if not details.get("title"):
        await update.message.reply_text("اطلاعات کتاب کامل نیست؛ ثبت رو از ابتدا انجام بده.")
        return

    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO users (telegram_id, first_name, last_name)
                    VALUES ($1,$2,$3)
                    ON CONFLICT (telegram_id) DO NOTHING
                    """,
                    user.id,
                    user.first_name or "",
                    user.last_name or "",
                )
                book_id = await conn.fetchval(
                    """
                    INSERT INTO books (
                        user_id, listing_type, title, subject, publisher,
                        publication_year, book_condition, price, description, status
                    )
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,'pending')
                    RETURNING book_id
                    """,
                    user.id,
                    draft["listing_type"],
                    details["title"],
                    details.get("subject", ""),
                    details.get("publisher", ""),
                    details.get("publication_year"),
                    details.get("book_condition", ""),
                    details.get("price", 0),
                    details.get("description", ""),
                )
                for item in media:
                    await conn.execute(
                        """
                        INSERT INTO book_media (book_id, file_id, media_type)
                        VALUES ($1,$2,$3)
                        """,
                        book_id,
                        item["file_id"],
                        item["type"],
                    )
                    if item["type"] == "photo":
                        await conn.execute(
                            "INSERT INTO book_photos (book_id, file_id) VALUES ($1,$2)",
                            book_id,
                            item["file_id"],
                        )

        context.user_data.pop("book_draft", None)
        await update.message.reply_text(
            f"🎉 کتابت با موفقیت ثبت شد!\n\n🔖 کد ثبت: {book_id}\n"
            "⏳ وضعیت: در انتظار تأیید مدیر\n\n"
            "بعد از بررسی مدیر، نتیجه برات ارسال می‌شه.",
            reply_markup=MAIN_KEYBOARD,
        )
        logger.info("کتاب %s توسط کاربر %s ثبت شد.", book_id, user.id)
        await notify_admins(context, book_id)
    except Exception:
        logger.exception("خطا هنگام ذخیره کتاب")
        await update.message.reply_text(
            "❌ ذخیره کتاب با مشکل مواجه شد. لطفاً دوباره تلاش کن."
        )


# ---------------------------------------------------------------------------
# آگهی مدیر و انتشار کانال
# ---------------------------------------------------------------------------


async def load_book(pool, book_id: int):
    async with pool.acquire() as conn:
        book = await conn.fetchrow(
            """
            SELECT
                b.*,
                u.first_name AS owner_first,
                u.last_name AS owner_last
            FROM books AS b
            LEFT JOIN users AS u
                ON u.telegram_id = b.user_id
            WHERE b.book_id = $1
            """,
            book_id,
        )

        if not book:
            return None

        return book
        

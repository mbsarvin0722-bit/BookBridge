
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from telegram.ext import ContextTypes
from logger import logger


# ==================================================
# صفحه اصلی و صفحه‌کلیدها
# ==================================================

MAIN_MENU = [
    [KeyboardButton("🎁 دیوار مهربانی | اهدای رایگان کتاب")],
    [KeyboardButton("🛍️ بازار کتاب | خرید و فروش")],
    [KeyboardButton("✨ ثبت کتاب برای اهدا یا فروش")],
    [KeyboardButton("📚 کتاب‌های من")],
    [KeyboardButton("👤 پروفایل من")],
    [KeyboardButton("💌 پشتیبانی")],
]

FINISH_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("✅ پایان و ثبت کتاب")],
        [KeyboardButton("❌ لغو ثبت")],
    ],
    resize_keyboard=True,
)

METHOD_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("📝 ثبت یک‌جای اطلاعات")],
        [KeyboardButton("✍️ ثبت مرحله‌به‌مرحله")],
        [KeyboardButton("❌ لغو ثبت")],
    ],
    resize_keyboard=True,
)

TYPE_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("🎁 اهدای رایگان")],
        [KeyboardButton("🛍️ فروش کتاب")],
        [KeyboardButton("❌ لغو ثبت")],
    ],
    resize_keyboard=True,
)

REJECTION_KEYBOARD = ReplyKeyboardMarkup(
    [[KeyboardButton("❌ لغو دریافت دلیل")]],
    resize_keyboard=True,
)

FIELD_LABELS = {
    "title": "نام کتاب",
    "subject": "موضوع",
    "publisher": "ناشر",
    "publication_year": "سال چاپ",
    "book_condition": "وضعیت کتاب",
    "price": "قیمت",
    "description": "توضیحات",
}


# ==================================================
# ابزارهای عمومی
# ==================================================

def convert_digits(value: str) -> str:
    persian = "۰۱۲۳۴۵۶۷۸۹"
    arabic = "٠١٢٣٤٥٦٧٨٩"

    for index in range(10):
        value = value.replace(persian[index], str(index))
        value = value.replace(arabic[index], str(index))

    return value


def parse_number(value: str):
    value = convert_digits(value)
    value = value.replace(",", "").replace("٬", "").replace(" ", "")
    value = value.replace("تومان", "").replace("تومن", "")

    if not value.isdigit():
        return None

    return int(value)


def normalize_year(value: str):
    year = parse_number(value)

    if year is None:
        return None

    if 0 <= year <= 99:
        year += 1400 if year <= 30 else 1300

    if year < 1000 or year > 2100:
        return None

    return year


def get_steps(listing_type: str):
    steps = [
        "title",
        "subject",
        "publisher",
        "publication_year",
        "book_condition",
    ]

    if listing_type == "sale":
        steps.append("price")

    steps.append("description")
    return steps


def step_prompt(field: str) -> str:
    prompts = {
        "title": "📚 نام کتاب رو وارد کن:",
        "subject": "📖 موضوع کتاب رو وارد کن:",
        "publisher": "🏢 نام ناشر رو وارد کن:",
        "publication_year": "📅 سال چاپ کتاب رو وارد کن:",
        "book_condition": (
            "✨ وضعیت کتاب رو بنویس؛ "
            "مثلاً نو، تمیز یا دارای خط‌خوردگی:"
        ),
        "price": "💰 قیمت فروش کتاب رو به تومان وارد کن:",
        "description": (
            "📝 توضیحات تکمیلی کتاب رو بنویس.\n"
            "اگر توضیحی نداری، فقط علامت - رو بفرست:"
        ),
    }

    return prompts[field]


def parse_all_details(message: str, listing_type: str):
    aliases = {
        "نام کتاب": "title",
        "نام": "title",
        "موضوع": "subject",
        "ناشر": "publisher",
        "سال چاپ": "publication_year",
        "وضعیت کتاب": "book_condition",
        "وضعیت": "book_condition",
        "قیمت": "price",
        "قیمت فروش": "price",
        "توضیحات": "description",
    }

    details = {}

    for line in message.replace("：", ":").splitlines():
        if ":" not in line:
            continue

        label, value = line.split(":", 1)
        key = aliases.get(label.strip())

        if key:
            details[key] = value.strip()

    required = [
        "title",
        "subject",
        "publisher",
        "publication_year",
        "book_condition",
    ]

    if listing_type == "sale":
        required.append("price")

    missing = [
        FIELD_LABELS[field]
        for field in required
        if not details.get(field)
    ]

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

    details["publication_year"] = year
    details["price"] = price
    details["description"] = description

    return details, [], None


async def is_admin(user_id: int, pool) -> bool:
    if not pool:
        return False

    async with pool.acquire() as conn:
        result = await conn.fetchval(
            """
            SELECT EXISTS (
                SELECT 1
                FROM admins
                WHERE telegram_id = $1
            )
            """,
            user_id,
        )

    return bool(result)


# ==================================================
# اطلاع‌رسانی کتاب جدید به مدیران
# ==================================================

async def notify_admins(context, book_id: int):
    pool = context.application.bot_data.get("db_pool")

    if not pool:
        logger.error("دیتابیس برای اطلاع‌رسانی به مدیران در دسترس نیست.")
        return

    try:
        async with pool.acquire() as conn:
            book = await conn.fetchrow(
                """
                SELECT b.*, u.first_name, u.last_name
                FROM books b
                LEFT JOIN users u
                    ON u.telegram_id = b.user_id
                WHERE b.book_id = $1
                """,
                book_id,
            )

            if not book:
                logger.error(f"کتاب شماره {book_id} پیدا نشد.")
                return

            media = await conn.fetch(
                """
                SELECT file_id, media_type
                FROM book_media
                WHERE book_id = $1
                ORDER BY media_id
                """,
                book_id,
            )

            admins = await conn.fetch(
                "SELECT telegram_id FROM admins"
            )

        listing_type = (
            "🎁 اهدای رایگان"
            if book["listing_type"] == "donation"
            else "🛍️ فروش"
        )

        price_text = (
            "رایگان"
            if book["listing_type"] == "donation"
            else f'{book["price"]:,} تومان'
        )

        owner = (
            f'{book["first_name"] or ""} '
            f'{book["last_name"] or ""}'
        ).strip() or "نامشخص"

        message_text = (
            "📚 کتاب جدید برای بررسی مدیر\n\n"
            f'🔖 کد کتاب: {book["book_id"]}\n'
            f'👤 ثبت‌کننده: {owner}\n'
            f'🆔 شناسه کاربر: {book["user_id"]}\n\n'
            f'📖 نام کتاب: {book["title"]}\n'
            f'📚 موضوع: {book["subject"] or "ثبت نشده"}\n'
            f'🏢 ناشر: {book["publisher"] or "ثبت نشده"}\n'
            f'📅 سال چاپ: {book["publication_year"] or "ثبت نشده"}\n'
            f'✨ وضعیت کتاب: {book["book_condition"] or "ثبت نشده"}\n'
            f"📌 نوع ثبت: {listing_type}\n"
            f"💰 قیمت: {price_text}\n"
            f'📝 توضیحات: {book["description"] or "بدون توضیحات"}\n\n'
            "⏳ وضعیت: در انتظار بررسی"
        )

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "✅ تأیید کتاب",
                    callback_data=f"approve:{book_id}",
                ),
                InlineKeyboardButton(
                    "❌ رد کتاب",
                    callback_data=f"reject:{book_id}",
                ),
            ]
        ])

        for admin in admins:
            admin_id = admin["telegram_id"]

            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=message_text,
                    reply_markup=keyboard,
                )

                for item in media:
                    try:
                        if item["media_type"] == "photo":
                            await context.bot.send_photo(
                                chat_id=admin_id,
                                photo=item["file_id"],
                            )

                        elif item["media_type"] == "video":
                            await context.bot.send_video(
                                chat_id=admin_id,
                                video=item["file_id"],
                            )

                        elif item["media_type"] == "video_note":
                            await context.bot.send_video_note(
                                chat_id=admin_id,
                                video_note=item["file_id"],
                            )

                    except Exception:
                        logger.exception(
                            f"خطا در ارسال رسانه کتاب {book_id} "
                            f"به مدیر {admin_id}"
                        )

            except Exception:
                logger.exception(
                    f"ارسال کتاب {book_id} به مدیر {admin_id} ناموفق بود."
                )

    except Exception:
        logger.exception("خطا در فرایند اطلاع‌رسانی به مدیران.")


# ==================================================
# شروع ربات
# ==================================================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    user = update.effective_user

    context.user_data.pop("book_draft", None)

    logger.info(
        f"/start از کاربر {user.id} (@{user.username}) دریافت شد."
    )

    await update.message.reply_text(
        "🌸 به BookBridge خوش اومدی!\n\n"
        "اینجا می‌تونی کتاب‌هات رو رایگان اهدا کنی "
        "یا کتاب‌های موردنیازت رو بخری و بفروشی.\n\n"
        "از منوی زیر بخش موردنظرت رو انتخاب کن:",
        reply_markup=ReplyKeyboardMarkup(
            MAIN_MENU,
            resize_keyboard=True,
        ),
    )


# ==================================================
# شروع ثبت کتاب
# ==================================================

async def begin_registration(update, context):
    context.user_data["book_draft"] = {
        "state": "await_type",
        "media": [],
        "details": {},
    }

    await update.message.reply_text(
        "✨ می‌خوای کتابت رو چطور ثبت کنی؟\n\n"
        "🎁 برای اهدای رایگان\n"
        "🛍️ برای فروش",
        reply_markup=TYPE_KEYBOARD,
    )


async def ask_for_method(update, context):
    draft = context.user_data["book_draft"]
    draft["state"] = "await_method"

    await update.message.reply_text(
        "📝 روش ثبت اطلاعات کتاب رو انتخاب کن:\n\n"
        "ثبت یک‌جا: همه اطلاعات رو در یک پیام می‌فرستی.\n"
        "ثبت مرحله‌به‌مرحله: هر اطلاعات رو جداگانه وارد می‌کنی.",
        reply_markup=METHOD_KEYBOARD,
    )


async def begin_step_registration(update, context):
    draft = context.user_data["book_draft"]
    draft["state"] = "await_step"
    draft["steps"] = get_steps(draft["listing_type"])
    draft["step_index"] = 0

    await update.message.reply_text(
        "✍️ ثبت مرحله‌به‌مرحله شروع شد.\n\n"
        + step_prompt(draft["steps"][0]),
        reply_markup=ReplyKeyboardMarkup(
            [[KeyboardButton("❌ لغو ثبت")]],
            resize_keyboard=True,
        ),
    )


async def move_to_next_step(update, context):
    draft = context.user_data["book_draft"]
    draft["step_index"] += 1

    if draft["step_index"] >= len(draft["steps"]):
        await begin_media_step(update, context)
        return

    field = draft["steps"][draft["step_index"]]
    await update.message.reply_text(step_prompt(field))


async def begin_media_step(update, context):
    draft = context.user_data["book_draft"]
    draft["state"] = "await_media"

    await update.message.reply_text(
        "📸 حالا نوبت عکس و ویدئوئه!\n\n"
        "لطفاً حداقل دو عکس از کتاب ارسال کن "
        "و حتماً یک ویدئومسیج (ویدئوی گرد تلگرام) هم بفرست.\n\n"
        "🎥 ارسال ویدئوی کوتاه معمولی اختیاریه.\n\n"
        "وقتی حداقل دو عکس و یک ویدئومسیج فرستادی، "
        "روی «پایان و ثبت کتاب» بزن.",
        reply_markup=FINISH_KEYBOARD,
    )


# ==================================================
# ذخیره کتاب در دیتابیس
# ==================================================

async def save_book(update, context):
    draft = context.user_data.get("book_draft")

    if not draft:
        await update.message.reply_text("ثبت کتاب فعالی وجود نداره.")
        return

    media = draft["media"]

    photo_count = sum(
        1 for item in media if item["type"] == "photo"
    )

    note_count = sum(
        1 for item in media if item["type"] == "video_note"
    )

    if photo_count < 2 or note_count < 1:
        await update.message.reply_text(
            "⚠️ برای ثبت کتاب حداقل دو عکس و یک ویدئومسیج لازمه.\n"
            f"📸 تعداد عکس‌ها: {photo_count}\n"
            f"🎥 تعداد ویدئومسیج‌ها: {note_count}",
            reply_markup=FINISH_KEYBOARD,
        )
        return

    user = update.effective_user
    details = draft["details"]
    pool = context.application.bot_data.get("db_pool")

    if not pool:
        await update.message.reply_text(
            "❌ ارتباط با پایگاه داده برقرار نیست. "
            "لطفاً بعداً تلاش کن."
        )
        return

    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO users (
                        telegram_id,
                        first_name,
                        last_name
                    )
                    VALUES ($1, $2, $3)
                    ON CONFLICT (telegram_id) DO NOTHING
                    """,
                    user.id,
                    user.first_name or "",
                    user.last_name or "",
                )

                book_id = await conn.fetchval(
                    """
                    INSERT INTO books (
                        user_id,
                        listing_type,
                        title,
                        subject,
                        publisher,
                        publication_year,
                        book_condition,
                        price,
                        description,
                        status
                    )
                    VALUES (
                        $1, $2, $3, $4, $5,
                        $6, $7, $8, $9, 'pending'
                    )
                    RETURNING book_id
                    """,
                    user.id,
                    draft["listing_type"],
                    details["title"],
                    details["subject"],
                    details["publisher"],
                    details["publication_year"],
                    details["book_condition"],
                    details["price"],
                    details.get("description", ""),
                )

                for item in media:
                    await conn.execute(
                        """
                        INSERT INTO book_media (
                            book_id,
                            file_id,
                            media_type
                        )
                        VALUES ($1, $2, $3)
                        """,
                        book_id,
                        item["file_id"],
                        item["type"],
                    )

                    if item["type"] == "photo":
                        await conn.execute(
                            """
                            INSERT INTO book_photos (
                                book_id,
                                file_id
                            )
                            VALUES ($1, $2)
                            """,
                            book_id,
                            item["file_id"],
                        )

        context.user_data.pop("book_draft", None)

        await update.message.reply_text(
            "🎉 کتابت با موفقیت ثبت شد!\n\n"
            f"🔖 کد ثبت: {book_id}\n"
            "⏳ وضعیت: در انتظار تأیید مدیر\n\n"
            "بعد از بررسی مدیر، نتیجه بهت اطلاع داده می‌شه.",
            reply_markup=ReplyKeyboardMarkup(
                MAIN_MENU,
                resize_keyboard=True,
            ),
        )

        logger.info(
            f"کتاب {book_id} توسط کاربر {user.id} ثبت شد."
        )

        # اطلاع‌رسانی بعد از ذخیره موفق کتاب
        await notify_admins(context, book_id)

    except Exception:
        logger.exception("خطا هنگام ذخیره کتاب")

        await update.message.reply_text(
            "❌ هنگام ذخیره کتاب مشکلی پیش اومد. "
            "لطفاً دوباره تلاش کن."
        )


# ==================================================
# تأیید یا رد کتاب توسط مدیر
# ==================================================

async def admin_decision(update, context):
    query = update.callback_query

    if not query:
        return

    pool = context.application.bot_data.get("db_pool")

    if not await is_admin(query.from_user.id, pool):
        await query.answer(
            "⛔ شما اجازه انجام این عملیات رو ندارید.",
            show_alert=True,
        )
        return

    await query.answer()

    try:
        action, book_id_text = query.data.split(":")
        book_id = int(book_id_text)
    except (ValueError, AttributeError):
        return

    if action == "reject":
        async with pool.acquire() as conn:
            pending = await conn.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM books
                    WHERE book_id = $1
                    AND status = 'pending'
                )
                """,
                book_id,
            )

        if not pending:
            await query.message.reply_text(
                f"ℹ️ کتاب شماره {book_id} قبلاً بررسی شده یا وجود نداره."
            )
            return

        context.user_data["rejecting_book_id"] = book_id
        context.user_data["rejecting_message"] = (
            query.message.chat_id,
            query.message.message_id,
        )

        await query.message.reply_text(
            f"❌ دلیل رد کتاب شماره {book_id} رو بنویس.\n\n"
            "این دلیل فقط برای صاحب همین کتاب ارسال می‌شه.",
            reply_markup=REJECTION_KEYBOARD,
        )
        return

    if action == "approve":
        async with pool.acquire() as conn:
            book = await conn.fetchrow(
                """
                UPDATE books
                SET status = 'approved'
                WHERE book_id = $1
                AND status = 'pending'
                RETURNING user_id, title
                """,
                book_id,
            )

        if not book:
            await query.message.reply_text(
                f"ℹ️ کتاب شماره {book_id} قبلاً بررسی شده یا وجود نداره."
            )
            return

        try:
            await context.bot.send_message(
                chat_id=book["user_id"],
                text=(
                    "🎉 کتابت تأیید شد!\n\n"
                    f'📚 کتاب: {book["title"]}\n'
                    f"🔖 کد ثبت: {book_id}\n\n"
                    "کتابت با موفقیت تأیید شده است."
                ),
            )
        except Exception:
            logger.exception(
                f"ارسال پیام تأیید کتاب {book_id} به صاحبش ناموفق بود."
            )

        try:
            await query.message.edit_reply_markup(
                reply_markup=None
            )
        except Exception:
            pass



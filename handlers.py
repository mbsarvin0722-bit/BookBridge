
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
# صفحه‌کلیدها
# ==================================================

MAIN_MENU = [
    ["🎁 دیوار مهربانی | اهدای رایگان کتاب"],
    ["🛍️ بازار کتاب | خرید و فروش"],
    ["✨ ثبت کتاب برای اهدا یا فروش"],
    ["📚 کتاب‌های من"],
    ["👤 پروفایل من"],
    ["💌 پشتیبانی"],
]

MAIN_KEYBOARD = ReplyKeyboardMarkup(
    MAIN_MENU,
    resize_keyboard=True,
)

CANCEL_KEYBOARD = ReplyKeyboardMarkup(
    [["❌ لغو"]],
    resize_keyboard=True,
)

TYPE_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🎁 اهدای رایگان"],
        ["🛍️ فروش کتاب"],
        ["❌ لغو"],
    ],
    resize_keyboard=True,
)

METHOD_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["📝 ثبت یک‌جای اطلاعات"],
        ["✍️ ثبت مرحله‌به‌مرحله"],
        ["❌ لغو"],
    ],
    resize_keyboard=True,
)

FINISH_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["✅ پایان و ثبت کتاب"],
        ["❌ لغو"],
    ],
    resize_keyboard=True,
)

PROFILE_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["✏️ ویرایش پروفایل"],
        ["🔙 بازگشت به منوی اصلی"],
    ],
    resize_keyboard=True,
)

PROFILE_FIELDS = [
    ("phone", "شماره تلفن"),
    ("province", "استان"),
    ("county", "شهرستان"),
    ("city", "شهر یا روستا"),
    ("address", "نشانی پستی"),
    ("postal_code", "کد پستی"),
]

STEP_PROMPTS = {
    "title": "📚 نام کتاب رو وارد کن:",
    "subject": "📖 موضوع کتاب رو وارد کن:",
    "publisher": "🏢 نام ناشر رو وارد کن:",
    "publication_year": "📅 سال چاپ کتاب رو وارد کن:",
    "book_condition": "✨ وضعیت کتاب رو بنویس:",
    "price": "💰 قیمت فروش کتاب رو به تومان وارد کن:",
    "description": (
        "📝 توضیحات تکمیلی رو بنویس.\n"
        "اگر توضیحی نداری، علامت - رو بفرست:"
    ),
}


# ==================================================
# ابزارهای عمومی
# ==================================================

def convert_digits(value):
    persian = "۰۱۲۳۴۵۶۷۸۹"
    arabic = "٠١٢٣٤٥٦٧٨٩"

    for i in range(10):
        value = value.replace(persian[i], str(i))
        value = value.replace(arabic[i], str(i))

    return value


def parse_number(value):
    value = convert_digits(str(value))
    value = (
        value.replace(",", "")
        .replace("٬", "")
        .replace(" ", "")
        .replace("تومان", "")
        .replace("تومن", "")
    )

    if not value.isdigit():
        return None

    return int(value)


def normalize_year(value):
    year = parse_number(value)

    if year is None:
        return None

    if 0 <= year <= 99:
        year += 1400 if year <= 30 else 1300

    if year < 1000 or year > 2100:
        return None

    return year


async def is_admin(user_id, pool):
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


async def ensure_user(update, context):
    user = update.effective_user
    pool = context.application.bot_data["db_pool"]

    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO users (
                telegram_id,
                first_name,
                last_name
            )
            VALUES ($1, $2, $3)
            ON CONFLICT (telegram_id)
            DO UPDATE SET
                first_name = EXCLUDED.first_name,
                last_name = EXCLUDED.last_name
            """,
            user.id,
            user.first_name or "",
            user.last_name or "",
        )


def clear_user_states(context):
    for key in (
        "book_draft",
        "profile_state",
        "support_wait",
        "support_reply_user",
        "rejecting_book_id",
    ):
        context.user_data.pop(key, None)


def get_steps(listing_type):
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


def cancel_current_process(context):
    clear_user_states(context)


# ==================================================
# شروع ربات
# ==================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_states(context)

    await ensure_user(update, context)

    await update.message.reply_text(
        "🌸 به BookBridge خوش اومدی!\n\n"
        "اینجا می‌تونی کتاب‌هات رو رایگان اهدا کنی "
        "یا کتاب‌های موردنیازت رو بخری و بفروشی.\n\n"
        "از منوی زیر بخش موردنظرت رو انتخاب کن:",
        reply_markup=MAIN_KEYBOARD,
    )


# ==================================================
# ثبت کتاب
# ==================================================

async def begin_registration(update, context):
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


async def begin_method(update, context):
    draft = context.user_data.get("book_draft")

    if not draft or not draft.get("listing_type"):
        await update.message.reply_text(
            "اول نوع ثبت کتاب رو انتخاب کن."
        )
        return

    draft["state"] = "await_method"

    await update.message.reply_text(
        "روش ثبت اطلاعات رو انتخاب کن:\n\n"
        "📝 ثبت یک‌جا: تمام مشخصات رو در یک پیام می‌فرستی.\n"
        "✍️ مرحله‌به‌مرحله: هر مشخصات رو جدا وارد می‌کنی.",
        reply_markup=METHOD_KEYBOARD,
    )


def parse_all_details(message, listing_type):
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
        key for key in required
        if not details.get(key)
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


async def begin_step_registration(update, context):
    draft = context.user_data["book_draft"]
    draft["state"] = "await_step"
    draft["steps"] = get_steps(draft["listing_type"])
    draft["step_index"] = 0

    field = draft["steps"][0]

    await update.message.reply_text(
        "✍️ ثبت مرحله‌به‌مرحله شروع شد.\n\n"
        + STEP_PROMPTS[field],
        reply_markup=CANCEL_KEYBOARD,
    )


async def next_step(update, context):
    draft = context.user_data["book_draft"]
    draft["step_index"] += 1

    if draft["step_index"] >= len(draft["steps"]):
        await begin_media_step(update, context)
        return

    field = draft["steps"][draft["step_index"]]

    await update.message.reply_text(
        STEP_PROMPTS[field],
        reply_markup=CANCEL_KEYBOARD,
    )


async def begin_media_step(update, context):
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


# ==================================================
# ذخیره کتاب
# ==================================================

async def save_book(update, context):
    draft = context.user_data.get("book_draft")

    if not draft:
        await update.message.reply_text(
            "ثبت کتاب فعالی وجود نداره.",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    media = draft["media"]

    photos = sum(
        1 for item in media
        if item["type"] == "photo"
    )

    notes = sum(
        1 for item in media
        if item["type"] == "video_note"
    )

    if photos < 2 or notes < 1:
        await update.message.reply_text(
            "⚠️ هنوز شرایط ثبت کامل نشده.\n"
            f"📸 عکس‌ها: {photos} از حداقل ۲\n"
            f"🎥 ویدئومسیج‌ها: {notes} از حداقل ۱",
            reply_markup=FINISH_KEYBOARD,
        )
        return

    user = update.effective_user
    details = draft["details"]
    pool = context.application.bot_data.get("db_pool")

    if not pool:
        await update.message.reply_text(
            "❌ ارتباط با دیتابیس برقرار نیست."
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
            "بعد از بررسی مدیر، نتیجه برات ارسال می‌شه.",
            reply_markup=MAIN_KEYBOARD,
        )

        logger.info(
            f"کتاب {book_id} توسط کاربر {user.id} ثبت شد."
        )

        await notify_admins(context, book_id)

    except Exception:
        logger.exception("خطا هنگام ذخیره کتاب")

        await update.message.reply_text(
            "❌ ذخیره کتاب با مشکل مواجه شد. "
            "لطفاً دوباره تلاش کن."
        )


# ==================================================
# اطلاع‌رسانی به مدیران
# ==================================================

async def notify_admins(context, book_id):
    pool = context.application.bot_data["db_pool"]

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

    if not book:
        return

    kind = (
        "🎁 اهدای رایگان"
        if book["listing_type"] == "donation"
        else "🛍️ فروش"
    )

    price = (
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
        f"🔖 کد کتاب: {book_id}\n"
        f"👤 ثبت‌کننده: {owner}\n"
        f'🆔 شناسه کاربر: {book["user_id"]}\n\n'
        f'📖 نام: {book["title"]}\n'
        f'📚 موضوع: {book["subject"] or "ثبت نشده"}\n'
        f'🏢 ناشر: {book["publisher"] or "ثبت نشده"}\n'
        f'📅 سال چاپ: {book["publication_year"] or "ثبت نشده"}\n'
        f'✨ وضعیت: {book["book_condition"] or "ثبت نشده"}\n'
        f"📌 نوع: {kind}\n"
        f"💰 قیمت: {price}\n"
        f'📝 توضیحات: {book["description"] or "بدون توضیحات"}\n\n'
        "⏳ در انتظار بررسی"
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ تأیید",
                callback_data=f"approve:{book_id}",
            ),
            InlineKeyboardButton(
                "❌ رد",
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
                f"ارسال کتاب {book_id} به مدیر {admin_id} ناموفق بود."
            )


# ==================================================
# تصمیم مدیر: تأیید یا رد
# ==================================================

async def admin_decision(update, context):
    query = update.callback_query
    pool = context.application.bot_data.get("db_pool")

    if not await is_admin(query.from_user.id, pool):
        await query.answer(
            "⛔ اجازه انجام این عملیات رو نداری.",
            show_alert=True,
        )
        return

    try:
        action, book_text = query.data.split(":")
        book_id = int(book_text)
    except (ValueError, AttributeError):
        await query.answer(
            "درخواست نامعتبر است.",
            show_alert=True,
        )
        return

    await query.answer()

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
                "این کتاب قبلاً بررسی شده یا وجود نداره."
            )
            return

        context.user_data["rejecting_book_id"] = book_id

        await query.message.reply_text(
            f"❌ دلیل رد کتاب شماره {book_id} رو بنویس.\n\n"
            "این دلیل فقط برای صاحب همین کتاب ارسال می‌شه.\n"
            "برای لغو، دکمه لغو رو بزن.",
            reply_markup=CANCEL_KEYBOARD,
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
                "این کتاب قبلاً بررسی شده یا وجود نداره."
            )
            return

        try:
            await context.bot.send_message(
                chat_id=book["user_id"],
                text=(
                    "🎉 کتابت تأیید شد!\n\n"
                    f'📚 کتاب: {book["title"]}\n'
                    f"🔖 کد ثبت: {book_id}\n\n"
                    "کتابت اکنون در بخش مربوط به خودش نمایش داده می‌شه."
                ),
            )
        except Exception:
            logger.exception(
                f"ارسال پیام تأیید کتاب {book_id} ناموفق بود."
            )

        await query.message.edit_reply_markup(
            reply_markup=None
        )


async def reject_book(update, context, reason):
    book_id = context.user_data.get("rejecting_book_id")

    if not book_id:
        return False

    pool = context.application.bot_data["db_pool"]

    async with pool.acquire() as conn:
        book = await conn.fetchrow(
            """
            UPDATE books
            SET status = 'rejected',
                rejection_reason = $2
            WHERE book_id = $1
            AND status = 'pending'
            RETURNING user_id, title
            """,
            book_id,
            reason,
        )

    context.user_data.pop("rejecting_book_id", None)

    if not book:
        await update.message.reply_text(
            "این کتاب قبلاً بررسی شده یا وجود نداره.",
            reply_markup=MAIN_KEYBOARD,
        )
        return True

    try:
        await context.bot.sen
        
d_message(
            chat_id=book["user_id"],
            text=(
                "❌ کتابت تأیید نشد.\n\n"
                f'📚 کتاب: {book["title"]}\n'
                f"🔖 کد ثبت: {book_id}\n"
                f"📝 دلیل رد: {reason}"
            ),
        )
    except Exception:
        logger.exception(
            f"ارسال پیام رد کتاب {book_id} ناموفق بود."
        )

    await update.message.reply_text(
        f"رد کتاب شماره {book_id} ثبت شد.",
        reply_markup=MAIN_KEYBOARD,
    )

    return True


# ==================================================
# نمایش کتاب‌های تأییدشده
# ==================================================

async def show_listings(update, context, listing_type):
    pool = context.application.bot_data["db_pool"]

    async with pool.acquire() as conn:
        books = await conn.fetch(
            """
            SELECT
                b.book_id,
                b.title,
                b.subject,
                b.publisher,
                b.publication_year,
                b.book_condition,
                b.price,
                b.description,
                b.user_id,
                (
                    SELECT file_id
                    FROM book_photos
                    WHERE book_id = b.book_id
                    ORDER BY photo_id
                    LIMIT 1
                ) AS photo
            FROM books b
            WHERE b.status = 'approved'
            AND b.listing_type = $1
            ORDER BY b.created_at DESC
            LIMIT 20
            """,
            listing_type,
        )

    if not books:
        await update.message.reply_text(
            "فعلاً کتاب تأییدشده‌ای در این بخش وجود نداره.",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    for book in books:
        price = (
            "🎁 رایگان"
            if listing_type == "donation"
            else f'{book["price"]:,} تومان'
        )

        caption = (
            f'📚 {book["title"]}\n\n'
            f'📖 موضوع: {book["subject"] or "نامشخص"}\n'
            f'🏢 ناشر: {book["publisher"] or "نامشخص"}\n'
            f'📅 سال چاپ: {book["publication_year"] or "نامشخص"}\n'
            f'✨ وضعیت: {book["book_condition"] or "نامشخص"}\n'
            f'💰 قیمت: {price}\n'
            f'📝 توضیحات: {book["description"] or "ندارد"}\n\n'
            f'🔖 کد کتاب: {book["book_id"]}\n'
            f'👤 <a href="tg://user?id={book["user_id"]}">ارتباط با صاحب کتاب</a>'
        )

        if book["photo"]:
            await update.message.reply_photo(
                photo=book["photo"],
                caption=caption,
                parse_mode="HTML",
            )
        else:
            await update.message.reply_text(
                caption,
                parse_mode="HTML",
            )


# ==================================================
# کتاب‌های من
# ==================================================

async def show_my_books(update, context):
    pool = context.application.bot_data["db_pool"]
    user_id = update.effective_user.id

    async with pool.acquire() as conn:
        books = await conn.fetch(
            """
            SELECT book_id, title, listing_type, status, price
            FROM books
            WHERE user_id = $1
            ORDER BY created_at DESC
            LIMIT 30
            """,
            user_id,
        )

    if not books:
        await update.message.reply_text(
            "هنوز کتابی ثبت نکردی.",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    for book in books:
        status = {
            "pending": "⏳ در انتظار تأیید",
            "approved": "✅ تأیید شده",
            "rejected": "❌ رد شده",
        }.get(book["status"], "نامشخص")

        kind = (
            "🎁 اهدا"
            if book["listing_type"] == "donation"
            else "🛍️ فروش"
        )

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "🗑️ حذف آگهی",
                    callback_data=f'delete:{book["book_id"]}',
                )
            ]
        ])

        await update.message.reply_text(
            f'📚 {book["title"]}\n'
            f'🔖 کد: {book["book_id"]}\n'
            f'📌 نوع: {kind}\n'
            f'💰 قیمت: {book["price"]:,} تومان\n'
            f'📍 وضعیت: {status}',
            reply_markup=keyboard,
        )


# ==================================================
# پروفایل
# ==================================================

async def show_profile(update, context):
    pool = context.application.bot_data["db_pool"]

    async with pool.acquire() as conn:
        user = await conn.fetchrow(
            "SELECT * FROM users WHERE telegram_id = $1",
            update.effective_user.id,
        )

    if not user:
        await ensure_user(update, context)

        async with pool.acquire() as conn:
            user = await conn.fetchrow(
                "SELECT * FROM users WHERE telegram_id = $1",
                update.effective_user.id,
            )

    text = (
        "👤 پروفایل من\n\n"
        f'نام: {user["first_name"] or "-"}\n'
        f'نام خانوادگی: {user["last_name"] or "-"}\n'
        f'تلفن: {user["phone"] or "-"}\n'
        f'استان: {user["province"] or "-"}\n'
        f'شهرستان: {user["county"] or "-"}\n'
        f'شهر یا روستا: {user["city"] or "-"}\n'
        f'نشانی: {user["address"] or "-"}\n'
        f'کد پستی: {user["postal_code"] or "-"}'
    )

    await update.message.reply_text(
        text,
        reply_markup=PROFILE_KEYBOARD,
    )


async def begin_profile_edit(update, context):
    context.user_data["profile_state"] = {
        "index": 0,
    }

    await update.message.reply_text(
        f"✏️ {PROFILE_FIELDS[0][1]} رو وارد کن:",
        reply_markup=CANCEL_KEYBOARD,
    )


async def handle_profile_input(update, context):
    state = context.user_data.get("profile_state")

    if not state:
        return False

    index = state["index"]

    if index >= len(PROFILE_FIELDS):
        context.user_data.pop("profile_state", None)
        return True

    column, label = PROFILE_FIELDS[index]
    value = update.message.text.strip()

    if not value:
        await update.message.reply_text(
            f"{label} نمی‌تونه خالی باشه."
        )
        return True

    pool = context.application.bot_data["db_pool"]

    async with pool.acquire() as conn:
        await conn.execute(
            f"""
            UPDATE users
            SET {column} = $1
            WHERE telegram_id = $2
            """,
            value,
            update.effective_user.id,
        )

    state["index"] += 1

    if state["index"] >= len(PROFILE_FIELDS):
        context.user_data.pop("profile_state", None)

        await update.message.reply_text(
            "✅ اطلاعات پروفایلت ذخیره شد.",
            reply_markup=MAIN_KEYBOARD,
        )
    else:
        next_label = PROFILE_FIELDS[state["index"]][1]

        await update.message.reply_text(
            f"حالا {next_label} رو وارد کن:",
            reply_markup=CANCEL_KEYBOARD,
        )

    return True


# ==================================================
# پشتیبانی
# ==================================================

async def begin_support(update, context):
    context.user_data["support_wait"] = True

    await update.message.reply_text(
        "💌 پیام خودت رو برای پشتیبانی بفرست:",
        reply_markup=CANCEL_KEYBOARD,
    )


async def send_support_message(update, context):
    pool = context.application.bot_data["db_pool"]
    user_id = update.effective_user.id
    message = update.message.text.strip()

    async with pool.acquire() as conn:
        support_id = await conn.fetchval(
            """
            INSERT INTO support_messages (user_id, message)
            VALUES ($1, $2)
            RETURNING support_id
            """,
            user_id,
            message,
        )

        admins = await conn.fetch(
            "SELECT telegram_id FROM admins"
        )

    context.user_data.pop("support_wait", None)

    for admin in admins:
        try:
            await context.bot.send_message(
                chat_id=admin["telegram_id"],
                text=(
                    "💌 پیام جدید پشتیبانی\n\n"
                    f"🔖 کد پیام: {support_id}\n"
                    f"🆔 شناسه کاربر: {user_id}\n\n"
                    f"{message}"
                ),
                reply_markup=InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton(
                            "✉️ پاسخ به کاربر",
                            callback_data=f'supportreply:{user_id}',
                        )
                    ]
                ]),
            )
        except Exception:
            logger.exception("ارسال پیام پشتیبانی به مدیر ناموفق بود.")

    await update.message.reply_text(
        "✅ پیام تو برای پشتیبانی ارسال شد.",
        reply_markup=MAIN_KEYBOARD,
    )




async def handle_admin_support_reply(update, context, user_id):
    query = update.callback_query

    if not await is_admin(
        query.from_user.id,
        context.application.bot_data.get("db_pool"),
    ):
        return

    context.user_data["support_reply_user"] = user_id

    await query.message.reply_text(
        "✍️ پاسخ خودت رو برای کاربر بنویس:",
        reply_markup=CANCEL_KEYBOARD,
    )
    
async def send_admin_support_reply(update, context):
    user_id = context.user_data.get("support_reply_user")

    if not user_id:
        return False

    message = update.message.text.strip()

    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"💌 پاسخ پشتیبانی:\n\n{message}",
        )
    except Exception:
        logger.exception("ارسال پاسخ پشتیبانی ناموفق بود.")

        await update.message.reply_text(
            "❌ ارسال پاسخ انجام نشد."
        )
        return True

    context.user_data.pop("support_reply_user", None)

    await update.message.reply_text(
        "✅ پاسخ برای کاربر ارسال شد.",
        reply_markup=MAIN_KEYBOARD,
    )

    return True


# ==================================================
# دکمه‌های داخلی
# ==================================================

async def on_callback(update, context):
    query = update.callback_query
    await query.answer()

    try:
        action, value = query.data.split(":")
        value = int(value)
    except (ValueError, AttributeError):
        return

    pool = context.application.bot_data["db_pool"]

    if action == "delete":
        async with pool.acquire() as conn:
            deleted = await conn.fetchval(
                """
                DELETE FROM books
                WHERE book_id = $1
                AND user_id = $2
                RETURNING book_id
                """,
                value,
                query.from_user.id,
            )

        if deleted:
            await query.edit_message_text(
                "🗑️ آگهی با موفقیت حذف شد."
            )
        else:
            await query.message.reply_text(
                "این آگهی متعلق به تو نیست یا قبلاً حذف شده."
            )

    elif action == "supportreply":
        await handle_admin_support_reply(
            update,
            context,
            value,
        )


# ==================================================
# مدیریت پیام‌های متنی
# ==================================================

async def on_message(update, context):
    text = update.message.text.strip()

    if text == "❌ لغو":
        clear_user_states(context)

        await update.message.reply_text(
            "عملیات لغو شد.",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    if await send_admin_support_reply(update, context):
        return

    if context.user_data.get("rejecting_book_id"):
        await reject_book(update, context, text)
        return

    if await handle_profile_input(update, context):
        return

    if context.user_data.get("support_wait"):
        await send_support_message(update, context)
        return

    draft = context.user_data.get("book_draft")

    if draft:
        state = draft.get("state")

        if state == "await_type":
            if text == "🎁 اهدای رایگان":
                draft["listing_type"] = "donation"
                draft["details"]["price"] = 0

            elif text == "🛍️ فروش کتاب":
                draft["listing_type"] = "sale"

            else:
                await update.message.reply_text(
                    "لطفاً یکی از دو نوع ثبت رو انتخاب کن.",
                    reply_markup=TYPE_KEYBOARD,
                )
                return

            await begin_method(update, context)
            return

        if state == "await_method":
            if text == "📝 ثبت یک‌جای اطلاعات":
                draft["state"] = "await_all_details"

                example = (
                    "نام کتاب: ریاضی یازدهم\n"
                    "موضوع: ریاضی\n"
                    "ناشر: خیلی سبز\n"
                    "سال چاپ: ۱۴۰۵\n"
                    "وضعیت کتاب: تمیز\n"
                )

                if draft["listing_type"] == "sale":
                    example += "قیمت فروش: ۲۰۰۰۰۰\n"

                example += "توضیحات: -"

                await update.message.reply_text(
                    "تمام مشخصات رو با همین قالب در یک پیام بفرست:\n\n"
                    + example,
                    reply_markup=CANCEL_KEYBOARD,
                )
                return

            if text == "✍️ ثبت مرحله‌به‌مرحله":
                await begin_step_registration(update, context)
                return

        if state == "await_all_details":
            details, missing, error = parse_all_details(
                text,
                draft["listing_type"],
            )

            if error == "missing":
                await update.message.reply_text(
                    "این اطلاعات ناقصه:\n"
                    + "\n".join(missing)
                    + "\n\nلطفاً همه مشخصات رو دوباره بفرست."
                )
                return

            if error == "year":
                await update.message.reply_text(
                    "سال چاپ معتبر نیست. دوباره وارد کن."
                )
                return

            if error == "price":
                await update.message.reply_text(
                    "قیمت فروش باید عددی و بیشتر از صفر باشه."
                )
                return

            draft["details"] = details
            await begin_media_step(update, context)
            return

        if state == "await_step":
            field = draft["steps"][draft["step_index"]]
            value = text.strip()

            if field == "publication_year":
                value = normalize_year(value)

                if value is None:
                    await update.message.reply_text(
                        "سال چاپ معتبر نیست. دوباره وارد کن."
                    )
                    return

            if field == "price":
                value = parse_number(value)

                if value is None or value <= 0:
                    await update.message.reply_text(
                        "قیمت باید عددی و بیشتر از صفر باشه."
                    )
                    return

            if field == "description" and value in ("-", "ـ"):
                value = ""

            draft["details"][field] = value

            await next_step(update, context)
            return

        if state == "await_media":
            if text == "✅ پایان و ثبت کتاب":
                await save_book(update, context)
                return

            await update.message.reply_text(
                "لطفاً عکس یا ویدئوهای کتاب رو بفرست؛ "
                "برای پایان، دکمه پایان و ثبت کتاب رو بزن."
            )
            return

    if text == "✨ ثبت کتاب برای اهدا یا فروش":
        await begin_registration(update, context)

    elif text == "🎁 دیوار مهربانی | اهدای رایگان کتاب":
        await show_listings(update, context, "donation")

    elif text == "🛍️ بازار کتاب | خرید و فروش":
        await show_listings(update, context, "sale")

    elif text == "📚 کتاب‌های من":
        await show_my_books(update, context)

    elif text == "👤 پروفایل من":
        await show_profile(update, context)

    elif text == "✏️ ویرایش پروفایل":
        await begin_profile_edit(update, context)

    elif text == "🔙 بازگشت به منوی اصلی":
        clear_user_states(context)

        await update.message.reply_text(
            "منوی اصلی:",
            reply_markup=MAIN_KEYBOARD,
        )

    elif text == "💌 پشتیبانی":
        await begin_support(update, context)

    else:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های منو رو انتخاب کن.",
            reply_markup=MAIN_KEYBOARD,
        )


# ==================================================
# دریافت عکس و ویدئو
# ==================================================

async def on_media(update, context):
    draft = context.user_data.get("book_draft")

    if not draft or draft.get("state") != "await_media":
        await update.message.reply_text(
            "برای ارسال عکس و ویدئو، اول ثبت کتاب رو شروع کن."
        )
        return

    message = update.message

    if message.photo:
        file_id = message.photo[-1].file_id
        media_type = "photo"

    elif message.video_note:
        file_id = message.video_note.file_id
        media_type = "video_note"

    elif message.video:
        file_id = message.video.file_id
        media_type = "video"

    else:
        return

    draft["media"].append({
        "file_id": file_id,
        "type": media_type,
    })

    photos = sum(
        1 for item in draft["media"]
        if item["type"] == "photo"
    )

    notes = sum(
        1 for item in draft["media"]
        if item["type"] == "video_note"
    )

    await update.message.reply_text(
        "✅ فایل دریافت شد.\n"
        f"📸 عکس‌ها: {photos}/2\n"
        f"🎥 ویدئومسیج‌ها: {notes}/1"
    )


# ==================================================
# مدیریت خطاها
# ==================================================

async def on_error(update, context):
    logger.exception(
        "خطای پیش‌بینی‌نشده در ربات",
        exc_info=context.error,
        )
        

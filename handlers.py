from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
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
    [["🎁 اهدای رایگان"], ["🛍️ فروش کتاب"], ["❌ لغو"]], resize_keyboard=True
)
METHOD_KEYBOARD = ReplyKeyboardMarkup(
    [["📝 ثبت یک‌جای اطلاعات"], ["✍️ ثبت مرحله‌به‌مرحله"], ["❌ لغو"]],
    resize_keyboard=True,
)
FINISH_KEYBOARD = ReplyKeyboardMarkup(
    [["✅ پایان و ثبت کتاب"], ["❌ لغو"]], resize_keyboard=True
)
PROFILE_KEYBOARD = ReplyKeyboardMarkup(
    [["✏️ ویرایش پروفایل"], ["🔙 بازگشت به منوی اصلی"]], resize_keyboard=True
)


def convert_digits(value):
    value = str(value)
    for i, char in enumerate("۰۱۲۳۴۵۶۷۸۹"):
        value = value.replace(char, str(i))
    for i, char in enumerate("٠١٢٣٤٥٦٧٨٩"):
        value = value.replace(char, str(i))
    return value


def parse_number(value):
    value = convert_digits(value)
    value = value.replace(",", "").replace("٬", "").replace(" ", "")
    value = value.replace("تومان", "").replace("تومن", "")
    return int(value) if value.isdigit() else None


def normalize_year(value):
    year = parse_number(value)
    if year is None:
        return None
    if 0 <= year <= 99:
        year += 1400 if year <= 30 else 1300
    return year if 1000 <= year <= 2100 else None


def clear_user_states(context):
    for key in (
        "book_draft", "profile_state", "support_wait",
        "support_reply_user", "rejecting_book_id",
    ):
        context.user_data.pop(key, None)


async def is_admin(user_id, pool):
    if not pool:
        return False
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM admins WHERE telegram_id = $1)", user_id
        ))


async def ensure_user(update, context):
    user = update.effective_user
    pool = context.application.bot_data.get("db_pool")
    if not pool or not user:
        return
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO users (telegram_id, first_name, last_name)
               VALUES ($1, $2, $3)
               ON CONFLICT (telegram_id) DO UPDATE SET
               first_name = EXCLUDED.first_name,
               last_name = EXCLUDED.last_name""",
            user.id, user.first_name or "", user.last_name or "",
        )


def get_steps(listing_type):
    steps = ["title", "subject", "publisher", "publication_year", "book_condition"]
    if listing_type == "sale":
        steps.append("price")
    steps.append("description")
    return steps


def contact_keyboard(user_id, username=None):
    url = f"https://t.me/{username}" if username else f"tg://user?id={user_id}"
    return InlineKeyboardMarkup([[InlineKeyboardButton("💌 ارتباط با صاحب کتاب", url=url)]])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_states(context)
    await ensure_user(update, context)
    await update.message.reply_text(
        "🌼 به bookloop خوش اومدی!\n\n"
        "اینجا می‌تونی کتاب‌هات رو رایگان اهدا کنی "
        "یا کتاب‌های موردنیازت رو بخری و بفروشی.\n\n"
        "از منوی زیر بخش موردنظرت رو انتخاب کن:",
        reply_markup=MAIN_KEYBOARD,
    )


async def begin_registration(update, context):
    clear_user_states(context)
    context.user_data["book_draft"] = {"state": "await_type", "details": {}, "media": []}
    await update.message.reply_text("✨ می‌خوای کتابت رو چطور ثبت کنی؟", reply_markup=TYPE_KEYBOARD)


async def begin_method(update, context):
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


def parse_all_details(message, listing_type):
    aliases = {
        "نام کتاب": "title", "نام": "title", "موضوع": "subject",
        "ناشر": "publisher", "سال چاپ": "publication_year",
        "وضعیت کتاب": "book_condition", "وضعیت": "book_condition",
        "قیمت": "price", "قیمت فروش": "price", "توضیحات": "description",
    }
    details = {}
    for line in message.replace("：", ":").splitlines():
        if ":" in line:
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
    details.update(publication_year=year, price=price, description=description)
    return details, [], None


async def begin_step_registration(update, context):
    draft = context.user_data["book_draft"]
    draft["state"] = "await_step"
    draft["steps"] = get_steps(draft["listing_type"])
    draft["step_index"] = 0
    await update.message.reply_text(
        "✍️ ثبت مرحله‌به‌مرحله شروع شد.\n\n" + STEP_PROMPTS[draft["steps"][0]],
        reply_markup=CANCEL_KEYBOARD,
    )


async def begin_media_step(update, context):
    draft = context.user_data["book_draft"]
    draft["state"] = "await_media"
    await update.message.reply_text(
        "📸 حالا عکس و ویدئوهای کتاب رو بفرست.\n\n"
        "شرایط ثبت:\n• حداقل ۲ عکس از کتاب\n• حداقل ۱ ویدئومسیج گرد تلگرام\n"
        "• ویدئوی کوتاه معمولی اختیاریه\n\n"
        "بعد از ارسال موارد ضروری، روی پایان و ثبت کتاب بزن.",
        reply_markup=FINISH_KEYBOARD,
    )


async def next_step(update, context):
    draft = context.user_data["book_draft"]
    draft["step_index"] += 1
    if draft["step_index"] >= len(draft["steps"]):
        await begin_media_step(update, context)
        return
    await update.message.reply_text(
        STEP_PROMPTS[draft["steps"][draft["step_index"]]], reply_markup=CANCEL_KEYBOARD
    )


async def on_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    draft = context.user_data.get("book_draft")
    if not draft or draft.get("state") != "await_media":
        await update.message.reply_text("برای ارسال عکس و ویدئو، اول ثبت کتاب رو شروع کن.")
        return
    message = update.message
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
    await update.message.reply_text(
        f"✅ فایل دریافت شد.\n\n📸 تعداد عکس‌ها: {photos}\n🎥 تعداد ویدئومسیج‌ها: {notes}\n\n"
        "بعد از تکمیل موارد ضروری، پایان و ثبت کتاب رو بزن."
    )


async def save_book(update, context):
    draft = context.user_data.get("book_draft")
    if not draft:
        await update.message.reply_text("ثبت کتاب فعالی وجود نداره.", reply_markup=MAIN_KEYBOARD)
        return
    media = draft["media"]
    photos = sum(x["type"] == "photo" for x in media)
    notes = sum(x["type"] == "video_note" for x in media)
    if photos < 2 or notes < 1:
        await update.message.reply_text(
            f"⚠️ شرایط ثبت کامل نشده.\n📸 عکس‌ها: {photos} از ۲\n🎥 ویدئومسیج‌ها: {notes} از ۱",
            reply_markup=FINISH_KEYBOARD,
        )
        return
    user = update.effective_user
    pool = context.application.bot_data.get("db_pool")
    if not pool:
        await update.message.reply_text("❌ ارتباط با دیتابیس برقرار نیست.")
        return
    details = draft["details"]
    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """INSERT INTO users (telegram_id, first_name, last_name)
                       VALUES ($1, $2, $3) ON CONFLICT (telegram_id) DO NOTHING""",
                    user.id, user.first_name or "", user.last_name or "",
                )
                book_id = await conn.fetchval(
                    """INSERT INTO books (user_id, listing_type, title, subject, publisher,
                       publication_year, book_condition, price, description, status)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,'pending') RETURNING book_id""",
                    user.id, draft["listing_type"], details["title"], details["subject"],
                    details["publisher"], details["publication_year"], details["book_condition"],
                    details["price"], details.get("description", ""),
                )
                for item in media:
                    await conn.execute(
                        "INSERT INTO book_media (book_id, file_id, media_type) VALUES ($1,$2,$3)",
                        book_id, item["file_id"], item["type"],
                    )
                    if item["type"] == "photo":
                        await conn.execute(
                            "INSERT INTO book_photos (book_id, file_id) VALUES ($1,$2)",
                            book_id, item["file_id"],
                        )
        context.user_data.pop("book_draft", None)
        await update.message.reply_text(
            f"🎉 کتابت با موفقیت ثبت شد!\n\n🔖 کد ثبت: {book_id}\n⏳ وضعیت: در انتظار تأیید مدیر\n\n"
            "بعد از بررسی مدیر، نتیجه برات ارسال می‌شه.", reply_markup=MAIN_KEYBOARD,
        )
        logger.info("کتاب %s توسط کاربر %s ثبت شد.", book_id, user.id)
        await notify_admins(context, book_id)
    except Exception:
        logger.exception("خطا هنگام ذخیره کتاب")
        await update.message.reply_text("❌ ذخیره کتاب با مشکل مواجه شد. لطفاً دوباره تلاش کن.")


async def notify_admins(context, book_id):
    pool = context.application.bot_data.get("db_pool")
    if not pool:
        return
    async with pool.acquire() as conn:
        book = await conn.fetchrow(
            """SELECT b.*, u.first_name, u.last_name FROM books b
               LEFT JOIN users u ON u.telegram_id=b.user_id WHERE b.book_id=$1""", book_id
        )
        media = await conn.fetch(
            "SELECT file_id, media_type FROM book_media WHERE book_id=$1 ORDER BY media_id", book_id
        )
        admins = await conn.fetch("SELECT telegram_id FROM admins")
    if not book:
        return
    kind = "🎁 اهدای رایگان" if book["listing_type"] == "donation" else "🛍️ فروش"
    price = "رایگان" if book["listing_type"] == "donation" else f'{book["price"]:,} تومان'
    owner = f'{book["first_name"] or ""} {book["last_name"] or ""}'.strip() or "نامشخص"
    text = (
        "📚 کتاب جدید برای بررسی مدیر\n\n"
        f"🔖 کد کتاب: {book_id}\n👤 ثبت‌کننده: {owner}\n🆔 شناسه کاربر: {book['user_id']}\n\n"
        f"📖 نام: {book['title']}\n📚 موضوع: {book['subject'] or 'ثبت نشده'}\n"
        f"🏢 ناشر: {book['publisher'] or 'ثبت نشده'}\n📅 سال چاپ: {book['publication_year'] or 'ثبت نشده'}\n"
        f"✨ وضعیت: {book['book_condition'] or 'ثبت نشده'}\n📌 نوع: {kind}\n💰 قیمت: {price}\n"
        f"📝 توضیحات: {book['description'] or 'بدون توضیحات'}\n\n⏳ در انتظار بررسی"
    )
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ تأیید", callback_data=f"approve:{book_id}"),
        InlineKeyboardButton("❌ رد", callback_data=f"reject:{book_id}"),
    ]])
    sent = 0
    for admin in admins:
        admin_id = admin["telegram_id"]
        try:
            await context.bot.send_message(chat_id=admin_id, text=text, reply_markup=keyboard)
            sent += 1
            for item in media:
                if item["media_type"] == "photo":
                    await context.bot.send_photo(chat_id=admin_id, photo=item["file_id"])
                elif item["media_type"] == "video":
                    await context.bot.send_video(chat_id=admin_id, video=item["file_id"])
                elif item["media_type"] == "video_note":
                    await context.bot.send_video_note(chat_id=admin_id, video_note=item["file_id"])
        except TelegramError:
            logger.exception("ارسال کتاب %s به مدیر %s ناموفق بود.", book_id, admin_id)
    if sent == 0:
        logger.warning("هیچ مدیری اعلان کتاب %s را دریافت نکرد.", book_id)


async def publish_book_to_channel(context, book_id):
    pool = context.application.bot_data.get("db_pool")
    if not pool:
        raise RuntimeError("اتصال دیتابیس برقرار نیست.")
    async with pool.acquire() as conn:
        book = await conn.fetchrow(
            """SELECT b.*, u.first_name, u.last_name, u.telegram_id, u.phone
               FROM books b LEFT JOIN users u ON u.telegram_id=b.user_id
               WHERE b.book_id=$1 AND b.status='approved'""", book_id
        )
        media = await conn.fetch(
            "SELECT file_id, media_type FROM book_media WHERE book_id=$1 ORDER BY media_id", book_id
        )
    if not book:
        raise ValueError("کتاب تأییدشده پیدا نشد.")
    kind = "🎁 اهدای رایگان" if book["listing_type"] == "donation" else "🛍️ فروش کتاب"
    price = "رایگان" if book["listing_type"] == "donation" else f'{book["price"]:,} تومان'
    owner_name = f'{book["first_name"] or ""} {book["last_name"] or ""}'.strip() or "کاربر BookLoop"
    caption = (
        f"📚 {book['title']}\n\n🔖 کد آگهی: {book_id}\n📌 نوع آگهی: {kind}\n"
        f"📖 موضوع: {book['subject'] or 'ثبت نشده'}\n🏢 ناشر: {book['publisher'] or 'ثبت نشده'}\n"
        f"📅 سال چاپ: {book['publication_year'] or 'ثبت نشده'}\n"
        f"✨ وضعیت کتاب: {book['book_condition'] or 'ثبت نشده'}\n💰 قیمت: {price}\n"
        f"📝 توضیحات: {book['description'] or 'بدون توضیحات'}\n\n"
        f"👤 ثبت‌کننده: {owner_name}\n\n📚 BookLoop | سفر کتاب"
    )
    photos = [x["file_id"] for x in media if x["media_type"] == "photo"]
    videos = [x for x in media if x["media_type"] in ("video", "video_note")]
    if photos:
        # آلبوم تلگرام حداکثر ۱۰ رسانه دارد؛ کپشن روی عکس اول قرار می‌گیرد.
        photo_group = photos[:10]
        if len(photo_group) == 1:
            await context.bot.send_photo(CHANNEL_ID, photo_group[0], caption=caption)
        else:
            from telegram import InputMediaPhoto
            group = [InputMediaPhoto(p, caption=caption if i == 0 else None) for i, p in enumerate(photo_group)]
            await context.bot.send_media_group(CHANNEL_ID, group)
        for extra in photos[10:]:
            await context.bot.send_photo(CHANNEL_ID, extra)
    else:
        await context.bot.send_message(CHANNEL_ID, caption)
    for item in videos:
        if item["media_type"] == "video":
            await context.bot.send_video(CHANNEL_ID, item["file_id"])
        else:
            await context.bot.send_video_note(CHANNEL_ID, item["file_id"])


async def admin_decision(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    pool = context.application.bot_data.get("db_pool")
    if not await is_admin(user_id, pool):
        await query.message.reply_text("اجازه انجام این کار رو نداری.")
        return
    action, raw_id = query.data.split(":", 1)
    book_id = int(raw_id)
    if action == "reject":
        context.user_data["rejecting_book_id"] = book_id
        await query.message.reply_text(
            f"دلیل رد کتاب شماره {book_id} رو در یک پیام بفرست. برای لغو /cancel رو بزن."
        )
        await query.edit_message_reply_markup(reply_markup=None)
        return
    if action == "approve":
        async with pool.acquire() as conn:
            status = await conn.fetchval("SELECT status FROM books WHERE book_id=$1", book_id)
            if status != "pending":
                await query.message.reply_text("این آگهی قبلاً بررسی شده یا وجود نداره.")
                return
            await conn.execute("UPDATE books SET status='approved' WHERE book_id=$1", book_id)
        try:
            await publish_book_to_channel(context, book_id)
        except Exception:
            logger.exception("انتشار کتاب %s در کانال ناموفق بود.", book_id)
            async with pool.acquire() as conn:
                await conn.execute("UPDATE books SET status='pending' WHERE book_id=$1", book_id)
            await query.message.reply_text(
                "❌ انتشار در کانال ناموفق بود؛ وضعیت آگهی به حالت در انتظار برگشت. دسترسی ربات به کانال و لاگ را بررسی کن."
            )
            return
        async with pool.acquire() as conn:
            owner_id = await conn.fetchval("SELECT user_id FROM books WHERE book_id=$1", book_id)
        if owner_id:
            try:
                await context.bot.send_message(owner_id, f"🎉 کتاب شماره {book_id} تأیید و در کانال منتشر شد.")
            except TelegramError:
                logger.warning("ارسال پیام تأیید به کاربر %s ممکن نشد.", owner_id)
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(f"✅ کتاب {book_id} تأیید و برای انتشار ارسال شد.")


async def reject_book(update, context, book_id, reason):
    pool = context.application.bot_data.get("db_pool")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """UPDATE books SET status='rejected', rejection_reason=$2
               WHERE book_id=$1 AND status='pending' RETURNING user_id""", book_id, reason
        )
    if not row:
        await update.message.reply_text("این آگهی در انتظار بررسی نیست یا قبلاً بررسی شده.")
        return
    try:
        await context.bot.send_message(
            row["user_id"],
            f"❌ کتاب شماره {book_id} تأیید نشد.\nدلیل مدیر: {reason}",
        )
    except TelegramError:
        logger.warning("ارسال نتیجه رد به کاربر %s ناموفق بود.", row["user_id"])
    await update.message.reply_text(f"آگهی {book_id} رد شد.")


async def show_books(update, context, listing_type):
    pool = context.application.bot_data.get("db_pool")
    if not pool:
        await update.message.reply_text("ارتباط با دیتابیس برقرار نیست.")
      return
    async with pool.acquire() as conn:    
        books = await conn.fetch(
                """
                SELECT b.*, u.first_name, u.last_name, u.telegram_id
                FROM books b
                LEFT JOIN users u ON u.telegram_id = b.user_id
                WHERE b.status = 'approved'
                AND b.listing_type = $1
                ORDER BY b.created_at DESC
                LIMIT 20
                """,
                listing_type,
            )
        

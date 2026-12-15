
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

FINISH_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("✅ پایان و ثبت کتاب")],
        [KeyboardButton("❌ لغو ثبت")],
    ],
    resize_keyboard=True
)

METHOD_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("📝 ثبت یک‌جای اطلاعات")],
        [KeyboardButton("✍️ ثبت مرحله‌به‌مرحله")],
        [KeyboardButton("❌ لغو ثبت")],
    ],
    resize_keyboard=True
)

TYPE_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("🎁 اهدای رایگان")],
        [KeyboardButton("🛍️ فروش کتاب")],
        [KeyboardButton("❌ لغو ثبت")],
    ],
    resize_keyboard=True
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
        "book_condition": "✨ وضعیت کتاب رو بنویس؛ مثلاً نو، تمیز یا دارای خط‌خوردگی:",
        "price": "💰 قیمت فروش کتاب رو به تومان وارد کن:",
        "description": "📝 توضیحات تکمیلی کتاب رو بنویس.\nاگر توضیحی نداری، فقط علامت - رو بفرست:",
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


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user

    context.user_data.pop("book_draft", None)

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


async def begin_registration(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["book_draft"] = {
        "state": "await_type",
        "media": [],
        "details": {},
    }

    await update.message.reply_text(
        "✨ می‌خوای کتابت رو چطور ثبت کنی؟\n\n"
        "🎁 برای اهدای رایگان\n"
        "🛍️ برای فروش",
        reply_markup=TYPE_KEYBOARD
    )


async def ask_for_method(update: Update, context: ContextTypes.DEFAULT_TYPE):
    draft = context.user_data["book_draft"]
    draft["state"] = "await_method"

    await update.message.reply_text(
        "📝 روش ثبت اطلاعات کتاب رو انتخاب کن:\n\n"
        "ثبت یک‌جا: همه اطلاعات رو در یک پیام می‌فرستی.\n"
        "ثبت مرحله‌به‌مرحله: هر اطلاعات رو جداگانه وارد می‌کنی.",
        reply_markup=METHOD_KEYBOARD
    )


async def begin_step_registration(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    draft = context.user_data["book_draft"]
    draft["state"] = "await_step"
    draft["steps"] = get_steps(draft["listing_type"])
    draft["step_index"] = 0

    first_field = draft["steps"][0]

    await update.message.reply_text(
        "✍️ ثبت مرحله‌به‌مرحله شروع شد.\n\n"
        + step_prompt(first_field),
        reply_markup=ReplyKeyboardMarkup(
            [[KeyboardButton("❌ لغو ثبت")]],
            resize_keyboard=True
        )
    )


async def move_to_next_step(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    draft = context.user_data["book_draft"]
    draft["step_index"] += 1

    if draft["step_index"] >= len(draft["steps"]):
        await begin_media_step(update, context)
        return

    field = draft["steps"][draft["step_index"]]

    await update.message.reply_text(step_prompt(field))


async def begin_media_step(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    draft = context.user_data["book_draft"]
    draft["state"] = "await_media"

    await update.message.reply_text(
        "📸 حالا نوبت عکس و ویدئوئه!\n\n"
        "لطفاً حداقل دو عکس از کتاب ارسال کن "
        "و حتماً یک ویدئومسیج (ویدئوی گرد تلگرام) هم بفرست.\n\n"
        "🎥 ارسال ویدئوی کوتاه معمولی اختیاریه.\n\n"
        "وقتی حداقل دو عکس و یک ویدئومسیج فرستادی، "
        "روی «پایان و ثبت کتاب» بزن.",
        reply_markup=FINISH_KEYBOARD
    )


async def save_book(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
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
            f"📸 تعداد عکس‌های دریافت‌شده: {photo_count}\n"
            f"🎥 تعداد ویدئومسیج‌های دریافت‌شده: {note_count}"
        )
        return

    user = update.effective_user
    details = draft["details"]
    pool = context.application.bot_data.get("db_pool")

    if not pool:
        await update.message.reply_text(
            "❌ ارتباط با پایگاه داده برقرار نیست. لطفاً بعداً تلاش کن."
        )
        return

    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO users (telegram_id, first_name, last_name)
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
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'pending')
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
                        INSERT INTO book_media (book_id, file_id, media_type)
                        VALUES ($1, $2, $3)
                        """,
                        book_id,
                        item["file_id"],
                        item["type"],
                    )

                    if item["type"] == "photo":
                        await conn.execute(
                            """
                            INSERT INTO book_photos (book_id, file_id)
                            VALUES ($1, $2)
                            """,
                            book_id,
                            item["file_id"],
                        )

        context.user_data.pop("book_draft", None)

        keyboard = ReplyKeyboardMarkup(
            MAIN_MENU,
            resize_keyboard=True
        )

        await update.message.reply_text(
            "🎉 کتابت با موفقیت ثبت شد!\n\n"
            f"🔖 کد ثبت: {book_id}\n"
            "⏳ وضعیت: در انتظار تأیید مدیر\n\n"
            "بعد از بررسی و تأیید، برای مراحل بعدی اطلاع‌رسانی می‌شه.",
            reply_markup=keyboard
        )

        logger.info(
            f"کتاب {book_id} توسط کاربر {user.id} ثبت شد."
        )

    except Exception:
        logger.exception("خطا هنگام ذخیره کتاب")
        await update.message.reply_text(
            "❌ هنگام ذخیره کتاب مشکلی پیش اومد. "
            "اطلاعات ثبت نشد؛ لطفاً دوباره تلاش کن."
        )


async def on_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
) -> None:
    if not update.message or not update.message.text:
        return

    text = update.message.text.strip()
    draft = context.user_data.get("book_draft")

    logger.info(
        f"پیام از {update.effective_user.id}: {text!r}"
    )

    if text == "❌ لغو ثبت":
        context.user_data.pop("book_draft", None)

        await update.message.reply_text(
            "ثبت کتاب لغو شد. 🌷",
            reply_markup=ReplyKeyboardMarkup(
                MAIN_MENU,
                resize_keyboard=True
            )
        )
        return

    if text == "✨ ثبت کتاب برای اهدا یا فروش":
        await begin_registration(update, context)
        return

    if draft:
        state = draft["state"]

        if state == "await_type":
            if text == "🎁 اهدای رایگان":
                draft["listing_type"] = "donation"
                draft["details"]["price"] = 0
                await ask_for_method(update, context)
                return

            if text == "🛍️ فروش کتاب":
                draft["listing_type"] = "sale"
                await ask_for_method(update, context)
                return

            await update.message.reply_text(
                "لطفاً یکی از گزینه‌های اهدای رایگان یا فروش رو انتخاب کن."
            )
            return

        if state == "await_method":
            if text == "📝 ثبت یک‌جای اطلاعات":
                draft["state"] = "await_all"

                price_instruction = (
                    "قیمت فروش: مبلغ به تومان"
                    if draft["listing_type"] == "sale"
                    else "قیمت: برای اهدای رایگان نیازی به وارد کردن مبلغ نیست."
                )

                await update.message.reply_text(
                    "📝 اطلاعات کتاب رو در یک پیام و با این قالب بفرست:\n\n"
                    "نام کتاب: ...\n"
                    "موضوع: ...\n"
                    "ناشر: ...\n"
                    "سال چاپ: ...\n"
                    "وضعیت کتاب: ...\n"
                    f"{price_instruction}\n"
                    "توضیحات: ...\n\n"
                    "برای فروش، وارد کردن قیمت الزامی است."
                )
                return

            if text == "✍️ ثبت مرحله‌به‌مرحله":
                await begin_step_registration(update, context)
                return

            await update.message.reply_text(
                "لطفاً یکی از دو روش ثبت رو انتخاب کن."
            )
            return

        if state == "await_all":
            details, missing, error = parse_all_details(
                text,
                draft["listing_type"]
            )

            if error == "missing":
                await update.message.reply_text(
                    "⚠️ این اطلاعات وارد نشده:\n"
                    + "\n".join(f"• {item}" for item in missing)
                    + "\n\nلطفاً اطلاعات رو با قالب نمونه دوباره بفرست."
                )
                return

            if error == "year":
                await update.message.reply_text(
                    "⚠️ سال چاپ معتبر نیست. لطفاً سال رو به‌صورت عددی وارد کن."
                )
                return

            if error == "price":
                await update.message.reply_text(
                    "⚠️ قیمت فروش باید یک عدد معتبر و بیشتر از صفر باشه."
                )
                return

            draft["details"] = details
            await begin_media_step(update, context)
            return

        if state == "await_step":
            field = draft["steps"][draft["step_index"]]
            value = text.strip()

            if field == "publication_year":
                number = normalize_year(value)

                if number is None:
                    await update.message.reply_text(
                        "⚠️ سال چاپ معتبر نیست. لطفاً سال رو به‌صورت عددی وارد کن."
                    )
                    return

                value = number

            elif field == "price":
                number = parse_number(value)

                if number is None or number <= 0:
                    await update.message.reply_text(
                        "⚠️ قیمت فروش باید عددی و بیشتر از صفر باشه."
                    )
                    return

                value = number

            elif field == "description" and value in ("-", "ـ"):
                value = ""

            draft["details"][field] = value

            if field == "price":
                draft["details"]["price"] = value

            await move_to_next_step(update, context)
            return

        if state == "await_media":
            if text == "✅ پایان و ثبت کتاب":
                await save_book(update, context)
                return

            await update.message.reply_text(
                "📸 لطفاً عکس‌ها و ویدئومسیج کتاب رو ارسال کن.\n"
                "برای پایان، روی «پایان و ثبت کتاب» بزن."
            )
            return

    responses = {
        "🎁 دیوار مهربانی | اهدای رایگان کتاب":
            "🎁 به دیوار مهربانی خوش اومدی!\nاینجا فقط کتاب‌های رایگان برای اهدا نمایش داده می‌شن.",
        "🛍️ بازار کتاب | خرید و فروش":
            "🛍️ به بازار کتاب خوش اومدی!\nاینجا می‌تونی کتاب‌های قابل خرید و فروش رو ببینی.",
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


async def on_media(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
) -> None:
    message = update.message
    draft = context.user_data.get("book_draft")

    if not message or not draft or draft.get("state") != "await_media":
        return

    media_item = None

    if message.photo:
        media_item = {
            "file_id": message.photo[-1].file_id,
            "type": "photo",
        }

    elif message.video_note:
        media_item = {
            "file_id": message.video_note.file_id,
            "type": "video_note",
        }

    elif message.video:
        media_item = {
            "file_id": message.video.file_id,
            "type": "video",
        }

    if not media_item:
        return

    draft["media"].append(media_item)

    photo_count = sum(
        1 for item in draft["media"] if item["type"] == "photo"
    )

    note_count = sum(
        1 for item in draft["media"] if item["type"] == "video_note"
    )

    video_count = sum(
        1 for item in draft["media"] if item["type"] == "video"
    )

    await message.reply_text(
        "✅ دریافت شد!\n\n"
        f"📸 عکس‌ها: {photo_count} از حداقل ۲\n"
        f"🎥 ویدئومسیج‌ها: {note_count} از حداقل ۱\n"
        f"🎬 ویدئوهای معمولی: {video_count} (اختیاری)\n\n"
        "بعد از ارسال حداقل دو عکس و یک ویدئومسیج، "
        "می‌تونی روی «پایان و ثبت کتاب» بزنی.",
        reply_markup=FINISH_KEYBOARD
    )


async def on_error(
    update: object,
    context: ContextTypes.DEFAULT_TYPE
) -> None:
    logger.error(
        f"خطا در پردازش آپدیت: {context.error}",
        exc_info=context.error
                )
                

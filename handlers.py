from __future__ import annotations

from typing import Any, Optional
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton, InputMediaPhoto
from telegram.ext import ContextTypes
from telegram.error import TelegramError
from logger import logger

CHANNEL_ID = "@bookloop_k"
ADMIN_ID = 8509009997
MAIN_MENU = [
    ["🎁 دیوار مهربانی | اهدای رایگان کتاب"],
    ["🛍️ بازار کتاب | خرید و فروش"],
    ["✨ ثبت کتاب برای اهدا یا فروش"],
    ["📚 کتاب‌های من"], ["👤 پروفایل من"], ["💌 پشتیبانی"],
]
MAIN_KEYBOARD = ReplyKeyboardMarkup(MAIN_MENU, resize_keyboard=True)
CANCEL_KEYBOARD = ReplyKeyboardMarkup([["❌ لغو"]], resize_keyboard=True)
TYPE_KEYBOARD = ReplyKeyboardMarkup([["🎁 اهدای رایگان"], ["🛍️ فروش کتاب"], ["❌ لغو"]], resize_keyboard=True)
METHOD_KEYBOARD = ReplyKeyboardMarkup([["📝 ثبت یک‌جای اطلاعات"], ["✍️ ثبت مرحله‌به‌مرحله"], ["❌ لغو"]], resize_keyboard=True)
FINISH_KEYBOARD = ReplyKeyboardMarkup([["✅ پایان و ثبت کتاب"], ["❌ لغو"]], resize_keyboard=True)
CHAT_KEYBOARD = ReplyKeyboardMarkup([["⛔ پایان گفت‌وگوی ناشناس"], ["🔙 منوی اصلی"]], resize_keyboard=True)
STEP_PROMPTS = {
    "title": "📚 نام کتاب رو وارد کن:", "subject": "📖 موضوع / رشته / پایه رو وارد کن:",
    "publisher": "🏢 نام ناشر رو وارد کن:", "publication_year": "📅 سال چاپ کتاب رو وارد کن:",
    "book_condition": "✨ وضعیت کتاب رو بنویس:", "price": "💰 قیمت فروش به تومان:",
    "description": "📝 توضیحات تکمیلی رو بنویس؛ اگر نداری - بفرست:",
}


def convert_digits(value: Any) -> str:
    value = str(value)
    for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹"): value = value.replace(c, str(i))
    for i, c in enumerate("٠١٢٣٤٥٦٧٨٩"): value = value.replace(c, str(i))
    return value


def parse_number(value: Any) -> Optional[int]:
    value = convert_digits(value)
    for token in (",", "٬", " ", "تومان", "تومن"): value = value.replace(token, "")
    return int(value) if value.isdigit() else None


def normalize_year(value: Any) -> Optional[int]:
    year = parse_number(value)
    if year is None: return None
    if year <= 99: year += 1400 if year <= 30 else 1300
    return year if 1000 <= year <= 2100 else None


def get_pool(context):
    return context.application.bot_data.get("db_pool")


def clear_user_states(context):
    for key in ("book_draft", "support_wait", "rejecting_book_id", "support_reply_user", "support_reply_id", "profile_state", "listing_request_state"):
        context.user_data.pop(key, None)


async def ensure_user(update, context):
    user, pool = update.effective_user, get_pool(context)
    if user and pool:
        async with pool.acquire() as conn:
            await conn.execute("""INSERT INTO users(telegram_id,first_name,last_name) VALUES($1,$2,$3)
                ON CONFLICT(telegram_id) DO UPDATE SET first_name=EXCLUDED.first_name,last_name=EXCLUDED.last_name""",
                user.id, user.first_name or "", user.last_name or "")


async def is_admin(user_id, pool):
    if user_id == ADMIN_ID: return True
    if not pool: return False
    async with pool.acquire() as conn:
        return bool(await conn.fetchval("SELECT EXISTS(SELECT 1 FROM admins WHERE telegram_id=$1)", user_id))


def get_steps(listing_type):
    steps = ["title", "subject", "publisher", "publication_year", "book_condition"]
    if listing_type == "sale": steps.append("price")
    steps.append("description")
    return steps


def parse_all_details(message, listing_type):
    aliases = {"نام کتاب":"title", "نام":"title", "عنوان":"title", "موضوع":"subject", "رشته":"subject", "پایه":"subject",
               "ناشر":"publisher", "سال چاپ":"publication_year", "وضعیت کتاب":"book_condition", "وضعیت":"book_condition",
               "قیمت":"price", "قیمت فروش":"price", "توضیحات":"description"}
    details = {}
    for line in message.replace("：", ":").splitlines():
        if ":" in line:
            label, value = line.split(":", 1)
            key = aliases.get(label.strip())
            if key: details[key] = value.strip()
    required = ["title", "subject", "publisher", "publication_year", "book_condition"] + (["price"] if listing_type == "sale" else [])
    missing = [k for k in required if not details.get(k)]
    if missing: return None, missing, "missing"
    year = normalize_year(details["publication_year"])
    if year is None: return None, [], "year"
    price = parse_number(details.get("price", "0")) if listing_type == "sale" else 0
    if listing_type == "sale" and (price is None or price <= 0): return None, [], "price"
    desc = details.get("description", "").strip()
    details.update(publication_year=year, price=price or 0, description="" if desc in ("-", "ـ") else desc)
    return details, [], None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message: return
    clear_user_states(context)
    await ensure_user(update, context)
    if context.args and context.args[0].startswith("contact_"):
        raw = context.args[0][8:]
        if raw.isdigit():
            await begin_anonymous_chat(update, context, int(raw)); return
    await update.message.reply_text("🌼 به ربات BookLoop خوش اومدی!\n\nاینجا می‌تونی کتاب‌هات رو رایگان اهدا کنی یا کتاب بخری و بفروشی.", reply_markup=MAIN_KEYBOARD)


async def begin_registration(update, context):
    context.user_data["book_draft"] = {"state":"await_type", "details":{}, "media":[]}
    await update.message.reply_text("✨ می‌خوای کتابت رو چطور ثبت کنی؟", reply_markup=TYPE_KEYBOARD)


async def begin_step_registration(update, context):
    draft = context.user_data["book_draft"]
    draft.update(state="await_step", steps=get_steps(draft["listing_type"]), step_index=0)
    await update.message.reply_text("✍️ ثبت مرحله‌به‌مرحله شروع شد.\n\n" + STEP_PROMPTS[draft["steps"][0]], reply_markup=CANCEL_KEYBOARD)


async def begin_media_step(update, context):
    context.user_data["book_draft"]["state"] = "await_media"
    await update.message.reply_text("📸 رسانه‌های کتاب رو بفرست:\n• حداقل ۲ عکس\n• حداقل ۱ ویدئومسیج گرد\n• ویدئوی معمولی اختیاری\n\nبعد از تکمیل، پایان و ثبت کتاب رو بزن.", reply_markup=FINISH_KEYBOARD)


async def notify_admins(context, book_id):
    pool = get_pool(context)
    book = await load_book(pool, book_id)
    if not book: return
    text = format_book(book, include_status=True)
    keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("✅ تأیید و انتشار", callback_data=f"approve:{book_id}"),
                                      InlineKeyboardButton("❌ رد آگهی", callback_data=f"reject:{book_id}")]])
    media = await load_media(pool, book_id)
    sent = False
    for item in media:
        if item["media_type"] == "photo":
            await context.bot.send_photo(ADMIN_ID, item["file_id"], caption=text[:1024] if not sent else None,
                                         reply_markup=keyboard if not sent else None)
            sent = True
        elif item["media_type"] == "video":
            await context.bot.send_video(ADMIN_ID, item["file_id"], caption=text[:1024] if not sent else None,
                                         reply_markup=keyboard if not sent else None)
            sent = True
        elif item["media_type"] == "video_note":
            await context.bot.send_video_note(ADMIN_ID, item["file_id"])
    if not sent:
        await context.bot.send_message(ADMIN_ID, text, reply_markup=keyboard)


async def load_book(pool, book_id):
    async with pool.acquire() as conn:
        return await conn.fetchrow("SELECT b.*,u.first_name AS owner_first,u.last_name AS owner_last FROM books b LEFT JOIN users u ON u.telegram_id=b.user_id WHERE b.book_id=$1", book_id)


async def load_media(pool, book_id):
    async with pool.acquire() as conn:
        return await conn.fetch("SELECT file_id,media_type FROM book_media WHERE book_id=$1 ORDER BY media_id", book_id)


def format_book(book, include_status=False):
    kind = "🎁 اهدایی | رایگان" if book["listing_type"] == "donation" else f"🛍️ فروشی | {book['price']:,} تومان"
    text = f"📚 {book['title']}\n{kind}\n📖 موضوع: {book['subject'] or '—'}\n🏢 ناشر: {book['publisher'] or '—'}\n📅 سال چاپ: {book['publication_year'] or '—'}\n✨ وضعیت: {book['book_condition'] or '—'}"
    if book["description"]: text += f"\n📝 توضیحات: {book['description']}"
    if include_status: text += f"\n\n⏳ وضعیت آگهی: {book['status']}\n🔖 کد: {book['book_id']}"
    return text


async def save_book(update, context):
    draft = context.user_data.get("book_draft")
    if not draft:
        await update.message.reply_text("ثبت کتاب فعالی وجود نداره.", reply_markup=MAIN_KEYBOARD); return
    media = draft.get("media", [])
    photos = sum(x["type"] == "photo" for x in media)
    notes = sum(x["type"] == "video_note" for x in media)
    if photos < 2 or notes < 1:
        await update.message.reply_text(f"⚠️ موارد ضروری کامل نیست. عکس: {photos}/2 | ویدئومسیج: {notes}/1", reply_markup=FINISH_KEYBOARD); return
    user, pool = update.effective_user, get_pool(context)
    details = draft.get("details", {})
    if not pool or not user or not details.get("title"):
        await update.message.reply_text("اطلاعات ثبت کامل نیست یا دیتابیس در دسترس نیست."); return
    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("INSERT INTO users(telegram_id,first_name,last_name) VALUES($1,$2,$3) ON CONFLICT DO NOTHING", user.id, user.first_name or "", user.last_name or "")
                book_id = await conn.fetchval("""INSERT INTO books(user_id,listing_type,title,subject,publisher,publication_year,book_condition,price,description,status)
                    VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,'pending') RETURNING book_id""", user.id, draft["listing_type"], details["title"], details.get("subject"), details.get("publisher"), details.get("publication_year"), details.get("book_condition"), details.get("price",0), details.get("description", ""))
                for item in media:
                    await conn.execute("INSERT INTO book_media(book_id,file_id,media_type) VALUES($1,$2,$3)", book_id, item["file_id"], item["type"])
                    if item["type"] == "photo": await conn.execute("INSERT INTO book_photos(book_id,file_id) VALUES($1,$2)", book_id, item["file_id"])
        context.user_data.pop("book_draft", None)
        await update.message.reply_text(f"🎉 کتاب ثبت شد. کد: {book_id}\n⏳ در انتظار تأیید مدیر است.", reply_markup=MAIN_KEYBOARD)
        await notify_admins(context, book_id)
    except Exception:
        logger.exception("save_book failed")
        await update.message.reply_text("❌ ثبت کتاب با خطا مواجه شد؛ لطفاً بعداً دوباره تلاش کن.")


async def on_media(update, context):
    msg, user, pool = update.message, update.effective_user, get_pool(context)
    if not msg: return
    draft = context.user_data.get("book_draft")
    if draft and draft.get("state") == "await_media":
        item = None
        if msg.photo: item = {"type":"photo", "file_id":msg.photo[-1].file_id}
        elif msg.video_note: item = {"type":"video_note", "file_id":msg.video_note.file_id}
        elif msg.video: item = {"type":"video", "file_id":msg.video.file_id}
        if item:
            draft["media"].append(item)
            p = sum(x["type"]=="photo" for x in draft["media"]); n = sum(x["type"]=="video_note" for x in draft["media"])
            await msg.reply_text(f"✅ دریافت شد. عکس: {p} | ویدئومسیج: {n}", reply_markup=FINISH_KEYBOARD)
        return
    if not user or not pool: return
    chat = await get_active_chat(pool, user.id)
    if not chat: return
    partner = chat["seller_id"] if chat["buyer_id"] == user.id else chat["buyer_id"]
    try:
        if msg.photo:
            async with pool.acquire() as conn:
                allowed = await conn.fetchval("UPDATE anonymous_chats SET photo_count=photo_count+1 WHERE chat_id=$1 AND status='active' AND photo_count<2 RETURNING photo_count", chat["chat_id"])
            if not allowed: await msg.reply_text("⛔ سقف ۲ عکس در این گفت‌وگو تکمیل شده.", reply_markup=CHAT_KEYBOARD); return
            await context.bot.send_photo(partner, msg.photo[-1].file_id, caption="📷 پیام تصویری ناشناس")
        elif msg.video_note:
            async with pool.acquire() as conn:
                allowed = await conn.fetchval("UPDATE anonymous_chats SET video_note_count=video_note_count+1 WHERE chat_id=$1 AND status='active' AND video_note_count<1 RETURNING video_note_count", chat["chat_id"])
            if not allowed: await msg.reply_text("⛔ سقف یک ویدئومسیج تکمیل شده.", reply_markup=CHAT_KEYBOARD); return
            await context.bot.send_video_note(partner, msg.video_note.file_id)
        else:
            await msg.reply_text("در گفت‌وگوی ناشناس فقط عکس و ویدئومسیج گرد مجاز است.", reply_markup=CHAT_KEYBOARD); return
        await msg.reply_text("✅ رسانه به‌صورت ناشناس ارسال شد.", reply_markup=CHAT_KEYBOARD)
    except TelegramError:
        logger.exception("anonymous media delivery failed")
        await msg.reply_text("ارسال انجام نشد؛ ممکن است طرف مقابل ربات را مسدود کرده باشد.")


async def get_active_chat(pool, user_id):
    async with pool.acquire() as conn:
        return await conn.fetchrow("SELECT * FROM anonymous_chats WHERE status='active' AND (buyer_id=$1 OR seller_id=$1) ORDER BY created_at DESC LIMIT 1", user_id)


async def begin_anonymous_chat(update, context, book_id):
    pool, user = get_pool(context), update.effective_user
    if not pool or not user: return
    book = await load_book(pool, book_id)
    if not book or book["status"] != "approved":
        await update.message.reply_text("این آگهی در دسترس نیست.", reply_markup=MAIN_KEYBOARD); return
    if book["user_id"] == user.id:
        await update.message.reply_text("این آگهی متعلق به خودته.", reply_markup=MAIN_KEYBOARD); return
    active = await get_active_chat(pool, user.id)
    if active:
        await update.message.reply_text("اول گفت‌وگوی ناشناس فعلی رو ببند.", reply_markup=CHAT_KEYBOARD); return
    async with pool.acquire() as conn:
        chat_id = await conn.fetchval("INSERT INTO anonymous_chats(book_id,buyer_id,seller_id) VALUES($1,$2,$3) RETURNING chat_id", book_id, user.id, book["user_id"])
    await update.message.reply_text("💌 گفت‌وگوی ناشناس شروع شد. پیام‌ها بدون نمایش اطلاعات شخصی منتقل می‌شن.", reply_markup=CHAT_KEYBOARD)
    await context.bot.send_message(book["user_id"], f"💌 یک نفر از طریق آگهی کتاب شماره {book_id} گفت‌وگوی ناشناس رو شروع کرده. برای پاسخ، همین‌جا پیام بده.", reply_markup=CHAT_KEYBOARD)


async def close_chat(update, context):
    pool, user = get_pool(context), update.effective_user
    if not pool or not user: return
    chat = await get_active_chat(pool, user.id)
    if not chat: return
    partner = chat["seller_id"] if chat["buyer_id"] == user.id else chat["buyer_id"]
    async with pool.acquire() as conn:
        await conn.execute("UPDATE anonymous_chats SET status='closed',closed_at=NOW() WHERE chat_id=$1", chat["chat_id"])
    await update.message.reply_text("گفت‌وگو بسته شد.", reply_markup=MAIN_KEYBOARD)
    await context.bot.send_message(partner, "گفت‌وگوی ناشناس توسط طرف مقابل بسته شد.", reply_markup=MAIN_KEYBOARD)


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text: return
    msg, text, user, pool = update.message, update.message.text.strip(), update.effective_user, get_pool(context)
    await ensure_user(update, context)
    if text == "❌ لغو":
        clear_user_states(context); await msg.reply_text("عملیات لغو شد.", reply_markup=MAIN_KEYBOARD); return
    if text == "⛔ پایان گفت‌وگوی ناشناس": await close_chat(update, context); return
    if text in ("🔙 منوی اصلی", "🔙 بازگشت به منوی اصلی"):
        clear_user_states(context); await msg.reply_text("منوی اصلی:", reply_markup=MAIN_KEYBOARD); return
    if context.user_data.get("rejecting_book_id"):
        if not await is_admin(user.id, pool): return
        book_id = context.user_data.pop("rejecting_book_id")
        await reject_book(update, context, book_id, text); return
    if context.user_data.get("support_reply_user"):
        if not await is_admin(user.id, pool):
            context.user_data.pop("support_reply_user", None)
            context.user_data.pop("support_reply_id", None)
            await msg.reply_text("دسترسی ندارید.")
            return
        target = context.user_data.pop("support_reply_user")
        support_id = context.user_data.pop("support_reply_id", None)
        try:
            await context.bot.send_message(target, "💌 پاسخ پشتیبانی:\n" + text)
            if support_id:
                async with pool.acquire() as conn:
                    await conn.execute("UPDATE support_messages SET answered=TRUE WHERE support_id=$1", support_id)
            await msg.reply_text("پاسخ برای کاربر ارسال شد.")
        except TelegramError:
            await msg.reply_text("ارسال پاسخ انجام نشد.")
        return
    if context.user_data.get("support_wait"):
        context.user_data.pop("support_wait", None)
        async with pool.acquire() as conn:
            sid = await conn.fetchval("INSERT INTO support_messages(user_id,message) VALUES($1,$2) RETURNING support_id", user.id, text)
        await context.bot.send_message(ADMIN_ID, f"💌 پیام پشتیبانی #{sid}\nکاربر: {user.id}\n\n{text}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("پاسخ", callback_data=f"supportreply:{sid}")]]))
        await msg.reply_text("پیامت برای پشتیبانی ارسال شد.", reply_markup=MAIN_KEYBOARD); return
    draft = context.user_data.get("book_draft")
    if draft:
        state = draft.get("state")
        if state == "await_type":
            if text == "🎁 اهدای رایگان": draft["listing_type"] = "donation"
            elif text == "🛍️ فروش کتاب": draft["listing_type"] = "sale"
            else: await msg.reply_text("یکی از گزینه‌ها رو انتخاب کن.", reply_markup=TYPE_KEYBOARD); return
            draft["state"] = "await_method"
            await msg.reply_text("روش ثبت اطلاعات رو انتخاب کن:", reply_markup=METHOD_KEYBOARD); return
        if state == "await_method":
            if text == "📝 ثبت یک‌جای اطلاعات":
                draft["state"] = "await_all"
                sample = "نام کتاب: ...\nموضوع: ...\nناشر: ...\nسال چاپ: ...\nوضعیت کتاب: ...\nتوضیحات: ..."
                if draft["listing_type"] == "sale": sample += "\nقیمت فروش: ..."
                await msg.reply_text("مشخصات رو با این قالب در یک پیام بفرست:\n\n" + sample, reply_markup=CANCEL_KEYBOARD); return
            if text == "✍️ ثبت مرحله‌به‌مرحله": await begin_step_registration(update, context); return
            await msg.reply_text("یکی از روش‌ها رو انتخاب کن.", reply_markup=METHOD_KEYBOARD); return
        if state == "await_all":
            details, missing, error = parse_all_details(text, draft["listing_type"])
            if error == "missing": await msg.reply_text("این موارد جا افتاده: " + ", ".join(missing)); return
            if error == "year": await msg.reply_text("سال چاپ معتبر نیست؛ دوباره بفرست."); return
            if error == "price": await msg.reply_text("قیمت باید عددی و بیشتر از صفر باشه."); return
            draft["details"] = details; await begin_media_step(update, context); return
        if state == "await_step":
            key = draft["steps"][draft["step_index"]]
            if key == "publication_year":
                val = normalize_year(text)
                if val is None: await msg.reply_text("سال چاپ معتبر نیست."); return
            elif key == "price":
                val = parse_number(text)
                if val is None or val <= 0: await msg.reply_text("قیمت باید عددی و بیشتر از صفر باشه."); return
            elif key == "description": val = "" if text in ("-", "ـ") else text
            else: val = text
            draft["details"][key] = val
            draft["step_index"] += 1
            if draft["step_index"] >= len(draft["steps"]): await begin_media_step(update, context)
            else: await msg.reply_text(STEP_PROMPTS[draft["steps"][draft["step_index"]]], reply_markup=CANCEL_KEYBOARD)
            return
    active = await get_active_chat(pool, user.id) if pool and user else None
    if active:
        partner = active["seller_id"] if active["buyer_id"] == user.id else active["buyer_id"]
        try:
            await context.bot.send_message(partner, "💬 پیام ناشناس:\n" + text)
            await msg.reply_text("✅ پیام ناشناس ارسال شد.", reply_markup=CHAT_KEYBOARD)
        except TelegramError: await msg.reply_text("ارسال پیام ممکن نشد.")
        return
    if text == "✨ ثبت کتاب برای اهدا یا فروش": await begin_registration(update, context); return
    if text == "📚 کتاب‌های من": await show_my_books(update, context); return
    if text == "🎁 دیوار مهربانی | اهدای رایگان کتاب": await show_market(update, context, "donation"); return
    if text == "🛍️ بازار کتاب | خرید و فروش": await show_market(update, context, "sale"); return
    if text == "💌 پشتیبانی":
        context.user_data["support_wait"] = True; await msg.reply_text("پیامت رو بنویس تا به پشتیبانی ارسال کنم.", reply_markup=CANCEL_KEYBOARD); return
    if text == "👤 پروفایل من":
        await msg.reply_text("برای حفظ حریم خصوصی، اطلاعات تماس و نشانی در کانال منتشر نمی‌شه. برای ویرایش پروفایل فعلاً از پشتیبانی پیام بده.", reply_markup=MAIN_KEYBOARD); return
    await msg.reply_text("از منوی اصلی یکی از بخش‌ها رو انتخاب کن.", reply_markup=MAIN_KEYBOARD)


async def show_my_books(update, context):
    pool, user = get_pool(context), update.effective_user
    if not pool or not user: return
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT book_id,listing_type,title,status FROM books WHERE user_id=$1 ORDER BY created_at DESC LIMIT 30", user.id)
    if not rows: await update.message.reply_text("هنوز کتابی ثبت نکردی.", reply_markup=MAIN_KEYBOARD); return
    counts = {s: sum(r["status"] == s for r in rows) for s in ("pending", "approved", "rejected")}
    lines = [f"📚 کتاب‌های من\nدر انتظار: {counts['pending']} | تأییدشده: {counts['approved']} | ردشده: {counts['rejected']}"]
    for r in rows: lines.append(f"\n🔖 {r['book_id']} | {r['title']} | {'اهدا' if r['listing_type']=='donation' else 'فروش'} | {r['status']}")
    await update.message.reply_text("\n".join(lines), reply_markup=MAIN_KEYBOARD)


async def show_market(update, context, kind):
    pool = get_pool(context)
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM books WHERE status='approved' AND listing_type=$1 ORDER BY created_at DESC LIMIT 15", kind)
    if not rows: await update.message.reply_text("فعلاً کتابی در این بخش ثبت نشده.", reply_markup=MAIN_KEYBOARD); return
    for book in rows:
        username = (await context.bot.get_me()).username
        url = f"https://t.me/{username}?start=contact_{book['book_id']}"
        await update.message.reply_text(format_book(book), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💌 ارتباط ناشناس با صاحب کتاب", url=url)]]))


async def admin_decision(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user, pool = update.effective_user, get_pool(context)
    if not await is_admin(user.id, pool): await query.answer("دسترسی ندارید.", show_alert=True); return
    action, raw_id = query.data.split(":", 1); book_id = int(raw_id)
    book = await load_book(pool, book_id)
    if not book: await query.edit_message_caption(caption="آگهی پیدا نشد."); return
    if book["status"] != "pending": await query.answer("این آگهی قبلاً بررسی شده.", show_alert=True); return
    if action == "reject":
        context.user_data["rejecting_book_id"] = book_id
        await query.message.reply_text(f"دلیل رد آگهی شماره {book_id} رو ارسال کن:")
        return
    async with pool.acquire() as conn:
        await conn.execute("UPDATE books SET status='approved' WHERE book_id=$1 AND status='pending'", book_id)
    await publish_book(context, book_id)
    await context.bot.send_message(book["user_id"], f"✅ آگهی کتاب «{book['title']}» تأیید و در کانال منتشر شد.")
    try: await query.edit_message_reply_markup(reply_markup=None)
    except TelegramError: pass
    await query.message.reply_text(f"آگهی {book_id} تأیید و منتشر شد.")


async def reject_book(update, context, book_id, reason):
    pool = get_pool(context); book = await load_book(pool, book_id)
    if not book: await update.message.reply_text("آگهی پیدا نشد."); return
    async with pool.acquire() as conn:
        await conn.execute("UPDATE books SET status='rejected',rejection_reason=$2 WHERE book_id=$1 AND status='pending'", book_id, reason)
    await context.bot.send_message(book["user_id"], f"❌ آگهی «{book['title']}» تأیید نشد.\nدلیل: {reason}")
    await update.message.reply_text("رد آگهی ثبت شد.", reply_markup=MAIN_KEYBOARD)


async def publish_book(context, book_id):
    pool = get_pool(context); book = await load_book(pool, book_id); media = await load_media(pool, book_id)
    if not book: return
    caption = format_book(book)
    photo_ids = [m["file_id"] for m in media if m["media_type"] == "photo"]
    sent_ids = []
    if photo_ids:
        for start in range(0, len(photo_ids), 10):
            chunk = photo_ids[start:start+10]
            if len(chunk) == 1:
                sent = await context.bot.send_photo(CHANNEL_ID, chunk[0], caption=caption if not sent_ids else None,
                    reply_markup=contact_markup(context, book_id) if not sent_ids else None)
                sent_ids.append(sent.message_id)
            else:
                group = [InputMediaPhoto(fid, caption=caption if i == 0 and not sent_ids else None) for i, fid in enumerate(chunk)]
                sent = await context.bot.send_media_group(CHANNEL_ID, group)
                sent_ids.extend(x.message_id for x in sent)
                if not sent_ids[:-len(sent)]:
                    # دکمه تماس در پیام جداگانه زیر آلبوم قرار می‌گیرد.
                    pass
    else:
        sent = await context.bot.send_message(CHANNEL_ID, caption, reply_markup=contact_markup(context, book_id)); sent_ids.append(sent.message_id)
    for item in media:
        if item["media_type"] == "video":
            sent = await context.bot.send_video(CHANNEL_ID, item["file_id"], caption="ویدئوی معرفی کتاب")
            sent_ids.append(sent.message_id)
        elif item["media_type"] == "video_note":
            sent = await context.bot.send_video_note(CHANNEL_ID, item["file_id"]); sent_ids.append(sent.message_id)
    # پیام مستقل با دکمه تماس؛ اطلاعات صاحب کتاب افشا نمی‌شود.
    button_msg = await context.bot.send_message(CHANNEL_ID, "برای پرسش درباره این کتاب:", reply_markup=contact_markup(context, book_id))
    sent_ids.append(button_msg.message_id)
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO book_channel_posts(book_id,chat_id,message_ids) VALUES($1,$2,$3) ON CONFLICT(book_id) DO UPDATE SET chat_id=EXCLUDED.chat_id,message_ids=EXCLUDED.message_ids", book_id, CHANNEL_ID, sent_ids)


def contact_markup(context, book_id):
    # نام کاربری ربات در زمان اجرا در cache قرار می‌گیرد.
    username = context.application.bot_data.get("bot_username")
    if not username: return None
    return InlineKeyboardMarkup([[InlineKeyboardButton("💌 ارتباط ناشناس با صاحب کتاب", url=f"https://t.me/{username}?start=contact_{book_id}")]])


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    pool, user = get_pool(context), update.effective_user
    if not await is_admin(user.id, pool): return
    action, raw = query.data.split(":", 1); value = int(raw)
    if action == "delete":
        async with pool.acquire() as conn:
            await conn.execute("UPDATE books SET status='rejected' WHERE book_id=$1", value)
            row = await conn.fetchrow("SELECT message_ids,chat_id FROM book_channel_posts WHERE book_id=$1", value)
        if row:
            for mid in row["message_ids"]:
                try: await context.bot.delete_message(row["chat_id"], mid)
                except TelegramError: logger.warning("Could not delete channel message %s", mid)
        await query.edit_message_reply_markup(reply_markup=None); return
    if action == "supportreply":
        async with pool.acquire() as conn:
            row = await conn.fetchrow("SELECT support_id,user_id,message FROM support_messages WHERE support_id=$1", value)
        if row:
            context.user_data["support_reply_user"] = row["user_id"]
            context.user_data["support_reply_id"] = value
            await query.message.reply_text(f"پاسخ پیام پشتیبانی #{value} رو بنویس:")


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_states(context)
    await update.message.reply_text("عملیات لغو شد.", reply_markup=MAIN_KEYBOARD)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error("Unhandled telegram update error", exc_info=context.error)


# ---------------------------------------------------------------------------
# امکانات تکمیلی BookLoop: پروفایل خصوصی، درخواست اصلاح/حذف، مسدودسازی
# ---------------------------------------------------------------------------

PROFILE_FIELDS = [
    ("phone", "شماره تلفن"),
    ("province", "استان"),
    ("county", "شهرستان"),
    ("city", "شهر یا روستا"),
    ("address", "نشانی"),
    ("postal_code", "کد پستی"),
]
PROFILE_KEYBOARD = ReplyKeyboardMarkup(
    [["✏️ ویرایش پروفایل"], ["🔙 بازگشت به منوی اصلی"]], resize_keyboard=True
)
REQUEST_KEYBOARD = ReplyKeyboardMarkup(
    [["📝 درخواست اصلاح آگهی"], ["🗑 درخواست حذف آگهی"], ["🔙 بازگشت به منوی اصلی"]],
    resize_keyboard=True,
)


async def ensure_extra_tables(pool):
    """ساخت جدول‌های تکمیلی بدون حذف یا بازنویسی داده‌های قبلی."""
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS blocked_users (
                user_id BIGINT PRIMARY KEY,
                reason TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS user_blocks (
                blocker_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                blocked_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (blocker_id, blocked_id),
                CHECK (blocker_id <> blocked_id)
            );
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS listing_requests (
                request_id BIGSERIAL PRIMARY KEY,
                book_id BIGINT NOT NULL REFERENCES books(book_id) ON DELETE CASCADE,
                user_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                request_type TEXT NOT NULL CHECK (request_type IN ('edit', 'delete')),
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """)


async def is_user_blocked(pool, user_id):
    if not pool:
        return False
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM blocked_users WHERE user_id=$1)", user_id
        ))


async def is_blocked_between(pool, first_id, second_id):
    if not pool:
        return False
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM user_blocks WHERE "
            "(blocker_id=$1 AND blocked_id=$2) OR (blocker_id=$2 AND blocked_id=$1))",
            first_id, second_id,
        ))


async def show_profile(update, context):
    pool, user = get_pool(context), update.effective_user
    if not pool or not user:
        await update.message.reply_text("پروفایل فعلاً در دسترس نیست.", reply_markup=MAIN_KEYBOARD)
        return
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT phone,province,county,city,address,postal_code FROM users WHERE telegram_id=$1",
            user.id,
        )
    labels = [
        f"{label}: {(row[key] if row and row[key] else 'ثبت نشده')}"
        for key, label in PROFILE_FIELDS
    ]
    await update.message.reply_text(
        "👤 پروفایل خصوصی شما\n\n" + "\n".join(labels) +
        "\n\nاین اطلاعات فقط برای مدیریت حساب استفاده می‌شود و در کانال منتشر نمی‌شود.",
        reply_markup=PROFILE_KEYBOARD,
    )


async def begin_profile_edit(update, context):
    context.user_data["profile_state"] = {"index": 0}
    await update.message.reply_text(
        "برای ویرایش پروفایل، اطلاعات را به‌ترتیب وارد کن.\n"
        "هر مورد را می‌توانی با «-» خالی بگذاری.\n\n" + PROFILE_FIELDS[0][1] + ":",
        reply_markup=CANCEL_KEYBOARD,
    )


async def handle_profile_input(update, context, text):
    state = context.user_data.get("profile_state")
    if not isinstance(state, dict):
        return False
    index = state.get("index", 0)
    if index < 0 or index >= len(PROFILE_FIELDS):
        context.user_data.pop("profile_state", None)
        return False
    key, label = PROFILE_FIELDS[index]
    value = "" if text in ("-", "ـ") else text.strip()
    state.setdefault("values", {})[key] = value
    state["index"] = index + 1
    if state["index"] < len(PROFILE_FIELDS):
        await update.message.reply_text(PROFILE_FIELDS[state["index"]][1] + ":", reply_markup=CANCEL_KEYBOARD)
        return True
    pool, user = get_pool(context), update.effective_user
    values = state["values"]
    context.user_data.pop("profile_state", None)
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE users SET phone=$2,province=$3,county=$4,city=$5,address=$6,postal_code=$7
               WHERE telegram_id=$1""",
            user.id, values.get("phone", ""), values.get("province", ""),
            values.get("county", ""), values.get("city", ""),
            values.get("address", ""), values.get("postal_code", ""),
        )
    await update.message.reply_text("✅ پروفایل خصوصی به‌روزرسانی شد.", reply_markup=PROFILE_KEYBOARD)
    return True


async def begin_listing_request(update, context, request_type):
    context.user_data["listing_request_state"] = request_type
    verb = "اصلاح" if request_type == "edit" else "حذف"
    await update.message.reply_text(
        f"برای درخواست {verb}، کد آگهی و توضیح درخواستت رو در یک پیام بفرست.\n"
        f"نمونه: ۱۲۳ - لطفاً سال چاپ را اصلاح کنید",
        reply_markup=CANCEL_KEYBOARD,
    )


async def handle_listing_request(update, context, text):
    request_type = context.user_data.get("listing_request_state")
    if not request_type:
        return False
    context.user_data.pop("listing_request_state", None)
    first, separator, explanation = text.partition("-")
    book_id = parse_number(first.strip())
    if not book_id:
        await update.message.reply_text("کد آگهی معتبر نیست. درخواست را دوباره از منو شروع کن.", reply_markup=MAIN_KEYBOARD)
        return True
    pool, user = get_pool(context), update.effective_user
    book = await load_book(pool, book_id)
    if not book or book["user_id"] != user.id:
        await update.message.reply_text("این آگهی پیدا نشد یا متعلق به حساب تو نیست.", reply_markup=MAIN_KEYBOARD)
        return True
    message = explanation.strip() if separator else text.strip()
    if not message:
        message = "درخواست " + ("اصلاح" if request_type == "edit" else "حذف")
    async with pool.acquire() as conn:
        request_id = await conn.fetchval(
            "INSERT INTO listing_requests(book_id,user_id,request_type,message) VALUES($1,$2,$3,$4) RETURNING request_id",
            book_id, user.id, request_type, message,
        )
    label = "اصلاح" if request_type == "edit" else "حذف"
    await context.bot.send_message(
        ADMIN_ID,
        f"📩 درخواست {label} آگهی #{book_id}\nدرخواست شماره: {request_id}\n"
        f"شناسه داخلی کاربر: {user.id}\nعنوان کتاب: {book['title']}\n\n{message}",
    )
    await update.message.reply_text("✅ درخواستت برای مدیر ارسال شد و پس از بررسی نتیجه اطلاع داده می‌شود.", reply_markup=MAIN_KEYBOARD)
    return True


async def admin_block_user(update, context, text, unblock=False):
    user, pool = update.effective_user, get_pool(context)
    if not user or not await is_admin(user.id, pool):
        await update.message.reply_text("این دستور فقط برای مدیر فعال است.")
        return True
    parts = text.split(maxsplit=2)
    if len(parts) < 2 or not parts[1].isdigit():
        await update.message.reply_text("قالب درست: مسدودسازی 123456 یا رفع مسدودیت 123456")
        return True
    target = int(parts[1])
    if target == ADMIN_ID:
        await update.message.reply_text("امکان مسدودسازی مدیر اصلی وجود ندارد.")
        return True
    async with pool.acquire() as conn:
        if unblock:
            await conn.execute("DELETE FROM blocked_users WHERE user_id=$1", target)
            answer = "مسدودیت کاربر برداشته شد."
        else:
            reason = parts[2] if len(parts) > 2 else "مسدودسازی توسط مدیر"
            await conn.execute(
                "INSERT INTO blocked_users(user_id,reason) VALUES($1,$2) ON CONFLICT(user_id) DO UPDATE SET reason=EXCLUDED.reason",
                target, reason,
            )
            answer = "کاربر مسدود شد."
    await update.message.reply_text(answer)
    return True


# نسخه توسعه‌یافته on_message؛ سایر مسیرهای نسخه اصلی حفظ شده‌اند.
_previous_on_message = on_message


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    text = update.message.text.strip()
    user, pool = update.effective_user, get_pool(context)
    if user and pool:
        await ensure_extra_tables(pool)
        if await is_user_blocked(pool, user.id):
            await update.message.reply_text("دسترسی این حساب به ربات محدود شده است.")
            return

    if text.startswith("مسدودسازی "):
        await admin_block_user(update, context, text, unblock=False)
        return
    if text.startswith("رفع مسدودیت "):
        await admin_block_user(update, context, text.replace("رفع مسدودیت", "مسدودسازی", 1), unblock=True)
        return

    if text == "👤 پروفایل من":
        await ensure_user(update, context)
        await show_profile(update, context)
        return
    if text == "✏️ ویرایش پروفایل":
        await begin_profile_edit(update, context)
        return
    if context.user_data.get("profile_state"):
        if text == "❌ لغو":
            context.user_data.pop("profile_state", None)
            await update.message.reply_text("ویرایش پروفایل لغو شد.", reply_markup=MAIN_KEYBOARD)
            return
        if await handle_profile_input(update, context, text):
            return
    if text == "📝 درخواست اصلاح آگهی":
        await begin_listing_request(update, context, "edit")
        return
    if text == "🗑 درخواست حذف آگهی":
        await begin_listing_request(update, context, "delete")
        return
    if context.user_data.get("listing_request_state"):
        if text == "❌ لغو":
            context.user_data.pop("listing_request_state", None)
            await update.message.reply_text("درخواست لغو شد.", reply_markup=MAIN_KEYBOARD)
            return
        if await handle_listing_request(update, context, text):
            return
    if text == "📩 درخواست اصلاح یا حذف":
        await update.message.reply_text("نوع درخواست را انتخاب کن:", reply_markup=REQUEST_KEYBOARD)
        return
    # اگر کاربر در گفت‌وگوی ناشناس است، امکان مسدودکردن طرف گفتگو را هم دارد.
    if text == "⛔ مسدودسازی طرف گفتگو":
        if not user or not pool:
            return
        chat = await get_active_chat(pool, user.id)
        if not chat:
            await update.message.reply_text("گفت‌وگوی فعالی وجود ندارد.", reply_markup=MAIN_KEYBOARD)
            return
        partner = chat["seller_id"] if chat["buyer_id"] == user.id else chat["buyer_id"]
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO user_blocks(blocker_id,blocked_id) VALUES($1,$2) ON CONFLICT DO NOTHING",
                user.id, partner,
            )
            await conn.execute("UPDATE anonymous_chats SET status='closed',closed_at=NOW() WHERE chat_id=$1", chat["chat_id"])
        await update.message.reply_text("کاربر مسدود شد و گفت‌وگو بسته شد.", reply_markup=MAIN_KEYBOARD)
        try:
            await context.bot.send_message(partner, "گفت‌وگوی ناشناس بسته شد.")
        except TelegramError:
            pass
        return
    await _previous_on_message(update, context)


# شروع گفت‌وگوی ناشناس با بررسی وضعیت آگهی و مسدودسازی دوطرفه.
async def begin_anonymous_chat(update, context, book_id):
    pool, user = get_pool(context), update.effective_user
    if not pool or not user:
        return
    await ensure_extra_tables(pool)
    if await is_user_blocked(pool, user.id):
        await update.message.reply_text("دسترسی این حساب به ربات محدود شده است.", reply_markup=MAIN_KEYBOARD)
        return
    book = await load_book(pool, book_id)
    if not book or book["status"] != "approved":
        await update.message.reply_text("این آگهی در دسترس نیست.", reply_markup=MAIN_KEYBOARD)
        return
    if book["user_id"] == user.id:
        await update.message.reply_text("این آگهی متعلق به خودته.", reply_markup=MAIN_KEYBOARD)
        return
    if await is_blocked_between(pool, user.id, book["user_id"]):
        await update.message.reply_text("امکان شروع گفت‌وگو با این حساب وجود ندارد.", reply_markup=MAIN_KEYBOARD)
        return
    active = await get_active_chat(pool, user.id)
    if active:
        await update.message.reply_text("اول گفت‌وگوی ناشناس فعلی رو ببند.", reply_markup=CHAT_KEYBOARD)
        return
    async with pool.acquire() as conn:
        chat_id = await conn.fetchval(
            "INSERT INTO anonymous_chats(book_id,buyer_id,seller_id) VALUES($1,$2,$3) RETURNING chat_id",
            book_id, user.id, book["user_id"],
        )
    await update.message.reply_text(
        f"💌 گفت‌وگوی ناشناس شروع شد (گفت‌وگو #{chat_id}). پیام‌ها بدون نمایش اطلاعات شخصی منتقل می‌شن.",
        reply_markup=CHAT_KEYBOARD,
    )
    try:
        await context.bot.send_message(
            book["user_id"],
            f"💌 یک نفر از طریق آگهی کتاب شماره {book_id} گفت‌وگوی ناشناس رو شروع کرده. برای پاسخ، همین‌جا پیام بده.",
            reply_markup=CHAT_KEYBOARD,
        )
    except TelegramError:
        async with pool.acquire() as conn:
            await conn.execute("UPDATE anonymous_chats SET status='closed',closed_at=NOW() WHERE chat_id=$1", chat_id)
        await update.message.reply_text("امکان اطلاع‌رسانی به صاحب کتاب وجود نداشت؛ گفت‌وگو بسته شد.", reply_markup=MAIN_KEYBOARD)


_previous_on_media = on_media


async def on_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user, pool = update.effective_user, get_pool(context)
    if user and pool:
        await ensure_extra_tables(pool)
        if await is_user_blocked(pool, user.id):
            if update.message:
                await update.message.reply_text("دسترسی این حساب به ربات محدود شده است.")
            return
        chat = await get_active_chat(pool, user.id)
        if chat:
            partner = chat["seller_id"] if chat["buyer_id"] == user.id else chat["buyer_id"]
            if await is_blocked_between(pool, user.id, partner):
                if update.message:
                    await update.message.reply_text("این گفت‌وگو در دسترس نیست.", reply_markup=MAIN_KEYBOARD)
                return
    await _previous_on_media(update, context)


async def block_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user, pool = update.effective_user, get_pool(context)
    if not user or not await is_admin(user.id, pool):
        await update.message.reply_text("دسترسی ندارید.")
        return
    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("استفاده: /block USER_ID [reason]")
        return
    target = int(context.args[0])
    if target == ADMIN_ID:
        await update.message.reply_text("امکان مسدودسازی مدیر اصلی وجود ندارد.")
        return
    reason = " ".join(context.args[1:]) or "مسدودسازی توسط مدیر"
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO blocked_users(user_id,reason) VALUES($1,$2) ON CONFLICT(user_id) DO UPDATE SET reason=EXCLUDED.reason",
            target, reason,
        )
    await update.message.reply_text("کاربر مسدود شد.")


async def unblock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user, pool = update.effective_user, get_pool(context)
    if not user or not await is_admin(user.id, pool):
        await update.message.reply_text("دسترسی ندارید.")
        return
    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("استفاده: /unblock USER_ID")
        return
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM blocked_users WHERE user_id=$1", int(context.args[0]))
    await update.message.reply_text("مسدودیت کاربر برداشته شد.")


# اطمینان از آماده‌بودن جدول‌های تکمیلی پس از راه‌اندازی دیتابیس.
_previous_start = start


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pool = get_pool(context)
    user = update.effective_user
    if pool:
        await ensure_extra_tables(pool)
        if user and await is_user_blocked(pool, user.id):
            await update.message.reply_text("دسترسی این حساب به ربات محدود شده است.")
            return
    await _previous_start(update, context)


# به‌روزرسانی منوها و کارت‌های کتاب پس از افزودن امکانات جدید.
MAIN_MENU = MAIN_MENU + [["📩 درخواست اصلاح یا حذف"]]
MAIN_KEYBOARD = ReplyKeyboardMarkup(MAIN_MENU, resize_keyboard=True)
CHAT_KEYBOARD = ReplyKeyboardMarkup(
    [["⛔ پایان گفت‌وگوی ناشناس"], ["⛔ مسدودسازی طرف گفتگو"], ["🔙 منوی اصلی"]],
    resize_keyboard=True,
)

async def get_bot_username(context):
    cached = context.application.bot_data.get("bot_username")
    if cached:
        return cached
    me = await context.bot.get_me()
    username = me.username or ""
    context.application.bot_data["bot_username"] = username
    return username


_previous_publish_book = publish_book
async def publish_book(context, book_id):
    await get_bot_username(context)
    await _previous_publish_book(context, book_id)

async def show_my_books(update, context):
    pool, user = get_pool(context), update.effective_user
    if not pool or not user:
        return
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT book_id,listing_type,title,status FROM books WHERE user_id=$1 ORDER BY created_at DESC LIMIT 50",
            user.id,
        )
    if not rows:
        await update.message.reply_text("هنوز کتابی ثبت نکردی.", reply_markup=MAIN_KEYBOARD)
        return
    donation = sum(r["listing_type"] == "donation" for r in rows)
    sale = sum(r["listing_type"] == "sale" for r in rows)
    counts = {status: sum(r["status"] == status for r in rows) for status in ("pending", "approved", "rejected")}
    lines = [
        "📚 کتاب‌های من",
        f"🎁 اهدایی: {donation} | 🛍️ فروشی: {sale}",
        f"⏳ در انتظار: {counts['pending']} | ✅ تأییدشده: {counts['approved']} | ❌ ردشده: {counts['rejected']}",
        "\nبرای درخواست اصلاح یا حذف، از گزینه «📩 درخواست اصلاح یا حذف» استفاده کن.",
    ]
    for row in rows:
        kind = "اهدا" if row["listing_type"] == "donation" else "فروش"
        lines.append(f"\n🔖 {row['book_id']} | {row['title']} | {kind} | {row['status']}")
    await update.message.reply_text("\n".join(lines), reply_markup=MAIN_KEYBOARD)

import asyncpg

from urllib.parse import urlparse, unquote

from config import DATABASE_URL
from logger import logger

ADMIN_ID = 8509009997


async def connect_database():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL تنظیم نشده است.")

    parsed = urlparse(DATABASE_URL)
    if not parsed.hostname or not parsed.username or not parsed.path:
        raise RuntimeError("ساختار DATABASE_URL معتبر نیست.")

    pool = await asyncpg.create_pool(
        host=parsed.hostname,
        port=parsed.port or 5432,
        user=unquote(parsed.username),
        password=unquote(parsed.password or ""),
        database=unquote(parsed.path.lstrip("/")),
        ssl="require",
        min_size=1,
        max_size=5,
    )

    logger.info("اتصال به دیتابیس برقرار شد.")
    return pool


async def close_database(pool):
    if pool:
        await pool.close()
        logger.info("اتصال دیتابیس بسته شد.")


async def init_database(pool):
    """ساخت و به‌روزرسانی امن جدول‌های BookLoop بدون حذف داده‌های قبلی."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            # کاربران و اطلاعات پروفایل
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    telegram_id BIGINT PRIMARY KEY,
                    first_name TEXT,
                    last_name TEXT,
                    phone TEXT,
                    province TEXT,
                    county TEXT,
                    city TEXT,
                    address TEXT,
                    postal_code TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
            """)

            for column in (
                "first_name TEXT",
                "last_name TEXT",
                "phone TEXT",
                "province TEXT",
                "county TEXT",
                "city TEXT",
                "address TEXT",
                "postal_code TEXT",
            ):
                await conn.execute(
                    f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {column};"
                )

            # کتاب‌ها و آگهی‌ها
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS books (
                    book_id BIGSERIAL PRIMARY KEY,
                    user_id BIGINT REFERENCES users(telegram_id),
                    listing_type TEXT NOT NULL
                        CHECK (listing_type IN ('donation', 'sale')),
                    title TEXT NOT NULL,
                    subject TEXT,
                    publisher TEXT,
                    publication_year INTEGER,
                    book_condition TEXT,
                    price BIGINT DEFAULT 0,
                    description TEXT,
                    status TEXT DEFAULT 'pending'
                        CHECK (status IN ('pending', 'approved', 'rejected')),
                    rejection_reason TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
            """)

            for column in (
                "user_id BIGINT",
                "subject TEXT",
                "publisher TEXT",
                "publication_year INTEGER",
                "book_condition TEXT",
                "price BIGINT DEFAULT 0",
                "description TEXT",
                "status TEXT DEFAULT 'pending'",
                "rejection_reason TEXT",
            ):
                await conn.execute(
                    f"ALTER TABLE books ADD COLUMN IF NOT EXISTS {column};"
                )

            # رسانه‌های کتاب؛ book_media منبع اصلی و book_photos برای سازگاری قبلی
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS book_photos (
                    photo_id BIGSERIAL PRIMARY KEY,
                    book_id BIGINT REFERENCES books(book_id) ON DELETE CASCADE,
                    file_id TEXT NOT NULL
                );
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS book_media (
                    media_id BIGSERIAL PRIMARY KEY,
                    book_id BIGINT REFERENCES books(book_id) ON DELETE CASCADE,
                    file_id TEXT NOT NULL,
                    media_type TEXT NOT NULL
                        CHECK (media_type IN ('photo', 'video', 'video_note')),
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
            """)

            # مدیران
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS admins (
                    telegram_id BIGINT PRIMARY KEY
                );
            """)
            await conn.execute(
                """INSERT INTO admins (telegram_id)
                   VALUES ($1) ON CONFLICT (telegram_id) DO NOTHING;""",
                ADMIN_ID,
            )

            # پیام‌های پشتیبانی
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS support_messages (
                    support_id BIGSERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    answered BOOLEAN DEFAULT FALSE
                );
            """)
            for column in (
                "answered BOOLEAN DEFAULT FALSE",
                "created_at TIMESTAMPTZ DEFAULT NOW()",
            ):
                await conn.execute(
                    f"ALTER TABLE support_messages ADD COLUMN IF NOT EXISTS {column};"
                )

            # گفت‌وگوهای ناشناس؛ شمارنده‌ها طبق منطق فعلی handlers.py هستند.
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
            for column in (
                "book_id BIGINT",
                "buyer_id BIGINT",
                "seller_id BIGINT",
                "status TEXT NOT NULL DEFAULT 'active'",
                "photo_count INTEGER NOT NULL DEFAULT 0",
                "video_note_count INTEGER NOT NULL DEFAULT 0",
                "created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()",
                "closed_at TIMESTAMPTZ",
            ):
                await conn.execute(
                    f"ALTER TABLE anonymous_chats ADD COLUMN IF NOT EXISTS {column};"
                )

            # ثبت پیام‌های منتشرشده در کانال. chat_id باید TEXT باشد چون
            # مقدار کانال می‌تواند @bookloop_k باشد و عددی نیست.
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS book_channel_posts (
                    book_id BIGINT PRIMARY KEY
                        REFERENCES books(book_id) ON DELETE CASCADE,
                    chat_id TEXT NOT NULL,
                    message_ids BIGINT[] NOT NULL DEFAULT '{}',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
            """)
            await conn.execute("""
                ALTER TABLE book_channel_posts
                ADD COLUMN IF NOT EXISTS chat_id TEXT;
            """)
            await conn.execute("""
                ALTER TABLE book_channel_posts
                ADD COLUMN IF NOT EXISTS message_ids BIGINT[] NOT NULL DEFAULT '{}';
            """)
            await conn.execute("""
                ALTER TABLE book_channel_posts
                ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();
            """)

            # اگر نسخه قدیمی ستون chat_id را عددی ساخته باشد، داده‌هایش حفظ
            # و نوع آن به TEXT تبدیل می‌شود.
            await conn.execute("""
                DO $$
                DECLARE current_type TEXT;
                BEGIN
                    SELECT data_type INTO current_type
                    FROM information_schema.columns
                    WHERE table_schema = current_schema()
                      AND table_name = 'book_channel_posts'
                      AND column_name = 'chat_id';

                    IF current_type IS NOT NULL AND current_type <> 'text' THEN
                        ALTER TABLE book_channel_posts
                        ALTER COLUMN chat_id TYPE TEXT USING chat_id::text;
                    END IF;
                END $$;
            """)

            # ایندکس‌ها
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_books_status_type
                ON books(status, listing_type);
            """)
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_books_user
                ON books(user_id);
            """)
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_anonymous_chats_buyer_status
                ON anonymous_chats(buyer_id, status);
            """)
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_anonymous_chats_seller_status
                ON anonymous_chats(seller_id, status);
            """)

    logger.info("جداول و مهاجرت‌های دیتابیس BookLoop با موفقیت آماده شدند.")
    


import asyncpg
from urllib.parse import urlparse, unquote

from config import DATABASE_URL
from logger import logger


# شناسه مدیر اصلی ربات
ADMIN_ID = 8509009997


async def connect_database():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL تنظیم نشده است.")

    parsed = urlparse(DATABASE_URL)

    pool = await asyncpg.create_pool(
        host=parsed.hostname,
        port=parsed.port or 5432,
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        database=parsed.path.lstrip("/"),
        ssl="require",
        min_size=1,
        max_size=5,
    )

    logger.info("اتصال به دیتابیس با موفقیت برقرار شد.")

    return pool


async def close_database(pool):
    if pool:
        await pool.close()
        logger.info("اتصال دیتابیس بسته شد.")


async def init_database(pool):
    async with pool.acquire() as conn:

        # جدول کاربران
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id BIGINT PRIMARY KEY,
                first_name TEXT,
                last_name TEXT,
                phone TEXT,
                province TEXT,
                city TEXT,
                address TEXT,
                postal_code TEXT,
                created_at TIMESTAMPTZ DEFAULT NOW()
            );
        """)

        # جدول کتاب‌ها
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS books (
                book_id BIGSERIAL PRIMARY KEY,

                user_id BIGINT REFERENCES users(telegram_id),

                listing_type TEXT NOT NULL
                    CHECK (
                        listing_type IN ('donation', 'sale')
                    ),

                title TEXT NOT NULL,
                subject TEXT,
                publisher TEXT,
                publication_year INTEGER,
                book_condition TEXT,

                price BIGINT DEFAULT 0,

                description TEXT,

                status TEXT DEFAULT 'pending'
                    CHECK (
                        status IN (
                            'pending',
                            'approved',
                            'rejected'
                        )
                    ),

                rejection_reason TEXT,

                created_at TIMESTAMPTZ DEFAULT NOW()
            );
        """)

        # سازگاری با جدول کتاب‌های نسخه قبلی
        await conn.execute("""
            ALTER TABLE books
            ADD COLUMN IF NOT EXISTS rejection_reason TEXT;
        """)

        # جدول عکس‌های کتاب
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS book_photos (
                photo_id BIGSERIAL PRIMARY KEY,

                book_id BIGINT REFERENCES books(book_id)
                    ON DELETE CASCADE,

                file_id TEXT NOT NULL
            );
        """)

        # جدول رسانه‌های کتاب
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS book_media (
                media_id BIGSERIAL PRIMARY KEY,

                book_id BIGINT REFERENCES books(book_id)
                    ON DELETE CASCADE,

                file_id TEXT NOT NULL,

                media_type TEXT NOT NULL
                    CHECK (
                        media_type IN (
                            'photo',
                            'video',
                            'video_note'
                        )
                    ),

                created_at TIMESTAMPTZ DEFAULT NOW()
            );
        """)

        # جدول مدیران
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS admins (
                telegram_id BIGINT PRIMARY KEY
            );
        """)

        # ثبت مدیر اصلی بدون ایجاد رکورد تکراری
        await conn.execute("""
            INSERT INTO admins (telegram_id)
            VALUES ($1)
            ON CONFLICT (telegram_id) DO NOTHING;
        """, ADMIN_ID)

    logger.info("جداول دیتابیس BookBridge آماده شدند.")
    logger.info("مدیر اصلی با موفقیت ثبت شد.")
    

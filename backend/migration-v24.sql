-- ChehreSaz v24: پاکت هدیه‌ی خوش‌آمد + توکن تازه‌سازی + عکس پوش.
-- افزایشی و بی‌خطر: فقط ستون‌های nullable تازه (ADD COLUMN)؛ هیچ
-- جدول/ستون موجودی دست نمی‌خورد و هیچ ردیفی بازنویسی نمی‌شود.
-- کلیدهای تازه‌ی app_settings (retention_* / welcome_packet_* /
-- promo_items_json) ردیف تنظیمات‌اند و DDL نمی‌خواهند — نبودنشان
-- یعنی پیش‌فرض امن در کد (حذف پولی خاموش، حذف رایگان روشن با
-- ۶ ساعت مثل امروز، پاکت هدیه خاموش و بدون سکه).
-- اجرا روی سرور (MySQL) پیش از استقرار نسخه‌ی ۲۴؛ روی SQLite تست‌ها
-- create_all جدول‌ها را می‌سازد و این فایل اجرا نمی‌شود.

ALTER TABLE app_users ADD COLUMN welcome_packet_eligible TINYINT(1) NULL DEFAULT 0;
ALTER TABLE app_users ADD COLUMN welcome_packet_claimed_at DATETIME NULL;
ALTER TABLE app_users ADD COLUMN refresh_token_hash VARCHAR(128) NULL;
ALTER TABLE app_users ADD COLUMN refresh_token_expires_at DATETIME NULL;

ALTER TABLE app_notification_sends ADD COLUMN image_url VARCHAR(500) NULL;

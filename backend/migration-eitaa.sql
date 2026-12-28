-- ChehreSaz: برنامک ایتا (ورود با Init Data + نشان خرید برنامک).
-- افزایشی و بی‌خطر: دو ستون nullable تازه؛ هیچ ردیفی دست نمی‌خورد و
-- همه‌ی ردیف‌های موجود NULL می‌گیرند (کاربر غیرایتایی / خرید جریان
-- موجود). هیچ DELETE یا DROPای در این مهاجرت نیست.
-- اجرا روی سرور (MySQL) پیش از استقرار، در پنجره‌ی drain-safe؛ روی
-- SQLite تست‌ها create_all جدول‌ها را می‌سازد و این فایل اجرا نمی‌شود.

ALTER TABLE app_users ADD COLUMN eitaa_user_id VARCHAR(64) NULL;
ALTER TABLE app_users ADD UNIQUE KEY uq_app_users_eitaa_user_id (eitaa_user_id);

-- ChehreSaz v25: تازه‌شدن نسخه/منبع کنار آخرین فعالیت + عکس سفارشی چندعکسی.
-- افزایشی و بی‌خطر: فقط ستون‌های nullable تازه (ADD COLUMN)؛ هیچ
-- جدول/ستون موجودی دست نمی‌خورد و هیچ ردیفی بازنویسی یا حذف نمی‌شود.
-- اپ‌های قدیمی این ستون‌ها را نمی‌فرستند و NULL می‌مانند.
-- اجرا روی سرور (MySQL) پیش از استقرار بک‌اند نسخه‌ی ۲۵، بعد از
-- بکاپ mysqldump طبق قانون؛ روی SQLite تست‌ها create_all جدول‌ها را
-- می‌سازد و این فایل اجرا نمی‌شود.

-- نسخه و استور اپ در هر ثبت توکن دستگاه (هر بار باز شدن اپ)؛
-- ردیف وب هم با platform='web' در همین جدول ثبت فعالیت می‌کند.
ALTER TABLE app_device_tokens ADD COLUMN app_version_code INT NULL;
ALTER TABLE app_device_tokens ADD COLUMN store VARCHAR(16) NULL;

-- همه‌ی عکس‌های ورودی «عکس سفارشی» (تا ۴ عکس) به‌صورت فهرست JSON؛
-- input_url همچنان عکس اول است. تک‌عکس و دنیاها NULL می‌مانند.
ALTER TABLE app_generations ADD COLUMN input_urls_json JSON NULL;

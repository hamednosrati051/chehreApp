-- ChehreSaz: ارسال پوش تک‌کاربره (رفع ۲۰۲۶-۱۲-۰۲).
-- افزایشی و بی‌خطر: فقط یک ستون nullable به جدول تازه‌ی
-- app_notification_sends (۰ ردیف) اضافه می‌شود؛ هیچ جدول/ستون
-- موجودی دست نمی‌خورد و هیچ ردیفی بازنویسی نمی‌شود.
-- NULL یعنی همگانی، وگرنه شناسه‌ی کاربر هدف.
ALTER TABLE app_notification_sends ADD COLUMN target_user_id BIGINT NULL;

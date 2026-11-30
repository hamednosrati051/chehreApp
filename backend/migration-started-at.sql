-- started_at برای سویپر: ساعت ۲۵۰ ثانیه از شروع اجرا سنجیده می‌شود،
-- نه از created_at — وگرنه انتظار در صف بودجه را می‌خورد و نسل سالم
-- مرده می‌شود (رفع ۲۰۲۶-۱۱-۳۰).
ALTER TABLE app_generations ADD COLUMN started_at DATETIME NULL;

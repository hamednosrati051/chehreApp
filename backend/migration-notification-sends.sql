-- ChehreSaz: سابقه‌ی ارسال پوش همگانی (رفع ۲۰۲۶-۱۲-۰۲).
-- افزایشی و بی‌خطر: فقط یک جدول تازه؛ هیچ جدول/ستون موجودی دست نمی‌خورد.
-- روت POST /admin/notifications/send حالا فقط صف می‌گذارد و تسک Celery
-- نتیجه را در این جدول ثبت می‌کند؛ ادمین با job_id وضعیت را می‌بیند.
CREATE TABLE IF NOT EXISTS app_notification_sends (
    id BIGINT NOT NULL AUTO_INCREMENT,
    job_id VARCHAR(64) NOT NULL,
    title VARCHAR(200) NOT NULL,
    body TEXT NOT NULL,
    total INTEGER NOT NULL DEFAULT 0,
    sent INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    stale_removed INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(20) NOT NULL DEFAULT 'queued',
    error VARCHAR(500) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at DATETIME NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_notification_send_job (job_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

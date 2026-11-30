"""صف‌های جدا برای نسل پولی و رایگان — رفع ۲۰۲۶-۱۱-۳۰ (شلوغی):

تا قبل از این رفع همه‌ی نسل‌ها به صف پیش‌فرض Celery می‌رفتند و ۶ اسلات
ورکر بین پولی و رایگان تقسیم می‌شد؛ وقتی رایگان‌ها شلوغ می‌کردند،
نسل پولی پشت آن‌ها می‌ماند. حالا مسیر صف از روی منبع رزرو ساخته
می‌شود: سکه → صف paid (۴ اسلات)، هدیه/رایگان → صف free (۲ اسلات).
مجموع ۶ اسلات مثل قبل است؛ سویپر روی دیتابیس کار می‌کند و مشترک است.

اجرا:
    /tmp/chehre-test-venv/bin/python backend/tests/test_paid_free_queues.py

بدون دیتابیس و بدون Redis؛ فقط تابع مسیردهی و پیکربندی Celery را
می‌سنجد. هیچ فایل واقعی کاربر و هیچ دیتابیس واقعی دست نمی‌خورد.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.worker import (  # noqa: E402
    FREE_QUEUE,
    PAID_QUEUE,
    celery_app,
    queue_for_source,
)

PASSED = 0
FAILED = 0


def check(name, cond):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  ok: {name}")
    else:
        FAILED += 1
        print(f"  FAIL: {name}")


def main():
    # مسیردهی از روی منبع رزرو (reserve_for_generation برمی‌گرداند:
    # 'gift' | 'coins' | 'free' | None).
    check("gift -> free", queue_for_source("gift") == FREE_QUEUE)
    check("free -> free", queue_for_source("free") == FREE_QUEUE)
    check("coins -> paid", queue_for_source("coins") == PAID_QUEUE)
    check("None -> paid (دفاعی)", queue_for_source(None) == PAID_QUEUE)
    check("'' -> paid (دفاعی)", queue_for_source("") == PAID_QUEUE)
    check("نام ناشناخته -> paid", queue_for_source("plan") == PAID_QUEUE)

    # صف‌ها در پیکربندی Celery تعریف شده‌اند.
    queues = {q.name for q in celery_app.conf.task_queues}
    check("صف paid تعریف شده", PAID_QUEUE in queues)
    check("صف free تعریف شده", FREE_QUEUE in queues)
    check("صف پیش‌فرض celery نیست", "celery" not in queues)

    # تور ایمنی: تسکی که بی‌صف فرستاده شود به paid می‌رود، نه به
    # صف پیش‌فرضِ بی‌مصرف‌کننده.
    routes = celery_app.conf.task_routes
    check(
        "process_image_job پیش‌فرض paid",
        routes.get("app.worker.process_image_job", {}).get("queue")
        == PAID_QUEUE,
    )
    check(
        "process_voice_job پیش‌فرض paid",
        routes.get("app.worker.process_voice_job", {}).get("queue")
        == PAID_QUEUE,
    )

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

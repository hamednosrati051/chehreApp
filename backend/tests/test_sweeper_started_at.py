"""سویپر ۲۵۰ ثانیه را از شروع اجرا می‌سنجد، نه از ثبت — رفع ۲۰۲۶-۱۱-۳۰:

باگ: fail_stale_generations ردیف‌های queued/processing را با
created_at می‌سنجید؛ وقتی صف شلوغ می‌شد نسل سالم ۲۵۰ ثانیه در صف
می‌ماند و مرده می‌خورد — در حالی که ورکر هنوز شروعش نکرده بود.
۱۰ دقیقه‌ی قبل از رفع: فقط ۱ نسل done شد، ۶ تا stale مردند؛ تماس
پرووایدرِ نسلِ مرده تا آخر اجرا می‌شد (پول پرووایدر خرج می‌شد) ولی
نتیجه دور ریخته می‌شد چون ردیف از قبل failed بود.

رفع: ورکر موقع برداشتن نسل started_at می‌زند؛ سویپر ردیف processing
را از started_at می‌سنجد (۲۵۰ ثانیه) و ردیف queued را فقط بعد از
۱۵ دقیقه (تسک گمشده) مرده می‌کند. ردیف processing بدون started_at
(برداشته‌شده پیش از استقرار) با created_at سنجیده می‌شود.

اجرا:
    /tmp/chehre-test-venv/bin/python backend/tests/test_sweeper_started_at.py

فقط یک فایل موقت SQLite در /tmp ساخته می‌شود و آخر تست پاک می‌شود؛
هیچ فایل واقعی کاربر (static/uploads) و هیچ دیتابیس واقعی دست
نمی‌خورد.
"""

import datetime
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import text  # noqa: E402

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    AppCoinBalance,
    AppCoinLedger,
    AppGeneration,
    AppUser,
)
from app.services import coins as coins_svc  # noqa: E402
from app.services.cleanup import (  # noqa: E402
    QUEUED_STALE_GENERATION_ERROR,
    STALE_GENERATION_ERROR,
    fail_stale_generations,
)

PASSED = 0
FAILED = 0


def check(name, cond, extra=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  ok: {name}")
    else:
        FAILED += 1
        print(f"  FAIL: {name} {extra}")


_NEXT_ID = [0]


def next_id():
    _NEXT_ID[0] += 1
    return _NEXT_ID[0]


def _fresh_gen(gen_id):
    db.session.expire_all()
    return AppGeneration.query.get(gen_id)


def _balance(user_id):
    db.session.expire_all()
    row = AppCoinBalance.query.get(user_id)
    return row.balance if row else 0


def _refund_rows(gen_id):
    return (
        AppCoinLedger.query.filter_by(
            ref_type="generation", ref_id=gen_id, reason="refund"
        ).count()
    )


def main():
    fd, db_path = tempfile.mkstemp(prefix="chehre-sweeper-started-", suffix=".db")
    os.close(fd)
    uri = f"sqlite:///{db_path}"

    class TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = uri
        TESTING = True

    app = create_app(TestConfig)
    try:
        with app.app_context():
            from sqlalchemy import BigInteger, Integer

            for _table in db.metadata.tables.values():
                for _col in _table.columns:
                    if _col.primary_key and isinstance(_col.type, BigInteger):
                        _col.type = Integer()
            db.create_all()

            def make_user(balance=50):
                user = AppUser(
                    id=next_id(),
                    mobile=f"09120000{next_id():03d}",
                    free_image_credits=0,
                )
                db.session.add(user)
                db.session.commit()
                db.session.add(AppCoinBalance(user_id=user.id, balance=balance))
                db.session.commit()
                return user

            def make_gen(user, status="queued", age_s=0, started_age_s=None,
                         charged=False, cost=10):
                now = datetime.datetime.utcnow()
                gen = AppGeneration(
                    id=next_id(),
                    user_id=user.id,
                    kind="image",
                    world_id=None,
                    model_id=6,
                    input_url="https://example.invalid/in.jpg",
                    output_url="https://example.invalid/out.jpg",
                    coin_cost=cost,
                    charged=charged,
                    status=status,
                    created_at=now - datetime.timedelta(seconds=age_s),
                    started_at=(
                        now - datetime.timedelta(seconds=started_age_s)
                        if started_age_s is not None
                        else None
                    ),
                )
                db.session.add(gen)
                db.session.commit()
                return gen

            # --- ۱) queuedِ ۳۰۰ ثانیه‌ای (سالم، در صف) مرده نمی‌شود ---
            u1 = make_user()
            g1 = make_gen(u1, status="queued", age_s=300)
            check("queued 300s not failed", fail_stale_generations() == 0)
            check("queued 300s still queued", _fresh_gen(g1.id).status == "queued")

            # --- ۲) queuedِ ۱۰۰۰ ثانیه‌ای (تسک گمشده) مرده می‌شود + رزرو برمی‌گردد ---
            u2 = make_user()
            g2 = make_gen(u2, status="queued", age_s=1000, charged=True)
            check(
                "reserve coins (queued stale)",
                coins_svc.reserve_for_generation(u2, "image", 10, g2.id)
                == "coins",
            )
            check("balance after reserve", _balance(u2.id) == 40)
            check("queued 1000s failed count", fail_stale_generations() == 1)
            g2f = _fresh_gen(g2.id)
            check("queued 1000s failed", g2f.status == "failed")
            check(
                "queued 1000s queued message",
                g2f.error_message == QUEUED_STALE_GENERATION_ERROR,
            )
            check("queued 1000s refunded", _balance(u2.id) == 50)
            check("queued 1000s refund row", _refund_rows(g2.id) == 1)

            # --- ۳) processingِ شروع‌شده ۳۰۰ ثانیه پیش (گیرکرده) مرده می‌شود ---
            u3 = make_user()
            g3 = make_gen(
                u3, status="processing", age_s=500, started_age_s=300,
                charged=True,
            )
            check(
                "reserve coins (processing stale)",
                coins_svc.reserve_for_generation(u3, "image", 10, g3.id)
                == "coins",
            )
            check("processing stale failed count", fail_stale_generations() == 1)
            g3f = _fresh_gen(g3.id)
            check("processing stale failed", g3f.status == "failed")
            check(
                "processing stale 250s message",
                g3f.error_message == STALE_GENERATION_ERROR,
            )
            check("processing stale refunded", _balance(u3.id) == 50)

            # --- ۴) processingِ شروع‌شده ۱۰۰ ثانیه پیش ولی ثبت‌شده ۵۰۰ ثانیه پیش
            #     مرده نمی‌شود — انتظار در صف بودجه را نمی‌خورد (رگرسیون اصلی) ---
            u4 = make_user()
            g4 = make_gen(
                u4, status="processing", age_s=500, started_age_s=100,
            )
            check("processing fresh not failed", fail_stale_generations() == 0)
            check(
                "processing fresh still processing",
                _fresh_gen(g4.id).status == "processing",
            )

            # --- ۵) processingِ بدون started_at (پیش از استقرار) با created_at سنجیده می‌شود ---
            u5 = make_user()
            g5 = make_gen(u5, status="processing", age_s=300, started_age_s=None)
            check("processing no-started_at failed", fail_stale_generations() == 1)
            check("processing no-started_at failed", _fresh_gen(g5.id).status == "failed")

            # --- ۶) نسل سالم (شروع ۱۰۰ ثانیه پیش) دست نمی‌خورد ---
            u6 = make_user()
            g6 = make_gen(
                u6, status="processing", age_s=100, started_age_s=100,
            )
            check("healthy processing untouched", fail_stale_generations() == 0)
            check(
                "healthy still processing",
                _fresh_gen(g6.id).status == "processing",
            )

    finally:
        os.unlink(db_path)

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

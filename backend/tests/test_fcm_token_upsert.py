"""رفع مسابقه‌ی ثبت توکن FCM (۲۰۲۶-۱۲-۰۲):

ثبت توکن دستگاه در routes.py اول «هست؟» می‌پرسید و بعد INSERT می‌زد؛
دو درخواست هم‌زمان هر دو «نیست» می‌دیدند و هر دو INSERT می‌زدند →
IntegrityError 1062 روی uq_device_token (۵۲ بار از ۲۰۲۶-۱۲-۰۱ ۰۷:۵۳
تا ۲۰۲۶-۱۲-۰۲ ۰۸:۲۸ UTC). اثرش بی‌ضرر بود (توکن از قبل ثبت شده بود)
ولی مسابقه واقعی بود.

رفع: درج مستقیم بدون پرس‌وجوی قبلی؛ بازنده‌ی مسابقه IntegrityError
می‌گیرد، rollback می‌کند و ردیف موجود را به‌روز می‌کند (مالک، پلتفرم،
زمان). رفتار مسیر عادی عین قبل است: توکن تازه درج می‌شود، توکن
تکراری مالک/زمانش تازه می‌شود.

تست روی SQLite است: در کد جدید، هر ثبت تکراری از مسیر IntegrityError
می‌گذرد (چون INSERT اول زده می‌شود، بدون SELECT قبلی) — پس «دوبار ثبت
کن» همان مسیر بازنده‌ی مسابقه را مستقیم تمرین می‌دهد؛ مسابقه‌ی واقعیِ
دو نخِ هم‌زمان روی MySQL با همان قفل یکتای uq_device_token حل می‌شود.

اجرا:
    /tmp/chehre-test-venv/bin/python backend/tests/test_fcm_token_upsert.py

فقط دیتابیسِ موقتِ SQLite؛ هیچ فایلی ساخته یا پاک نمی‌شود و پوشه‌ی
واقعی static/uploads دست نمی‌خورد.
"""

import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AppDeviceToken, AppOtpCode, AppUser  # noqa: E402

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


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    TESTING = True


def _otp_login(client, mobile, code="123456"):
    db.session.add(
        AppOtpCode(
            id=next_id(),
            mobile=mobile,
            code_hash=generate_password_hash(code),
            expires_at=datetime.datetime.utcnow() + datetime.timedelta(minutes=10),
        )
    )
    db.session.commit()
    r = client.post("/api/v1/auth/otp/verify", json={"mobile": mobile, "code": code})
    assert r.status_code == 200, f"otp verify failed: {r.status_code} {r.data!r}"
    return r.get_json()["token"]


def _register(client, token, fcm_token, platform="android"):
    return client.post(
        "/api/v1/device-tokens/register",
        json={"token": fcm_token, "platform": platform},
        headers={"Authorization": f"Bearer {token}"},
    )


def _rows(fcm_token):
    db.session.expire_all()
    return AppDeviceToken.query.filter_by(token=fcm_token).all()


def main():
    app = create_app(TestConfig)
    with app.app_context():
        from sqlalchemy import BigInteger, Integer

        for _table in db.metadata.tables.values():
            for _col in _table.columns:
                if _col.primary_key and isinstance(_col.type, BigInteger):
                    _col.type = Integer()
        db.create_all()
        client = app.test_client()

        u1 = AppUser(
            id=next_id(), mobile="09120000001",
            free_image_credits=0, free_voice_credits=0,
        )
        u2 = AppUser(
            id=next_id(), mobile="09120000002",
            free_image_credits=0, free_voice_credits=0,
        )
        db.session.add_all([u1, u2])
        db.session.commit()
        tok1 = _otp_login(client, "09120000001")
        tok2 = _otp_login(client, "09120000002")

        # --- ۱) ثبت اول: ۲۰۰ و یک ردیف ---
        r = _register(client, tok1, "fcm-token-aaa")
        check("first register 200", r.status_code == 200, f"got {r.status_code} {r.data!r}")
        rows = _rows("fcm-token-aaa")
        check("first register creates one row", len(rows) == 1, f"got {len(rows)}")
        check("first register owner is user 1",
              rows and rows[0].user_id == u1.id)
        check("first register platform android",
              rows and rows[0].platform == "android")

        # --- ۲) ثبت تکراری همان کاربر: ۲۰۰، هنوز یک ردیف، بدون خطا ---
        # در کد جدید این درخواست مستقیم INSERT می‌زند و IntegrityError
        # می‌گیرد — یعنی دقیقاً مسیر بازنده‌ی مسابقه تمرین می‌شود.
        r = _register(client, tok1, "fcm-token-aaa")
        check("duplicate register 200", r.status_code == 200, f"got {r.status_code} {r.data!r}")
        rows = _rows("fcm-token-aaa")
        check("duplicate register still one row", len(rows) == 1, f"got {len(rows)}")
        check("duplicate register owner unchanged",
              rows and rows[0].user_id == u1.id)

        # --- ۳) بازپخش مسابقه: برنده ردیف را کامیت کرده، بازنده می‌رسد ---
        # ردیف را مستقیم درج می‌کنیم (مثل کامیت برنده) و بعد همان توکن را
        # با کاربر دوم ثبت می‌کنیم؛ INSERT دوم باید به‌جای 1062، ردیف را
        # به‌روز کند.
        winner = AppDeviceToken(
            user_id=u1.id, token="fcm-token-race", platform="android",
        )
        db.session.add(winner)
        db.session.commit()
        db.session.expire_all()
        # زمان را عقب می‌بریم تا تازه‌شدن updated_at قابل سنجش باشد.
        stale = datetime.datetime.utcnow() - datetime.timedelta(hours=1)
        AppDeviceToken.query.filter_by(token="fcm-token-race").update(
            {"updated_at": stale}
        )
        db.session.commit()
        r = _register(client, tok2, "fcm-token-race", platform="ios")
        check("race loser 200 (no 1062)", r.status_code == 200,
              f"got {r.status_code} {r.data!r}")
        rows = _rows("fcm-token-race")
        check("race loser still one row", len(rows) == 1, f"got {len(rows)}")
        check("race loser moves owner to user 2",
              rows and rows[0].user_id == u2.id, f"got {rows[0].user_id if rows else None}")
        check("race loser updates platform",
              rows and rows[0].platform == "ios")
        check("race loser refreshes updated_at",
              rows and rows[0].updated_at > stale,
              f"got {rows[0].updated_at if rows else None} stale={stale}")

        # --- ۴) رفتارهای قبلی سر جایشان است ---
        r = _register(client, tok1, "   ")
        check("blank token 400", r.status_code == 400, f"got {r.status_code}")
        r = client.post("/api/v1/device-tokens/register",
                        json={"token": "fcm-token-zzz"})
        check("no auth 401", r.status_code == 401, f"got {r.status_code}")
        check("no row created for bad requests",
              len(_rows("fcm-token-zzz")) == 0)

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

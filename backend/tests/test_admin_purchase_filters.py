"""فیلترهای لیست پرداخت‌های ادمین + سقف دفتر سکه در جزئیات کاربر
(۲۰۲۶-۱۱-۲۸):

- GET /api/v1/admin/purchases?user_id=<id> فقط پرداخت‌های همان کاربر
  را می‌دهد؛ user_id غیرعددی یا ناموجود -> خالی.
- GET /api/v1/admin/purchases?token=<q> با LIKE روی توکن بازار یا
  trackId زیبال می‌گردد (همان الگوی مودال «حذف‌شده‌ها»)؛ تطابق نصفه
  هم پیدا می‌کند.
- فیلترها با هم و با فیلتر موبایل ترکیب می‌شوند.
- GET /api/v1/admin/users/<id> همه‌ی ردیف‌های دفتر سکه را می‌دهد؛
  سقف ۲۰ ردیف برداشته شده (کاربر ۳۷۹۹ با ۲۶ ردیف، ۶ ردیف قدیمی‌اش
  در ادمین دیده نمی‌شد).

اجرا:
    /tmp/chehre-test-venv/bin/python backend/tests/test_admin_purchase_filters.py

فقط دیتابیسِ موقتِ SQLite؛ هیچ فایلی ساخته یا پاک نمی‌شود و پوشه‌ی
واقعی static/uploads دست نمی‌خورد.
"""

import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    AppCoinLedger,
    AppCoinPack,
    AppPurchase,
    AppUser,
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


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    TESTING = True
    ADMIN_TOKEN = "tc1"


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
        admin_h = {"X-Admin-Token": app.config.get("ADMIN_TOKEN") or ""}

        pack = AppCoinPack(
            id=next_id(), name="test pack", coins=20,
            price_toman=59900, bazaar_sku="test-pack",
            is_active=True, gift_coins=0,
        )
        db.session.add(pack)
        user1 = AppUser(
            id=next_id(), mobile="09120000001",
            free_image_credits=0, free_voice_credits=0,
        )
        user2 = AppUser(
            id=next_id(), mobile="09120000002",
            free_image_credits=0, free_voice_credits=0,
        )
        db.session.add_all([user1, user2])
        db.session.commit()

        def purchase(pid, user, status="pending", token=None, track=None,
                     gateway="bazaar"):
            row = AppPurchase(
                id=pid, user_id=user.id, pack_id=pack.id,
                bazaar_purchase_token=token, zibal_track_id=track,
                gateway=gateway, amount_irr=599000, status=status,
                created_at=datetime.datetime.utcnow(),
            )
            db.session.add(row)
            db.session.commit()
            return row

        p1 = purchase(next_id(), user1, status="consumed",
                      token="tok-user1-aaa")
        p2 = purchase(next_id(), user1, status="pending",
                      token="tok-user1-bbb")
        p3 = purchase(next_id(), user2, status="consumed",
                      token="tok-user2-ccc")
        p4 = purchase(next_id(), user1, status="consumed",
                      gateway="zibal", track="TRACK-Z-1")

        def admin_ids(path):
            r = client.get(path, headers=admin_h)
            j = r.get_json() or {}
            return r.status_code, [x["id"] for x in j.get("items", [])]

        # --- ۱) فیلتر آیدی کاربر ---
        code, ids = admin_ids(f"/api/v1/admin/purchases?user_id={user1.id}")
        check("user_id filter returns only that user",
              code == 200 and set(ids) == {p1.id, p2.id, p4.id},
              f"got {code} {ids}")
        code, ids = admin_ids(f"/api/v1/admin/purchases?user_id={user2.id}")
        check("user_id filter second user",
              code == 200 and ids == [p3.id], f"got {code} {ids}")
        code, ids = admin_ids("/api/v1/admin/purchases?user_id=abc")
        check("user_id non-numeric -> empty",
              code == 200 and ids == [], f"got {code} {ids}")
        code, ids = admin_ids("/api/v1/admin/purchases?user_id=999999")
        check("user_id unknown -> empty",
              code == 200 and ids == [], f"got {code} {ids}")

        # --- ۲) فیلتر توکن بازار ---
        code, ids = admin_ids(
            "/api/v1/admin/purchases?token=tok-user1-aaa")
        check("token filter full bazaar token",
              code == 200 and ids == [p1.id], f"got {code} {ids}")
        code, ids = admin_ids("/api/v1/admin/purchases?token=user1")
        check("token filter partial match",
              code == 200 and set(ids) == {p1.id, p2.id},
              f"got {code} {ids}")
        code, ids = admin_ids("/api/v1/admin/purchases?token=TRACK-Z-1")
        check("token filter zibal track id",
              code == 200 and ids == [p4.id], f"got {code} {ids}")
        code, ids = admin_ids("/api/v1/admin/purchases?token=zzz-no-match")
        check("token filter no match -> empty",
              code == 200 and ids == [], f"got {code} {ids}")

        # --- ۳) ترکیب فیلترها ---
        code, ids = admin_ids(
            f"/api/v1/admin/purchases?user_id={user1.id}&token=user1")
        check("user_id + token combined",
              code == 200 and set(ids) == {p1.id, p2.id},
              f"got {code} {ids}")
        code, ids = admin_ids(
            f"/api/v1/admin/purchases?user_id={user2.id}&token=user1")
        check("user_id + token combined no match",
              code == 200 and ids == [], f"got {code} {ids}")
        code, ids = admin_ids(
            f"/api/v1/admin/purchases?user_id={user1.id}"
            f"&mobile=09120000001")
        check("user_id + mobile combined",
              code == 200 and set(ids) == {p1.id, p2.id, p4.id},
              f"got {code} {ids}")
        code, ids = admin_ids(
            f"/api/v1/admin/purchases?user_id={user1.id}"
            f"&mobile=09120000002")
        check("user_id + other user mobile -> empty",
              code == 200 and ids == [], f"got {code} {ids}")
        code, ids = admin_ids("/api/v1/admin/purchases")
        check("no filter returns all",
              code == 200 and set(ids) == {p1.id, p2.id, p3.id, p4.id},
              f"got {code} {ids}")

        # --- ۴) دفتر سکه‌ی کاربر بدون سقف ---
        for _ in range(25):
            db.session.add(AppCoinLedger(
                id=next_id(), user_id=user1.id, delta=1,
                reason="test", ref_type="test", ref_id=None,
            ))
        db.session.commit()
        r = client.get(f"/api/v1/admin/users/{user1.id}", headers=admin_h)
        j = r.get_json() or {}
        ledger = j.get("ledger") or []
        check("user detail returns all ledger rows, no 20 cap",
              r.status_code == 200 and len(ledger) == 25,
              f"got {r.status_code} len={len(ledger)}")
        r = client.get(f"/api/v1/admin/users/{user2.id}", headers=admin_h)
        j = r.get_json() or {}
        check("user detail other user ledger empty",
              r.status_code == 200 and (j.get("ledger") or []) == [],
              f"got {r.status_code} {j.get('ledger')}")

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

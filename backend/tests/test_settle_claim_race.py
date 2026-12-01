"""ChehreSaz: claim اتمی تسویه‌ی خرید — رفع دوبار شارژ (۲۰۲۶-۱۲-۰۱).

باگ (خرید مایکت ۳۸۷۲، کاربر ۴۳۹۶): دو وریفای هم‌زمان برای یک توکن هر دو
ردیف را pending دیدند و هر دو شارژ کردند (+۲۰ دوبار در دفتر). رفع:
claim_purchase_for_settlement — یک UPDATE شرطی داخل همان تراکنشِ
شارژ که قفل ردیف را می‌گیرد؛ بازنده ۰ ردیف می‌گیرد و already_credited
برمی‌گردد.

اجرا (از ریشه‌ی ریپو):
    python3 backend/tests/test_settle_claim_race.py

سبک مثل tests/test_myket_verify.py: اسکریپت مستقل، بدون pytest، با
SQLite در حافظه (TestConfig) و assertهای شمارش‌شده. دو جفت‌کلید RSA
یک‌بارمصرف در تست ساخته می‌شود (بازار + مایکت). هیچ سرویس خارجی صدا
زده نمی‌شود؛ هیچ فایلی ساخته یا پاک نمی‌شود و پوشه‌ی واقعی
static/uploads دست نمی‌خورد.

پوشش:
- claim روی ردیف pending یک بار True می‌دهد و بار دوم False.
- claim روی ردیف failed هم True می‌دهد (تسویه‌ی دیرهنگام حفظ می‌شود).
- claim روی ردیف consumed همان False می‌دهد.
- وریفای دومِ همان توکن از مسیر pending وصل‌شده (دقیقاً مسیر تولید)
  already_credited برمی‌گردد و دفتر فقط یک ردیف +۵۰ دارد — بازار و مایکت.
- تسویه‌ی ردیف failed از endpoint هنوز کار می‌کند (رگرسیون جاروی زیبال).

یادداشت صادقانه: هم‌زمانیِ واقعیِ دو نخ را نمی‌شود روی SQLite ثابت
کرد (قفل ردیف ندارد). اتمیک بودن claim روی یک UPDATE شرطی است — همان
الگوی refund_reservation و credit_coins که اتمیک بودنشان با همین سبک
تست می‌شود؛ قفل ردیفِ MySQL بقیه‌ی کار را می‌کند.
"""

import base64
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    AppCoinLedger,
    AppCoinPack,
    AppOtpCode,
    AppPurchase,
    AppUser,
)
from app.services import coins as coins_svc  # noqa: E402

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


def _make_keypair():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    der = private.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return base64.b64encode(der).decode(), private


def _sign(private, purchase_data):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    sig = private.sign(
        purchase_data.encode("utf-8"),
        padding.PKCS1v15(),
        hashes.SHA1(),
    )
    return base64.b64encode(sig).decode()


def _purchase_data(token, sku="pack_test", state=0):
    return json.dumps(
        {
            "orderId": "TEST." + token,
            "packageName": "ir.inourai.newapp",
            "productId": sku,
            "purchaseTime": 1763000000000,
            "purchaseState": state,
            "purchaseToken": token,
            "acknowledged": False,
        },
        separators=(",", ":"),
    )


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
    r = client.post(
        "/api/v1/auth/otp/verify", json={"mobile": mobile, "code": code}
    )
    assert r.status_code == 200, f"otp verify failed: {r.status_code} {r.data!r}"
    return r.get_json()["token"]


def _verify(client, token, pack_id, purchase_token, purchase_data, signature, pending_id=None):
    body = {
        "pack_id": pack_id,
        "purchase_token": purchase_token,
        "purchase_data": purchase_data,
        "signature": signature,
    }
    if pending_id is not None:
        body["pending_id"] = pending_id
    return client.post(
        "/api/v1/coins/purchases/verify",
        json=body,
        headers={"Authorization": f"Bearer {token}"},
    )


def _purchase_ledger_rows(purchase_id):
    return (
        AppCoinLedger.query.filter_by(ref_type="purchase", ref_id=purchase_id)
        .filter(AppCoinLedger.reason == "purchase")
        .all()
    )


def main():
    bazaar_pub, bazaar_priv = _make_keypair()
    myket_pub, myket_priv = _make_keypair()
    TestConfig.BAZAAR_RSA_PUBLIC_KEY = bazaar_pub
    TestConfig.MYKET_RSA_PUBLIC_KEY = myket_pub

    app = create_app(TestConfig)
    with app.app_context():
        from sqlalchemy import BigInteger, Integer

        for _table in db.metadata.tables.values():
            for _col in _table.columns:
                if _col.primary_key and isinstance(_col.type, BigInteger):
                    _col.type = Integer()
        db.create_all()
        client = app.test_client()

        pack = AppCoinPack(
            id=next_id(),
            name="test pack",
            coins=50,
            price_toman=149900,
            bazaar_sku="pack_test",
            is_active=True,
            gift_coins=0,
        )
        db.session.add(pack)
        db.session.commit()

        user = AppUser(
            id=next_id(),
            mobile="09120000001",
            free_image_credits=1,
            free_voice_credits=0,
        )
        db.session.add(user)
        db.session.commit()
        auth = _otp_login(client, "09120000001")

        def balance():
            db.session.expire_all()
            return coins_svc.get_balance(AppUser.query.get(user.id))

        def _pending_row(token):
            row = AppPurchase(
                id=next_id(),
                user_id=user.id,
                pack_id=pack.id,
                status="pending",
                amount_irr=pack.price_toman * 10,
                gateway="bazaar",
            )
            db.session.add(row)
            db.session.commit()
            return row

        # --- ۱) claim روی ردیف pending: بار اول True، بار دوم False ---
        row = _pending_row("tok-claim-pending")
        check("claim pending: first True",
              coins_svc.claim_purchase_for_settlement(row) is True)
        db.session.commit()
        db.session.expire_all()
        check("claim pending: status consumed in DB",
              AppPurchase.query.get(row.id).status == "consumed")
        check("claim pending: second False",
              coins_svc.claim_purchase_for_settlement(
                  AppPurchase.query.get(row.id)) is False)
        db.session.rollback()

        # --- ۲) claim روی ردیف failed: True (تسویه‌ی دیرهنگام) ---
        row_f = _pending_row("tok-claim-failed")
        row_f.status = "failed"
        db.session.commit()
        check("claim failed: True",
              coins_svc.claim_purchase_for_settlement(row_f) is True)
        db.session.commit()

        # --- ۳) claim روی ردیف consumed: False ---
        check("claim consumed: False",
              coins_svc.claim_purchase_for_settlement(
                  AppPurchase.query.get(row.id)) is False)
        db.session.rollback()

        # --- ۴) مسیر تولیدِ مایکت: pending وصل‌شده + وریفای دوم ---
        pend_m = _pending_row("tok-myket-pend")
        data_m = _purchase_data("tok-myket-pend")
        r = _verify(client, auth, pack.id, "tok-myket-pend", data_m,
                    _sign(myket_priv, data_m), pending_id=pend_m.id)
        j = r.get_json() or {}
        check("myket pending-attach: 200 consumed",
              r.status_code == 200 and j.get("status") == "consumed",
              f"got {r.status_code} {j}")
        check("myket pending-attach: balance 50", balance() == 50)
        r = _verify(client, auth, pack.id, "tok-myket-pend", data_m,
                    _sign(myket_priv, data_m), pending_id=pend_m.id)
        j = r.get_json() or {}
        check("myket pending-attach replay: already_credited",
              r.status_code == 200 and j.get("already_credited") is True,
              f"got {r.status_code} {j}")
        check("myket pending-attach replay: balance still 50", balance() == 50)
        check("myket pending-attach replay: exactly one purchase ledger row",
              len(_purchase_ledger_rows(pend_m.id)) == 1,
              f"got {len(_purchase_ledger_rows(pend_m.id))}")

        # --- ۵) همان مسیر برای بازار ---
        pend_b = _pending_row("tok-bazaar-pend")
        data_b = _purchase_data("tok-bazaar-pend")
        r = _verify(client, auth, pack.id, "tok-bazaar-pend", data_b,
                    _sign(bazaar_priv, data_b), pending_id=pend_b.id)
        j = r.get_json() or {}
        check("bazaar pending-attach: 200 consumed",
              r.status_code == 200 and j.get("status") == "consumed",
              f"got {r.status_code} {j}")
        check("bazaar pending-attach: balance 100", balance() == 100)
        r = _verify(client, auth, pack.id, "tok-bazaar-pend", data_b,
                    _sign(bazaar_priv, data_b), pending_id=pend_b.id)
        j = r.get_json() or {}
        check("bazaar pending-attach replay: already_credited",
              r.status_code == 200 and j.get("already_credited") is True,
              f"got {r.status_code} {j}")
        check("bazaar pending-attach replay: balance still 100", balance() == 100)
        check("bazaar pending-attach replay: exactly one purchase ledger row",
              len(_purchase_ledger_rows(pend_b.id)) == 1,
              f"got {len(_purchase_ledger_rows(pend_b.id))}")

        # --- ۶) ردیف failed هنوز تسویه می‌شود — مستقیم از settle_purchase
        # زیبال (همان مسیری که جاروی زیبال برای pending/failed صدا می‌زند؛
        # endpoint استور ردیف failed را با pending_id قبول نمی‌کند و این
        # تست از همان اول همان ۴۰۰ را می‌داد — رگرسیون نیست).
        from app.services import zibal as zibal_svc  # noqa: E402

        row_failed = _pending_row("tok-zibal-failed")
        row_failed.status = "failed"
        db.session.commit()
        _p, already_f, _g = zibal_svc.settle_purchase(
            AppUser.query.get(user.id), pack, AppPurchase.query.get(row_failed.id)
        )
        check("failed row settle: settled, not already",
              already_f is False and _p.status == "consumed",
              f"got already={already_f} status={_p.status}")
        check("failed row settle: balance 150", balance() == 150)
        _p2, already_f2, _g2 = zibal_svc.settle_purchase(
            AppUser.query.get(user.id), pack, AppPurchase.query.get(row_failed.id)
        )
        check("failed row settle replay: already_credited", already_f2 is True)
        check("failed row settle replay: balance still 150", balance() == 150)
        check("failed row settle: exactly one purchase ledger row",
              len(_purchase_ledger_rows(row_failed.id)) == 1)

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""ChehreSaz v19 item 1/4: پی‌لود توسعه‌دهنده‌ی خرید بازار/مایکت.

اجرا (از ریشه‌ی ریپو):
    /tmp/chehre-test-venv/bin/python backend/tests/test_v19_developer_payload.py

سبک مثل tests/test_myket_verify.py: اسکریپت مستقل، بدون pytest،
با SQLite در حافظه (TestConfig) و assertهای شمارش‌شده.
دو جفت‌کلید RSA یک‌بارمصرف در تست ساخته می‌شود (بازار + مایکت)؛
هیچ سرویس خارجی صدا زده نمی‌شود.

پوشش:
- (a) وریفای بازار با developerPayload "user:<id>" + pending_id:
  ردیف pending وصل می‌شود، پی‌لود روی ردیف ذخیره می‌شود، سکه شارژ می‌شود.
- (b) وریفای مایکت با developerPayload ساده "<id>" و بدون pending:
  ردیف تازه ساخته می‌شود (fallback وقتی pending گم شده) و پی‌لود دارد.
- (c) پی‌لودِ کاربر دیگر → ۴۰۰ "developer payload user mismatch" و
  بدون شارژ (خرید به حساب اشتباه نمی‌رود).
- (d) خرید بدون پی‌لود (اپ قدیمی) → مثل قبل وریفای می‌شود و
  developer_payload در ادمین None است.
- (e) ادمین: لیست و جزئیات پرداخت پی‌لود را نشان می‌دهند.
- (f) زیبال: description از قبل user id + purchase id دارد
  (services/zibal.py — بدون تغییر کد، فقط رگرسیون).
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
from app.models import AppCoinPack, AppOtpCode, AppPurchase, AppUser  # noqa: E402
from app.services import coins as coins_svc  # noqa: E402
from app.services import zibal as zibal_svc  # noqa: E402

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


def _purchase_data(token, sku="pack_test", state=0, payload=None):
    d = {
        "orderId": "TEST." + token,
        "packageName": "ir.inourai.newapp",
        "productId": sku,
        "purchaseTime": 1763000000000,
        "purchaseState": state,
        "purchaseToken": token,
        "acknowledged": False,
    }
    if payload is not None:
        d["developerPayload"] = payload
    return json.dumps(d, separators=(",", ":"))


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    TESTING = True
    ADMIN_TOKEN = "test-admin-token"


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


def _verify(client, token, pack_id, purchase_token, purchase_data, signature,
            pending_id=None):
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


def _admin(client, path, method="GET", body=None):
    return client.open(
        "/api/v1" + path,
        method=method,
        json=body,
        headers={"X-Admin-Token": "test-admin-token"},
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
        other = AppUser(
            id=next_id(),
            mobile="09120000002",
            free_image_credits=1,
            free_voice_credits=0,
        )
        db.session.add_all([user, other])
        db.session.commit()
        auth = _otp_login(client, "09120000001")

        def balance():
            db.session.expire_all()
            return coins_svc.get_balance(AppUser.query.get(user.id))

        # --- (a) بازار + pending_id + پی‌لود "user:<id>" ---
        pending = AppPurchase(
            id=next_id(),
            user_id=user.id,
            pack_id=pack.id,
            amount_irr=pack.price_toman * 10,
            status="pending",
            gateway="bazaar",
        )
        db.session.add(pending)
        db.session.commit()
        data_a = _purchase_data("tok-payload-a", payload=f"user:{user.id}")
        r = _verify(client, auth, pack.id, "tok-payload-a", data_a,
                    _sign(bazaar_priv, data_a), pending_id=pending.id)
        j = r.get_json() or {}
        check("bazaar payload: 200 consumed",
              r.status_code == 200 and j.get("status") == "consumed",
              f"got {r.status_code} {j}")
        check("bazaar payload: coins credited (50)",
              j.get("coins") == 50 and balance() == 50,
              f"got {j} balance={balance()}")
        row_a = AppPurchase.query.get(pending.id)
        check("bazaar payload: stored on pending row",
              row_a is not None
              and row_a.developer_payload == f"user:{user.id}",
              f"got {getattr(row_a, 'developer_payload', None)!r}")
        check("bazaar payload: same row reused, not a new one",
              row_a is not None and row_a.id == pending.id)

        # --- (b) مایکت + پی‌لود ساده "<id>" + بدون pending (fallback) ---
        data_b = _purchase_data("tok-payload-b", payload=str(user.id))
        r = _verify(client, auth, pack.id, "tok-payload-b", data_b,
                    _sign(myket_priv, data_b))
        j = r.get_json() or {}
        check("myket payload: 200 consumed without pending row",
              r.status_code == 200 and j.get("status") == "consumed",
              f"got {r.status_code} {j}")
        check("myket payload: balance 100",
              balance() == 100, f"balance={balance()}")
        row_b = AppPurchase.query.filter_by(
            bazaar_purchase_token="tok-payload-b"
        ).first()
        check("myket payload: new row stores plain-id payload",
              row_b is not None and row_b.developer_payload == str(user.id),
              f"got {getattr(row_b, 'developer_payload', None)!r}")
        check("myket payload: new row belongs to the payload user",
              row_b is not None and row_b.user_id == user.id)

        # --- (c) پی‌لودِ کاربر دیگر → ۴۰۰، بدون شارژ ---
        data_c = _purchase_data("tok-payload-c", payload=f"user:{other.id}")
        r = _verify(client, auth, pack.id, "tok-payload-c", data_c,
                    _sign(bazaar_priv, data_c))
        j = r.get_json() or {}
        check("mismatch payload: 400 developer payload user mismatch",
              r.status_code == 400
              and j.get("error") == "developer payload user mismatch",
              f"got {r.status_code} {j}")
        check("mismatch payload: no credit, balance still 100",
              balance() == 100, f"balance={balance()}")
        check("mismatch payload: no purchase row created",
              AppPurchase.query.filter_by(
                  bazaar_purchase_token="tok-payload-c"
              ).first() is None)

        # --- (d) بدون پی‌لود (اپ قدیمی) → مثل قبل، پی‌لود None ---
        data_d = _purchase_data("tok-payload-d")
        r = _verify(client, auth, pack.id, "tok-payload-d", data_d,
                    _sign(bazaar_priv, data_d))
        j = r.get_json() or {}
        check("no payload: 200 consumed (old app still works)",
              r.status_code == 200 and j.get("status") == "consumed",
              f"got {r.status_code} {j}")
        row_d = AppPurchase.query.filter_by(
            bazaar_purchase_token="tok-payload-d"
        ).first()
        check("no payload: developer_payload is None",
              row_d is not None and row_d.developer_payload is None,
              f"got {getattr(row_d, 'developer_payload', None)!r}")

        # --- (e) ادمین: لیست و جزئیات پی‌لود را نشان می‌دهند ---
        r = _admin(client, "/admin/purchases")
        items = (r.get_json() or {}).get("items") or []
        item_a = next((i for i in items if i["id"] == pending.id), None)
        item_b = next(
            (i for i in items if i["id"] == (row_b.id if row_b else None)),
            None,
        )
        check("admin list: payload shown for bazaar row",
              item_a is not None
              and item_a.get("developer_payload") == f"user:{user.id}",
              f"got {item_a}")
        check("admin list: payload shown for myket row",
              item_b is not None
              and item_b.get("developer_payload") == str(user.id),
              f"got {item_b}")
        r = _admin(client, f"/admin/purchases/{pending.id}")
        j = r.get_json() or {}
        check("admin detail: payload shown",
              j.get("developer_payload") == f"user:{user.id}",
              f"got {j}")
        r = _admin(client, f"/admin/purchases/{row_d.id}")
        j = r.get_json() or {}
        check("admin detail: payload null for old-app purchase",
              j.get("developer_payload") is None, f"got {j}")

        # --- (f) زیبال: description از قبل user id + purchase id دارد ---
        seen = {}

        def _fake_post(url, body):
            seen["body"] = body
            return {"result": 100, "trackId": 424242}

        zibal_svc._post = _fake_post
        app.config["ZIBAL_MERCHANT"] = "zibal"
        track_id, _url = zibal_svc.create_payment(
            599000,
            "https://chehre.inourai.ir/api/v1/coins/purchases/zibal/callback",
            {"purchase_id": 1461, "pack_name": "شروع", "user_id": user.id},
        )
        desc = (seen.get("body") or {}).get("description", "")
        check("zibal: description carries pack + purchase + user",
              desc == "ChehreSaz pack شروع (purchase 1461, user %s)" % user.id,
              f"got {desc!r}")
        check("zibal: track id returned", track_id == "424242")

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""دکمه‌ی برگشت پرداخت زیبال فقط برای نسخه‌ی وب.

اجرا: python3 backend/tests/test_zibal_web_return.py
SQLite در حافظه، زیبال mock؛ هیچ تماس خارجی نیست.
"""

import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AppCoinPack, AppOtpCode, AppPurchase, AppUser  # noqa: E402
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


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    TESTING = True
    ADMIN_TOKEN = "test-admin-token"


def main():
    app = create_app(TestConfig)
    with app.app_context():
        from sqlalchemy import BigInteger, Integer

        for table in db.metadata.tables.values():
            for col in table.columns:
                if col.primary_key and isinstance(col.type, BigInteger):
                    col.type = Integer()
        db.create_all()
        client = app.test_client()

        pack = AppCoinPack(
            id=1, name="pack", coins=50, price_toman=149900,
            bazaar_sku="pack_test", is_active=True, gift_coins=0,
            gift_scope="every", zibal_enabled=True,
        )
        user = AppUser(id=1, mobile="09120000001", free_image_credits=0,
                       free_voice_credits=0)
        db.session.add_all([pack, user])
        db.session.add(AppOtpCode(
            id=1, mobile="09120000001",
            code_hash=generate_password_hash("123456"),
            expires_at=datetime.datetime.utcnow() + datetime.timedelta(minutes=10),
        ))
        db.session.commit()
        r = client.post("/api/v1/auth/otp/verify",
                        json={"mobile": "09120000001", "code": "123456"})
        assert r.status_code == 200, r.data
        auth = {"Authorization": f"Bearer {r.get_json()['token']}"}

        seq = [900000]

        def fake_post(url, body):
            if url.endswith("/request"):
                seq[0] += 1
                return {"result": 100, "trackId": seq[0]}
            if url.endswith("/verify"):
                return {"result": 100, "trackId": body.get("trackId"),
                        "amount": 1499000}
            return {"result": 101}

        zibal_svc._post = fake_post
        app.config["ZIBAL_MERCHANT"] = "zibal"
        app.config["ZIBAL_CALLBACK_URL"] = (
            "https://chehre.inourai.ir/api/v1/coins/purchases/zibal/callback"
        )

        # ساخت از وب: source=web ذخیره می‌شود
        r = client.post("/api/v1/coins/purchases/zibal", headers=auth,
                        json={"pack_id": 1, "fallback": True, "source": "web"})
        check("web create 201", r.status_code == 201, r.data)
        web_purchase = AppPurchase.query.get(r.get_json()["purchase_id"])
        check("web source stored", web_purchase.source == "web",
              web_purchase.source)
        web_track = web_purchase.zibal_track_id

        # ادامه‌ی همان pending از اپ: source پاک می‌شود (صفحه‌ی اپ)
        r = client.post("/api/v1/coins/purchases/zibal", headers=auth,
                        json={"pack_id": 1, "fallback": True, "store": "bazaar"})
        check("app reuses pending", r.status_code == 200
              and r.get_json()["purchase_id"] == web_purchase.id, r.data)
        db.session.expire_all()
        check("source cleared by app request",
              AppPurchase.query.get(web_purchase.id).source is None)

        # ادامه‌ی همان pending از وب: source=web برمی‌گردد
        r = client.post("/api/v1/coins/purchases/zibal", headers=auth,
                        json={"pack_id": 1, "fallback": True, "source": "web"})
        db.session.expire_all()
        check("source restored by web request",
              AppPurchase.query.get(web_purchase.id).source == "web")

        # کالبک وب: دکمه برگشت + متن وب، بدون «به اپ برگردید»
        r = client.get(f"/api/v1/coins/purchases/zibal/callback?trackId={web_track}")
        html = r.get_data(as_text=True)
        check("web callback has return button",
              "برگشت به چهره‌ساز" in html
              and 'href="https://chehre.inourai.ir/"' in html, html)
        check("web callback has no app footer", "به اپ چهره‌ساز برگردید" not in html)

        # ساخت از اپ (بدون source): NULL و صفحه‌ی نتیجه بدون دکمه
        r = client.post("/api/v1/coins/purchases/zibal", headers=auth,
                        json={"pack_id": 1, "store": "bazaar"})
        check("app create 201", r.status_code == 201, r.data)
        app_purchase = AppPurchase.query.get(r.get_json()["purchase_id"])
        check("app source is NULL", app_purchase.source is None)
        r = client.get(
            f"/api/v1/coins/purchases/zibal/callback?trackId={app_purchase.zibal_track_id}"
        )
        html = r.get_data(as_text=True)
        check("app callback has no button", "برگشت به چهره‌ساز" not in html, html)
        check("app callback keeps app footer",
              "به اپ چهره‌ساز برگردید" in html, html)

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

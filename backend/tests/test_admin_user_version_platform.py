"""نسخه و منبع آخرین ورود کاربر در ادمین + تاریخ تولید.

ورود پیامکی/بازار نسخه (app_version_code) و منبع (بازار/مایکت/وب)
را در last_app_version_code و last_platform ثبت می‌کند؛ اپ قدیمی
بدون این فیلدها مثل قبل وارد می‌شود و مقدار قبلی خراب نمی‌شود.
GET /admin/users و /admin/users/<id> هر دو فیلد را برمی‌گردانند و
تولیدهای کاربر created_at دارند (ادمین شمسی + ساعت نشان می‌دهد).

اجرا:
    python tests/test_admin_user_version_platform.py

فقط دیتابیس موقت SQLite؛ پوشه‌ی واقعی static/uploads دست نمی‌خورد.
"""

import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AppGeneration, AppModel, AppOtpCode, AppUser, AppWorld  # noqa: E402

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


def add_otp(mobile, code="123456"):
    db.session.add(
        AppOtpCode(
            mobile=mobile,
            code_hash=generate_password_hash(code),
            expires_at=datetime.datetime.utcnow()
            + datetime.timedelta(minutes=5),
        )
    )
    db.session.commit()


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

        # ۱) ورود پیامکی نسخه‌ی ۲۴ بازار: نسخه و منبع ثبت می‌شود.
        add_otp("09120000001")
        r = client.post(
            "/api/v1/auth/otp/verify",
            json={
                "mobile": "09120000001",
                "code": "123456",
                "store": "bazaar",
                "app_version_code": 24,
            },
        )
        check("bazaar v24 login ok", r.status_code == 200, str(r.status_code))
        u1 = AppUser.query.filter_by(mobile="09120000001").first()
        check("version recorded", u1.last_app_version_code == 24)
        check("platform bazaar", u1.last_platform == "bazaar")

        # ۲) ورود وب: platform=web و نسخه ثبت می‌شود، store خراب نمی‌شود.
        add_otp("09120000001")
        r = client.post(
            "/api/v1/auth/otp/verify",
            json={
                "mobile": "09120000001",
                "code": "123456",
                "platform": "web",
                "app_version_code": 24,
            },
        )
        check("web login ok", r.status_code == 200, str(r.status_code))
        db.session.expire_all()
        u1 = AppUser.query.filter_by(mobile="09120000001").first()
        check("platform web", u1.last_platform == "web")
        check("store kept bazaar", u1.store == "bazaar")

        # ۳) اپ قدیمی بدون نسخه و منبع: ورود مثل قبل، مقدار قبلی می‌ماند.
        add_otp("09120000001")
        r = client.post(
            "/api/v1/auth/otp/verify",
            json={"mobile": "09120000001", "code": "123456"},
        )
        check("old app login ok", r.status_code == 200, str(r.status_code))
        db.session.expire_all()
        u1 = AppUser.query.filter_by(mobile="09120000001").first()
        check("old app keeps version", u1.last_app_version_code == 24)
        check("old app keeps platform", u1.last_platform == "web")

        # ۴) ورود با بازار مایکت: نسخه و منبع مایکت.
        r = client.post(
            "/api/v1/auth/bazaar",
            json={
                "account_id": "acc-1",
                "store": "myket",
                "app_version_code": 24,
            },
        )
        # ورود بازار در مایکت پیش‌فرض خاموش است؛ اگر رد شد، کاربر را
        # مستقیم می‌سازیم و فقط ثبت نسخه/منبع در ورود پیامکی مایکت را
        # می‌سنجیم.
        if r.status_code != 200:
            add_otp("09120000002")
            r = client.post(
                "/api/v1/auth/otp/verify",
                json={
                    "mobile": "09120000002",
                    "code": "123456",
                    "store": "myket",
                    "app_version_code": 23,
                },
            )
            check("myket login ok", r.status_code == 200, str(r.status_code))
            u2 = AppUser.query.filter_by(mobile="09120000002").first()
            check("myket version", u2.last_app_version_code == 23)
            check("myket platform", u2.last_platform == "myket")
        else:
            u2 = AppUser.query.filter_by(bazaar_account_id="acc-1").first()
            check("myket version", u2.last_app_version_code == 24)
            check("myket platform", u2.last_platform == "myket")

        # ۵) مقدار نامعتبر نسخه چیزی را خراب نمی‌کند.
        add_otp("09120000001")
        r = client.post(
            "/api/v1/auth/otp/verify",
            json={
                "mobile": "09120000001",
                "code": "123456",
                "app_version_code": "abc",
                "platform": "evil",
            },
        )
        check("invalid version login ok", r.status_code == 200)
        db.session.expire_all()
        u1 = AppUser.query.filter_by(mobile="09120000001").first()
        check("invalid keeps version", u1.last_app_version_code == 24)
        check("invalid keeps platform", u1.last_platform == "web")

        # ۶) ادمین: لیست و جزئیات نسخه/منبع دارند؛ تولید تاریخ دارد.
        model = AppModel(
            id=8, kind="image", name="test model", slug="test-model-2",
            provider="test", capability="edit_image", is_active=True,
        )
        world = AppWorld(
            id=9, name="دنیای تست", slug="test-world-2",
            hidden_prompt="p", model_id=model.id, coin_price=10,
            is_active=True,
        )
        db.session.add_all([model, world])
        db.session.commit()
        db.session.add(
            AppGeneration(
                id=10, user_id=u1.id, kind="image", world_id=world.id,
                status="done", coin_cost=10, model_id=model.id,
            )
        )
        db.session.commit()

        r = client.get("/api/v1/admin/users", headers=admin_h)
        check("admin list ok", r.status_code == 200, str(r.status_code))
        item = [i for i in r.get_json()["items"] if i["id"] == u1.id][0]
        check("admin list version", item["last_app_version_code"] == 24)
        check("admin list platform", item["last_platform"] == "web")

        r = client.get(f"/api/v1/admin/users/{u1.id}", headers=admin_h)
        check("admin detail ok", r.status_code == 200, str(r.status_code))
        data = r.get_json()
        check("admin detail version", data["last_app_version_code"] == 24)
        check("admin detail platform", data["last_platform"] == "web")
        check(
            "generation has created_at",
            bool(data["generations"])
            and bool(data["generations"][0]["created_at"]),
        )

        # ۷) admin.html ستون‌های تازه را دارد.
        html = open(
            os.path.join(
                os.path.dirname(__file__), "..", "app", "static", "admin.html"
            ),
            encoding="utf-8",
        ).read()
        check("admin html version column", "نسخه/منبع" in html)
        check("admin html gen date column", "تاریخ تولید" in html)
        check("admin html faDate gen", "faDate(g.created_at)" in html)

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

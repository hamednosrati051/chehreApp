"""گزارش ناموفق کاربر در ادمین: علت ناموفق بودن + پرامپت عکس سفارشی.

GET /admin/users/<id> در failed_generations باید error_message و
user_prompt (و نام مدل) را برگرداند؛ مودال «گزارش ناموفق‌ها» در
admin.html آن‌ها را نشان می‌دهد.

اجرا:
    python tests/test_admin_failed_report.py

فقط دیتابیس موقت SQLite؛ هیچ فایلی ساخته یا پاک نمی‌شود و پوشه‌ی
واقعی static/uploads دست نمی‌خورد.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AppGeneration, AppModel, AppUser, AppWorld  # noqa: E402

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

        for _table in db.metadata.tables.values():
            for _col in _table.columns:
                if _col.primary_key and isinstance(_col.type, BigInteger):
                    _col.type = Integer()
        db.create_all()
        client = app.test_client()
        admin_h = {"X-Admin-Token": app.config.get("ADMIN_TOKEN") or ""}

        user = AppUser(
            id=1, mobile="09120000001",
            free_image_credits=0, free_voice_credits=0,
        )
        model = AppModel(
            id=2, kind="image", name="test image model",
            slug="test-image", provider="test",
            capability="edit_image", is_active=True,
        )
        world = AppWorld(
            id=3, name="دنیای تست", slug="test-world",
            hidden_prompt="test prompt", model_id=model.id,
            coin_price=10, is_active=True,
        )
        db.session.add_all([user, model, world])
        db.session.commit()
        db.session.add_all([
            # ناموفقِ عکس سفارشی: پرامپت کاربر + علت خطا
            AppGeneration(
                id=4, user_id=user.id, kind="image", world_id=None,
                model_id=model.id, status="failed",
                user_prompt="یه لباس برام طراحی کن",
                error_message="image file is truncated",
            ),
            # ناموفقِ دنیا: نام دنیا + علت خطا، بدون پرامپت
            AppGeneration(
                id=5, user_id=user.id, kind="image", world_id=world.id,
                model_id=model.id, status="failed",
                error_message="provider timeout",
            ),
            # موفق: نباید در گزارش ناموفق بیاید
            AppGeneration(
                id=6, user_id=user.id, kind="image", world_id=world.id,
                model_id=model.id, status="done",
                output_url="https://example.invalid/out.jpg",
            ),
        ])
        db.session.commit()

        r = client.get(f"/api/v1/admin/users/{user.id}", headers=admin_h)
        j = r.get_json() or {}
        failed = {f["id"]: f for f in j.get("failed_generations", [])}
        check("user detail 200", r.status_code == 200, f"got {r.status_code}")
        check("only failed generations listed",
              set(failed) == {4, 5}, f"got {sorted(failed)}")
        check("custom failed: user_prompt returned",
              failed.get(4, {}).get("user_prompt") == "یه لباس برام طراحی کن",
              f"got {failed.get(4)}")
        check("custom failed: error_message returned",
              failed.get(4, {}).get("error_message")
              == "image file is truncated",
              f"got {failed.get(4)}")
        check("custom failed: model returned",
              failed.get(4, {}).get("model") == "test image model",
              f"got {failed.get(4)}")
        check("world failed: world + error, no prompt",
              failed.get(5, {}).get("world") == "دنیای تست"
              and failed.get(5, {}).get("error_message") == "provider timeout"
              and not failed.get(5, {}).get("user_prompt"),
              f"got {failed.get(5)}")

        admin_html = os.path.join(
            os.path.dirname(__file__), "..", "app", "static", "admin.html"
        )
        with open(admin_html, encoding="utf-8") as fh:
            html = fh.read()
        check("admin modal shows failure cause column",
              "علت ناموفق بودن" in html and "f.error_message" in html)
        check("admin modal shows custom prompt",
              "عکس سفارشی: ' + f.user_prompt" in html)

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

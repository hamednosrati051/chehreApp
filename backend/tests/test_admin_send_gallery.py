"""دکمه‌ی «ارسال به گالری» در تب همه‌ی تولیدهای ادمین.

اجرا: python3 backend/tests/test_admin_send_gallery.py
SQLite در حافظه؛ هیچ فایلی ساخته یا پاک نمی‌شود.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AppGallery, AppGeneration, AppModel, AppUser  # noqa: E402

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
    # خروجی‌های تست فایل واقعی ندارند؛ بررسی وجود فایل روی دیسک رد شود.
    S3_ENDPOINT = "test"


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
        admin_h = {"X-Admin-Token": "test-admin-token"}

        user = AppUser(id=1, mobile="09120000001", free_image_credits=0,
                       free_voice_credits=0)
        model = AppModel(id=1, name="m", kind="image", slug="m",
                         provider="test", capability="edit_image",
                         is_active=True)
        gens = [
            AppGeneration(id=1, user_id=1, kind="image", model_id=1,
                          status="done", output_url="/static/uploads/a.jpg"),
            AppGeneration(id=2, user_id=1, kind="image", model_id=1,
                          status="done", output_url="/static/uploads/b.jpg"),
            AppGeneration(id=3, user_id=1, kind="image", model_id=1,
                          status="failed", output_url=None),
            AppGeneration(id=4, user_id=1, kind="image", model_id=1,
                          status="done", output_url="/static/uploads/d.jpg"),
        ]
        pending = AppGallery(id=1, user_id=1, generation_id=4,
                             image_url="/static/uploads/d.jpg",
                             status="pending")
        db.session.add_all([user, model, pending] + gens)
        db.session.commit()

        # بدون توکن ادمین ممنوع
        r = client.post("/api/v1/admin/generations/1/gallery")
        check("no admin token rejected", r.status_code in (401, 403),
              str(r.status_code))

        # تازه: مستقیم تأییدشده منتشر می‌شود
        r = client.post("/api/v1/admin/generations/1/gallery",
                        headers=admin_h)
        j = r.get_json() or {}
        check("fresh send ok", r.status_code == 200 and
              j.get("status") == "approved" and j.get("duplicate") is False,
              f"{r.status_code} {j}")
        row = AppGallery.query.filter_by(generation_id=1).first()
        check("fresh row approved+published",
              row is not None and row.status == "approved" and
              row.published_in_app is True and
              row.image_url == "/static/uploads/a.jpg")

        # تکراری: ردیف دوم ساخته نمی‌شود
        r = client.post("/api/v1/admin/generations/1/gallery",
                        headers=admin_h)
        j = r.get_json() or {}
        check("duplicate flagged", r.status_code == 200 and
              j.get("duplicate") is True, f"{r.status_code} {j}")
        check("still one row",
              AppGallery.query.filter_by(generation_id=1).count() == 1)

        # در انتظار: همان ردیف تأیید می‌شود، تکراری نه
        r = client.post("/api/v1/admin/generations/4/gallery",
                        headers=admin_h)
        j = r.get_json() or {}
        check("pending approved in place", r.status_code == 200 and
              j.get("id") == 1 and j.get("duplicate") is False,
              f"{r.status_code} {j}")
        check("pending row now approved",
              AppGallery.query.get(1).status == "approved")

        # ناموفق/بدون خروجی و ناموجود
        r = client.post("/api/v1/admin/generations/3/gallery",
                        headers=admin_h)
        check("failed generation rejected", r.status_code == 400,
              str(r.status_code))
        r = client.post("/api/v1/admin/generations/999/gallery",
                        headers=admin_h)
        check("missing generation 404", r.status_code == 404,
              str(r.status_code))

        # لیست همه‌ی تولیدها وضعیت گالری را می‌دهد
        r = client.get("/api/v1/admin/generations", headers=admin_h)
        items = {i["id"]: i for i in (r.get_json() or {}).get("items", [])}
        check("list gallery_status approved",
              items.get(1, {}).get("gallery_status") == "approved")
        check("list gallery_status none",
              items.get(2, {}).get("gallery_status") is None and
              items.get(2, {}).get("in_gallery") is False)

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

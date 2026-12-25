"""سه اصلاح ادمین چهره‌ساز (2026-12-25):

1. کاربر در «گزارش‌های عکس» لینک به صفحه‌ی کاربر است (admin.html).
2. تولیدهای کاربر در جزئیات کاربر صفحه‌بندی دارد و همه‌اش در دسترس
   است (بدون سقف ۲۰): GET /admin/users/<id>?gen_page=&gen_page_size=
3. پرامپت سفارشی کاربر در قسمت «دنیا» می‌آید (worldLabel در admin.html).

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
        admin_h = {"X-Admin-Token": "test-admin-token"}

        user = AppUser(
            id=1, mobile="09120000001",
            free_image_credits=0, free_voice_credits=0,
        )
        model = AppModel(
            id=1, kind="image", name="test image model",
            slug="test-image", provider="test",
            capability="edit_image", is_active=True,
        )
        world = AppWorld(
            id=1, name="دنیای تست", slug="test-world",
            hidden_prompt="test prompt", model_id=1,
            coin_price=10, is_active=True,
        )
        db.session.add_all([user, model, world])
        db.session.commit()

        # ۲۵ تولید: ۲۴ دنیایی + ۱ سفارشی (جدیدترین، اول صفحه‌ی ۱).
        gens = [
            AppGeneration(
                id=i, user_id=1, kind="image", world_id=1, model_id=1,
                status="done", coin_cost=10,
            )
            for i in range(1, 25)
        ]
        gens.append(
            AppGeneration(
                id=25, user_id=1, kind="image", world_id=None, model_id=1,
                user_prompt="a red car on a rainy street",
                status="done", coin_cost=10,
            )
        )
        db.session.add_all(gens)
        db.session.commit()

        r = client.get("/api/v1/admin/users/1", headers=admin_h)
        j = r.get_json()
        check("user detail page 1: 200 + 20 items",
              r.status_code == 200 and len(j["generations"]) == 20,
              f"got {r.status_code} {len(j.get('generations') or [])}")
        check("user detail page 1: meta total=25 page=1 size=20",
              j.get("generations_meta") == {
                  "total": 25, "page": 1, "page_size": 20},
              f"got {j.get('generations_meta')}")
        check("custom prompt generation carries user_prompt, no world",
              j["generations"][0]["id"] == 25
              and j["generations"][0]["world"] is None
              and j["generations"][0]["user_prompt"]
              == "a red car on a rainy street")

        r = client.get(
            "/api/v1/admin/users/1?gen_page=2&gen_page_size=20",
            headers=admin_h,
        )
        j2 = r.get_json()
        check("user detail page 2: remaining 5 items",
              r.status_code == 200 and len(j2["generations"]) == 5
              and j2["generations_meta"]["page"] == 2,
              f"got {r.status_code} {len(j2.get('generations') or [])}")
        all_ids = {g["id"] for g in j["generations"]} | {
            g["id"] for g in j2["generations"]}
        check("all 25 generations reachable across pages",
              all_ids == set(range(1, 26)), f"got {sorted(all_ids)}")

        r = client.get(
            "/api/v1/admin/users/1?gen_page=abc&gen_page_size=xyz",
            headers=admin_h,
        )
        check("bad gen_page params fall back to page 1 / size 20",
              r.status_code == 200
              and r.get_json()["generations_meta"] == {
                  "total": 25, "page": 1, "page_size": 20})

        r = client.get("/api/v1/admin/users/1")
        check("user detail without admin token -> 403",
              r.status_code == 403, f"got {r.status_code}")

        admin_html = open(
            os.path.join(
                os.path.dirname(__file__), "..", "app", "static",
                "admin.html",
            ),
            encoding="utf-8",
        ).read()
        check("reports tab: reporter links to user page",
              "loadUserDetail(${r.user_id})" in admin_html
              and "گزارش‌دهنده" in admin_html)
        check("world column: custom prompt shown via worldLabel",
              "function worldLabel(g)" in admin_html
              and "عکس سفارشی: ' + g.user_prompt" in admin_html
              and admin_html.count("esc(worldLabel(g))") >= 3)
        check("user generations pager wired (userGenPage + meta)",
              "function userGenPage(n)" in admin_html
              and "pagerHTML('userGen', u.generations_meta)"
              in admin_html)

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

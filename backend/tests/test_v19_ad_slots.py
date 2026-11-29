"""ChehreSaz v19 item 6: اسلات‌های تبلیغاتی خانه (سرور).

اجرا (از ریشه‌ی ریپو):
    /tmp/chehre-test-venv/bin/python backend/tests/test_v19_ad_slots.py

سبک مثل tests/test_v19_myket_step1.py: اسکریپت مستقل، بدون pytest،
با SQLite در حافظه (TestConfig) و assertهای شمارش‌شده.
هیچ سرویس خارجی صدا زده نمی‌شود.

پوشش:
- (a) پیش‌فرض‌ها در GET /app/settings: تبلیغ ۱ نورا روشن با
  عنوان/متن/لینک‌هایش؛ تبلیغ ۲ خاموش و خالی؛ اسلات ادیوری خاموش
  ولی شناسه‌هایش از قبل پر شده‌اند. آیکون هر دو تبلیغ پیش‌فرض خالی است.
- (b) PATCH ادمین هر ۱۸ کلید را عوض می‌کند و /app/settings همان
  را برمی‌گرداند (پیش‌فرض دیگر برنمی‌گردد).
- (c) تنظیمات مودال بلک‌فرایدی دست‌نخورده‌اند (promo_modal_* هنوز
  در /app/settings هستند و مقدارشان عوض نشده).
- (d) صفحه‌ی ادمین فیلدهای اسلات و مدل پولی دوم را دارد
  (idهای s1a1-*, s1a2-*, s2-* و m-main2) — شامل تاُگل جداگانه‌ی
  مایکت برای اسلات ادیوری (s2-en-myket) و تاُگل‌های جداگانه‌ی مایکت
  برای تبلیغ ۱ و ۲ (s1a1-en-myket, s1a2-en-myket).
- (e) تاُگل مایکت اسلات ادیوری و تاُگل‌های مایکت تبلیغ ۱ و ۲
  پیش‌فرض خاموش‌اند («0»).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402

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


def _admin(client, path, method="GET", body=None):
    return client.open(
        "/api/v1" + path,
        method=method,
        json=body,
        headers={"X-Admin-Token": "test-admin-token"},
    )


AD_KEYS = (
    "slot1_ad1_enabled", "slot1_ad1_title", "slot1_ad1_body",
    "slot1_ad1_bazaar_url", "slot1_ad1_site_url", "slot1_ad1_icon_url",
    "slot1_ad1_enabled_myket",
    "slot1_ad2_enabled", "slot1_ad2_title", "slot1_ad2_body",
    "slot1_ad2_bazaar_url", "slot1_ad2_site_url", "slot1_ad2_icon_url",
    "slot1_ad2_enabled_myket",
    "slot2_enabled", "slot2_enabled_myket",
    "slot2_adivery_app_id", "slot2_adivery_placement_id",
)


def main():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        client = app.test_client()

        # --- (a) پیش‌فرض‌ها ---
        r = client.get("/api/v1/app/settings")
        j = r.get_json() or {}
        check("defaults: all 18 ad keys present",
              all(k in j for k in AD_KEYS), f"got {sorted(j.keys())}")
        check("defaults: ad1 on with Noora copy + links",
              j.get("slot1_ad1_enabled") == "1"
              and j.get("slot1_ad1_title") == "اپ نورا"
              and j.get("slot1_ad1_body")
              == "عکس دلخواهت رو بساز یا عکست رو با سلیقه‌ی خودت تغییر بده"
              and j.get("slot1_ad1_bazaar_url")
              == "bazaar://details?id=ir.inourai.app"
              and j.get("slot1_ad1_site_url") == "https://inourai.ir",
              f"got {j}")
        check("defaults: ad2 off and empty",
              j.get("slot1_ad2_enabled") == "0"
              and j.get("slot1_ad2_title") == ""
              and j.get("slot1_ad2_body") == ""
              and j.get("slot1_ad2_bazaar_url") == ""
              and j.get("slot1_ad2_site_url") == ""
              and j.get("slot1_ad2_icon_url") == "",
              f"got {j}")
        check("defaults: ad1 icon empty",
              j.get("slot1_ad1_icon_url") == "", f"got {j}")
        check("defaults: slot2 off but Adivery ids pre-filled",
              j.get("slot2_enabled") == "0"
              and j.get("slot2_adivery_app_id")
              == "ba6b5953-8bbf-46a9-bd80-3e118d14cff5"
              and j.get("slot2_adivery_placement_id")
              == "d7a4eb79-dba7-49ee-ab5f-3225d5aab44b",
              f"got {j}")
        check("defaults: slot2 myket off",
              j.get("slot2_enabled_myket") == "0", f"got {j}")
        check("defaults: slot1 myket toggles off",
              j.get("slot1_ad1_enabled_myket") == "0"
              and j.get("slot1_ad2_enabled_myket") == "0", f"got {j}")

        # --- (b) PATCH ادمین + خواندن دوباره ---
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot1_ad1_enabled", "value": "0"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot1_ad2_enabled", "value": "1"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot1_ad2_title", "value": "تبلیغ دوم"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot1_ad2_body", "value": "متن دوم"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot1_ad2_bazaar_url",
                "value": "bazaar://details?id=ir.example.app"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot1_ad2_site_url", "value": "https://example.ir"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot1_ad1_icon_url",
                "value": "https://example.ir/icon1.png"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot1_ad2_icon_url",
                "value": "https://example.ir/icon2.png"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot1_ad1_enabled_myket", "value": "1"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot1_ad2_enabled_myket", "value": "1"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot2_enabled", "value": "1"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot2_enabled_myket", "value": "1"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot2_adivery_app_id", "value": "app-id-x"})
        _admin(client, "/admin/settings", "PATCH",
               {"key": "slot2_adivery_placement_id",
                "value": "placement-id-y"})
        r = client.get("/api/v1/app/settings")
        j = r.get_json() or {}
        check("patch: saved values win over defaults",
              j.get("slot1_ad1_enabled") == "0"
              and j.get("slot1_ad2_enabled") == "1"
              and j.get("slot1_ad2_title") == "تبلیغ دوم"
              and j.get("slot1_ad2_body") == "متن دوم"
              and j.get("slot1_ad2_bazaar_url")
              == "bazaar://details?id=ir.example.app"
              and j.get("slot1_ad2_site_url") == "https://example.ir"
              and j.get("slot1_ad1_icon_url")
              == "https://example.ir/icon1.png"
              and j.get("slot1_ad2_icon_url")
              == "https://example.ir/icon2.png"
              and j.get("slot1_ad1_enabled_myket") == "1"
              and j.get("slot1_ad2_enabled_myket") == "1"
              and j.get("slot2_enabled") == "1"
              and j.get("slot2_enabled_myket") == "1"
              and j.get("slot2_adivery_app_id") == "app-id-x"
              and j.get("slot2_adivery_placement_id") == "placement-id-y",
              f"got {j}")
        check("patch: untouched ad1 copy still default",
              j.get("slot1_ad1_title") == "اپ نورا"
              and j.get("slot1_ad1_site_url") == "https://inourai.ir",
              f"got {j}")

        # --- (c) مودال بلک‌فرایدی دست‌نخورده ---
        r = _admin(client, "/admin/settings", "PATCH",
                   {"key": "promo_modal_title", "value": "بلک‌فرایدی"})
        check("promo: admin can still save promo title",
              r.status_code == 200, f"got {r.status_code} {r.data!r}")
        r = client.get("/api/v1/app/settings")
        j = r.get_json() or {}
        check("promo: keys still exposed with saved value",
              j.get("promo_modal_title") == "بلک‌فرایدی"
              and "promo_modal_enabled" in j
              and "promo_modal_body" in j
              and "promo_modal_show_number" in j,
              f"got {j}")

        # --- (d) صفحه‌ی ادمین فیلدهای تازه را دارد ---
        r = client.get("/static/admin.html")
        html = r.data.decode("utf-8", "replace")
        for fid in ("s1a1-en", "s1a1-en-myket", "s1a1-title", "s1a1-body", "s1a1-bazaar",
                    "s1a1-site", "s1a1-icon", "s1a2-en", "s1a2-en-myket", "s1a2-title",
                    "s1a2-body", "s1a2-bazaar", "s1a2-site", "s1a2-icon",
                    "s2-en", "s2-en-myket", "s2-appid", "s2-place",
                    "m-main2"):
            check(f"admin html: has #{fid}", f'id="{fid}"' in html)
        check("admin html: saveAdSlots wired",
              "saveAdSlots(event)" in html)
        check("admin html: promo form untouched",
              "savePromoSettings(event)" in html
              and "promo_modal_title" in html)

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())

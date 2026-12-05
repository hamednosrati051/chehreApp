"""ChehreSaz v21 (1): قیمت زنده‌ی «عکس سفارشی» در GET /api/v1/app-config.

اجرا (از ریشه‌ی ریپو):
    python3 backend/tests/test_v21_app_config.py

سبک مثل tests/test_v19_myket_step1.py: اسکریپت مستقل، بدون pytest،
با SQLite در حافظه (TestConfig) و assertهای شمارش‌شده.
هیچ سرویس خارجی صدا زده نمی‌شود.

پوشش:
- /app-config کلید custom_prompt_coins را برمی‌گرداند؛ همان مقداری که
  موقع رزرو خوانده می‌شود (_custom_prompt_coins): پیش‌فرض ۱۰ وقتی
  ردیف نیست؛ مقدار زنده وقتی هست؛ نامعتبر/صفر/منفی یعنی ۱۰.
- کلیدهای قدیمی (min_app_version_code / _myket) سر جایشان‌اند.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AppSetting  # noqa: E402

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


def _set_setting(key, value):
    row = AppSetting.query.get(key)
    if row:
        row.value = value
    else:
        db.session.add(AppSetting(key=key, value=value))
    db.session.commit()


def _del_setting(key):
    row = AppSetting.query.get(key)
    if row:
        db.session.delete(row)
        db.session.commit()


def main():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        client = app.test_client()

        def _config():
            r = client.get("/api/v1/app-config")
            assert r.status_code == 200, f"app-config failed: {r.status_code} {r.data!r}"
            return r.get_json() or {}

        # پیش‌فرض: ردیفی نیست → ۱۰؛ کلیدهای قدیمی ۰.
        j = _config()
        check("app-config: custom_prompt_coins defaults to 10",
              j.get("custom_prompt_coins") == 10, f"got {j}")
        check("app-config: min version keys still 0",
              j.get("min_app_version_code") == 0
              and j.get("min_app_version_code_myket") == 0, f"got {j}")

        # مقدار زنده: ۱۵ → ۱۵.
        _set_setting("custom_prompt_coins", "15")
        check("app-config: custom_prompt_coins live value 15",
              _config().get("custom_prompt_coins") == 15,
              f"got {_config()}")

        # نامعتبر → ۱۰.
        _set_setting("custom_prompt_coins", "abc")
        check("app-config: custom_prompt_coins invalid -> 10",
              _config().get("custom_prompt_coins") == 10,
              f"got {_config()}")

        # صفر → ۱۰.
        _set_setting("custom_prompt_coins", "0")
        check("app-config: custom_prompt_coins 0 -> 10",
              _config().get("custom_prompt_coins") == 10,
              f"got {_config()}")

        # منفی → ۱۰.
        _set_setting("custom_prompt_coins", "-5")
        check("app-config: custom_prompt_coins negative -> 10",
              _config().get("custom_prompt_coins") == 10,
              f"got {_config()}")

        # حذف ردیف → دوباره ۱۰؛ کلیدهای قدیمی دست‌نخورده.
        _del_setting("custom_prompt_coins")
        j = _config()
        check("app-config: custom_prompt_coins back to 10 after delete",
              j.get("custom_prompt_coins") == 10, f"got {j}")
        check("app-config: min version keys untouched",
              j.get("min_app_version_code") == 0
              and j.get("min_app_version_code_myket") == 0, f"got {j}")

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())

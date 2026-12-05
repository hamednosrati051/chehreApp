"""فیلتر کلمات غیرمجاز پرامپت سفارشی (بخش «عکس سفارشی») — ۲۰۲۶-۱۲-۰۵:

- نرمال‌سازی: حروف عربی → فارسی، ZWNJ/تطویل/اعراب حذف، فاصله‌ها یکی، casefold.
- تطبیق: دست‌کاری‌های ساده (حرف عربی، ZWNJ، اعراب، تطویل، فاصله‌ی
  اضافه، بزرگی/کوچکی لاتین) باید بخورند؛ کلمه‌های بی‌گناهِ فارسی که
  زیررشته‌ی ممنوع دارند (کسی، کسالت، سکون، سکسکه) نباید بخورند.
- کلید خاموش‌کن prompt_filter_enabled: خاموش = همیشه None؛ نبودن
  ردیف = روشن (پیش‌فرض).
- سید: ۱۶۳ عبارت از seed_prompt_blocklist.txt، idempotent.
- API ادمین: لیست/اضافه/حذف + تاگل فیلتر.

اجرا:
    /tmp/chehre-test-venv/bin/python backend/tests/test_prompt_filter.py

فقط دیتابیسِ موقتِ SQLite؛ هیچ فایلی ساخته یا پاک نمی‌شود و پوشه‌ی
واقعی static/uploads دست نمی‌خورد.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AppPromptBlocklist, AppSetting  # noqa: E402
from app.services.prompt_filter import (  # noqa: E402
    find_blocked_phrase,
    normalize_text,
    prompt_filter_enabled,
)
from seed import load_blocklist_phrases, seed_prompt_blocklist  # noqa: E402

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
    ADMIN_TOKEN = "tc1"


def _add(phrase, active=True):
    row = AppPromptBlocklist(phrase=phrase, is_active=active)
    db.session.add(row)
    db.session.commit()
    return row


def _set_filter(value):
    """value: "1"/"0" یا None برای حذف ردیف (پیش‌فرض روشن)."""
    row = AppSetting.query.get("prompt_filter_enabled")
    if value is None:
        if row:
            db.session.delete(row)
    elif row:
        row.value = value
    else:
        db.session.add(AppSetting(key="prompt_filter_enabled", value=value))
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

        # --- ۱) نرمال‌سازی ---
        check("arabic kaf -> persian", normalize_text("سكس") == "سکس")
        check("arabic yeh -> persian", normalize_text("کير") == "کیر")
        check("alef maksura -> persian yeh", normalize_text("موسى") == "موسی")
        check("teh marbuta -> heh", normalize_text("ة") == "ه")
        check("waw hamza -> waw", normalize_text("ؤ") == "و")
        check("arabic alef forms -> alef",
              normalize_text("إأآ") == "ااا")
        check("ZWNJ stripped", normalize_text("می‌خواهم") == "میخواهم")
        check("tatweel stripped", normalize_text("سـکس") == "سکس")
        check("diacritics stripped", normalize_text("سَکس") == "سکس")
        check("whitespace collapsed",
              normalize_text("  رابطه   جنسی  ") == "رابطه جنسی")
        check("casefold ascii", normalize_text("SeX") == "sex")
        check("NFKC fullwidth", normalize_text("ＳＥＸ") == "sex")
        check("empty stays empty", normalize_text("") == "")

        # --- ۲) تطبیق: چند عبارت کوچک مستقیم درج می‌شود ---
        for p in ["سکس", "کیر", "کس", "کون", "رابطه جنسی", "پورن", "sex"]:
            _add(p)

        check("plain match", find_blocked_phrase(db.session, "این سکس است") == "سکس")
        check("arabic-letter obfuscation matches",
              find_blocked_phrase(db.session, "سكس") == "سکس")
        check("arabic yeh obfuscation matches",
              find_blocked_phrase(db.session, "کير") == "کیر")
        check("ZWNJ obfuscation matches",
              find_blocked_phrase(db.session, "سک‌س") == "سکس")
        check("diacritic obfuscation matches",
              find_blocked_phrase(db.session, "سَکس") == "سکس")
        check("tatweel obfuscation matches",
              find_blocked_phrase(db.session, "سـکس") == "سکس")
        check("multi-word extra spaces match",
              find_blocked_phrase(db.session, "رابطه   جنسی") == "رابطه جنسی")
        check("ascii case-insensitive",
              find_blocked_phrase(db.session, "This is SEX") == "sex")
        check("ascii substring (sexy hits sex)",
              find_blocked_phrase(db.session, "sexy photo") == "sex")

        # --- ۳) کلمه‌های بی‌گناه نباید بخورند ---
        check("innocent 'کسی' not flagged",
              find_blocked_phrase(db.session, "کسی آمد") is None)
        check("innocent 'کسالت' not flagged",
              find_blocked_phrase(db.session, "کسالت دارم") is None)
        check("innocent 'سکون' not flagged",
              find_blocked_phrase(db.session, "سکون کامل") is None)
        check("innocent 'سکسکه' not flagged",
              find_blocked_phrase(db.session, "سکسکه کردم") is None)
        check("clean prompt not flagged",
              find_blocked_phrase(db.session, "یک عکس قشنگ از کوه") is None)
        check("empty prompt returns None",
              find_blocked_phrase(db.session, "") is None)
        check("whitespace prompt returns None",
              find_blocked_phrase(db.session, "   ") is None)

        # --- ۴) عبارت غیرفعال نباید بخورد ---
        row = AppPromptBlocklist.query.filter_by(phrase="پورن").first()
        row.is_active = False
        db.session.commit()
        check("inactive phrase not flagged",
              find_blocked_phrase(db.session, "پورن") is None)
        row.is_active = True
        db.session.commit()
        check("reactivated phrase flagged again",
              find_blocked_phrase(db.session, "پورن") == "پورن")

        # --- ۵) کلید خاموش‌کن ---
        check("missing setting row means ON",
              prompt_filter_enabled(db.session) is True)
        check("no row: still matches",
              find_blocked_phrase(db.session, "سکس") == "سکس")
        _set_filter("0")
        check("kill switch off disables filter",
              prompt_filter_enabled(db.session) is False)
        check("kill switch off returns None",
              find_blocked_phrase(db.session, "سکس") is None)
        _set_filter("1")
        check("kill switch on re-enables",
              find_blocked_phrase(db.session, "سکس") == "سکس")
        _set_filter(None)  # ردیف را برمی‌داریم؛ حالت پیش‌فرض روشن است

        # --- ۶) سید: ۱۶۳ عبارت، idempotent ---
        phrases = load_blocklist_phrases()
        check("seed file has 163 phrases", len(phrases) == 163,
              f"got {len(phrases)}")
        check("seed file has no duplicates",
              len(set(phrases)) == len(phrases))
        # عبارت‌های بخش ۲ را که از قبل هست، سید رد می‌کند؛ بقیه اضافه می‌شوند.
        before = AppPromptBlocklist.query.count()
        added = seed_prompt_blocklist(db.session)
        db.session.commit()
        total = AppPromptBlocklist.query.count()
        check("seed reaches 163 total rows", total == 163,
              f"got {total} (before={before}, added={added})")
        check("seeded phrase matches",
              find_blocked_phrase(db.session, "هروئین") == "هروئین")
        check("seeded ascii phrase matches",
              find_blocked_phrase(db.session, "xxx") == "xxx")
        added2 = seed_prompt_blocklist(db.session)
        db.session.commit()
        check("second seed adds nothing", added2 == 0, f"got {added2}")
        check("total still 163 after second seed",
              AppPromptBlocklist.query.count() == 163)

        # --- ۷) API ادمین ---
        r = client.get("/api/v1/admin/prompt-blocklist")
        check("admin list 403 without token", r.status_code == 403,
              f"got {r.status_code}")
        r = client.get("/api/v1/admin/prompt-blocklist", headers=admin_h)
        check("admin list 200", r.status_code == 200, f"got {r.status_code}")
        rows = r.get_json()
        check("admin list has 163 rows", len(rows) == 163, f"got {len(rows)}")
        check("admin list row shape",
              rows and set(rows[0].keys()) >= {"id", "phrase", "is_active", "created_at"})
        r = client.post("/api/v1/admin/prompt-blocklist",
                        json={"phrase": "  عبارت_تست  "}, headers=admin_h)
        check("admin add 201 (trimmed)", r.status_code == 201,
              f"got {r.status_code} {r.data!r}")
        new_id = r.get_json()["id"] if r.status_code == 201 else None
        check("admin add stores trimmed phrase",
              r.status_code == 201 and r.get_json()["phrase"] == "عبارت_تست")
        r = client.post("/api/v1/admin/prompt-blocklist",
                        json={"phrase": "عبارت_تست"}, headers=admin_h)
        check("admin add duplicate 400", r.status_code == 400,
              f"got {r.status_code}")
        r = client.post("/api/v1/admin/prompt-blocklist",
                        json={"phrase": "سكس"}, headers=admin_h)
        check("admin add arabic-variant duplicate 400", r.status_code == 400,
              f"got {r.status_code}")
        r = client.post("/api/v1/admin/prompt-blocklist",
                        json={"phrase": "   "}, headers=admin_h)
        check("admin add empty 400", r.status_code == 400,
              f"got {r.status_code}")
        r = client.get("/api/v1/admin/prompt-blocklist", headers=admin_h)
        check("admin list grows to 164", len(r.get_json()) == 164)
        r = client.delete(f"/api/v1/admin/prompt-blocklist/{new_id}",
                          headers=admin_h)
        check("admin delete 200", r.status_code == 200, f"got {r.status_code}")
        r = client.delete("/api/v1/admin/prompt-blocklist/999999",
                          headers=admin_h)
        check("admin delete missing 404", r.status_code == 404,
              f"got {r.status_code}")
        r = client.get("/api/v1/admin/prompt-blocklist", headers=admin_h)
        check("admin list back to 163", len(r.get_json()) == 163)

        r = client.get("/api/v1/admin/prompt-filter", headers=admin_h)
        check("filter GET default enabled",
              r.status_code == 200 and r.get_json() == {"enabled": True},
              f"got {r.status_code} {r.data!r}")
        r = client.put("/api/v1/admin/prompt-filter",
                       json={"enabled": False}, headers=admin_h)
        check("filter PUT off",
              r.status_code == 200 and r.get_json() == {"enabled": False},
              f"got {r.status_code} {r.data!r}")
        check("filter off via API disables matching",
              find_blocked_phrase(db.session, "سکس") is None)
        r = client.put("/api/v1/admin/prompt-filter",
                       json={"enabled": True}, headers=admin_h)
        check("filter PUT on",
              r.status_code == 200 and r.get_json() == {"enabled": True})
        check("filter on via API re-enables matching",
              find_blocked_phrase(db.session, "سکس") == "سکس")
        r = client.put("/api/v1/admin/prompt-filter",
                       json={}, headers=admin_h)
        check("filter PUT without enabled 400", r.status_code == 400,
              f"got {r.status_code}")
        r = client.get("/api/v1/admin/prompt-filter")
        check("filter GET 403 without token", r.status_code == 403,
              f"got {r.status_code}")

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

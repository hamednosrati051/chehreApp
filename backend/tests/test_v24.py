"""ChehreSaz v24: بک‌اند و ادمین (پاکت هدیه، refresh، promo یکپارچه،
عکس پوش، حذف تنظیم‌پذیر عکس پولی/رایگان).

اجرا (از ریشه‌ی ریپو):
    python3 backend/tests/test_v24.py

سبک تست‌های موجود: اسکریپت مستقل با assertهای شمارش‌شده، SQLite
موقت و static_folder موقت؛ هیچ سرویس خارجی، سرور یا فایل کاربری
دست نمی‌خورد و تست حذف فقط روی پوشه‌ی موقت اجرا می‌شود.
اپ دستی با blueprintها ساخته می‌شود چون routes فعلی سرور
eitaa_bp ندارد و create_app محلی آن را import می‌کند.
"""

import datetime
import hashlib
import io
import json
import os
import sys
import tempfile
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import jwt as pyjwt  # noqa: E402
from flask import Flask  # noqa: E402
from sqlalchemy import BigInteger, Integer  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    AppCoinBalance,
    AppCoinLedger,
    AppGallery,
    AppGeneration,
    AppModel,
    AppNotificationSend,
    AppOtpCode,
    AppSetting,
    AppUser,
)
from app.routes import admin_bp, auth_bp, content_bp  # noqa: E402
from app.services import cleanup as cleanup_svc  # noqa: E402
from app.services import fcm as fcm_svc  # noqa: E402

PASSED = 0
FAILED = 0
SECRET = "test-secret-v24"
ADMIN_H = {"X-Admin-Token": "test-admin-token"}


def check(name, cond, extra=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  ok: {name}")
    else:
        FAILED += 1
        print(f"  FAIL: {name} {extra}")


def set_setting(key, value):
    row = AppSetting.query.get(key)
    if row:
        row.value = value
    else:
        db.session.add(AppSetting(key=key, value=value))
    db.session.commit()


def del_setting(key):
    row = AppSetting.query.get(key)
    if row:
        db.session.delete(row)
        db.session.commit()
    # تکه‌های promo_items_json هم پاک شوند تا تست‌ها مستقل بمانند.
    for row in AppSetting.query.filter(
        AppSetting.key.like(key + "__%")
    ).all():
        db.session.delete(row)
    db.session.commit()


def balance_of(user_id):
    db.session.expire_all()
    row = AppCoinBalance.query.get(user_id)
    return row.balance if row else 0


def user_by_bazaar(account_id):
    db.session.expire_all()
    return AppUser.query.filter_by(bazaar_account_id=account_id).first()


def main():
    tmp = tempfile.mkdtemp(prefix="chehre-v24-test-")
    static_folder = os.path.join(tmp, "static")
    os.makedirs(os.path.join(static_folder, "uploads"))
    app = Flask(__name__, static_folder=static_folder)
    app.config.update(
        TESTING=True,
        SECRET_KEY=SECRET,
        ADMIN_TOKEN="test-admin-token",
        SQLALCHEMY_DATABASE_URI="sqlite:///" + os.path.join(tmp, "test.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    app.register_blueprint(auth_bp, url_prefix="/api/v1")
    app.register_blueprint(content_bp, url_prefix="/api/v1")
    app.register_blueprint(admin_bp, url_prefix="/api/v1")

    with app.app_context():
        for table in db.metadata.tables.values():
            for col in table.columns:
                if col.primary_key and isinstance(col.type, BigInteger):
                    col.type = Integer()
        db.create_all()
        client = app.test_client()

        def public_settings():
            r = client.get("/api/v1/app/settings")
            assert r.status_code == 200, r.data
            return r.get_json()

        def bazaar_login(account_id, **extra):
            body = {"account_id": account_id}
            body.update(extra)
            r = client.post("/api/v1/auth/bazaar", json=body)
            assert r.status_code == 200, (r.status_code, r.data)
            return r.get_json()

        def otp_login(mobile, **extra):
            db.session.add(
                AppOtpCode(
                    mobile=mobile,
                    code_hash=generate_password_hash("123456"),
                    expires_at=datetime.datetime.utcnow()
                    + datetime.timedelta(minutes=5),
                )
            )
            db.session.commit()
            body = {"mobile": mobile, "code": "123456"}
            body.update(extra)
            r = client.post("/api/v1/auth/otp/verify", json=body)
            assert r.status_code == 200, (r.status_code, r.data)
            return r.get_json()

        def auth_h(token):
            return {"Authorization": "Bearer " + token}

        # ---------- ۱) پیش‌فرض امن تنظیمات + promo از slotهای فعلی ----------
        j = public_settings()
        check("defaults: retention paid off/0, free on/6",
              j["retention_paid_enabled"] == "0"
              and j["retention_paid_days"] == "0"
              and j["retention_free_enabled"] == "1"
              and j["retention_free_hours"] == "6", f"got {j}")
        check("defaults: welcome packet off, no fixed coins/text",
              j["welcome_packet_enabled"] == "0"
              and j["welcome_packet_coins"] == ""
              and j["welcome_packet_text"] == "", f"got {j}")
        items = j["promo_items"]
        check("promo legacy: two boxes from slot1_ad1/ad2",
              len(items) == 2
              and [i["type"] for i in items] == ["box", "box"]
              and [i["sort_order"] for i in items] == [1, 2]
              and items[0]["title"] == "اپ نورا", f"got {items}")
        check("promo legacy: web only first box active",
              items[0]["enabled_web"] is True
              and items[1]["enabled_web"] is False, f"got {items}")
        check("ad placement defaults: promo after trend 1, adivery after 4",
              j["promo_items_after_trend"] == "1"
              and j["adivery_after_trend"] == "4", f"got {j}")
        for key, value in (("promo_items_after_trend", "3"),
                           ("adivery_after_trend", "5")):
            r = client.patch("/api/v1/admin/settings", headers=ADMIN_H,
                             json={"key": key, "value": value})
            check(f"admin settings: {key}={value} saved",
                  r.status_code == 200, f"got {r.status_code} {r.data!r}")
        j = public_settings()
        check("ad placement: admin values served publicly",
              j["promo_items_after_trend"] == "3"
              and j["adivery_after_trend"] == "5", f"got {j}")
        for key, value in (("promo_items_after_trend", "0"),
                           ("promo_items_after_trend", "6"),
                           ("adivery_after_trend", "abc")):
            r = client.patch("/api/v1/admin/settings", headers=ADMIN_H,
                             json={"key": key, "value": value})
            check(f"admin settings: invalid {key}={value} rejected",
                  r.status_code == 400, f"got {r.status_code} {r.data!r}")
        set_setting("promo_items_after_trend", "99")
        set_setting("adivery_after_trend", "xyz")
        j = public_settings()
        check("ad placement: stored junk clamped/defaulted publicly",
              j["promo_items_after_trend"] == "5"
              and j["adivery_after_trend"] == "4", f"got {j}")
        del_setting("promo_items_after_trend")
        del_setting("adivery_after_trend")

        check("promo legacy: slot1 keys unchanged without promo key",
              j["slot1_ad1_enabled"] == "1"
              and j["slot1_ad2_enabled"] == "0", f"got {j}")

        set_setting("slot1_ad2_enabled", "1")
        set_setting("slot1_ad2_enabled_myket", "1")
        set_setting("slot1_ad2_title", "آویسا آرت")
        j = public_settings()
        check("promo legacy: second box from stored slot values",
              j["promo_items"][1]["title"] == "آویسا آرت"
              and j["promo_items"][1]["enabled_bazaar"] is True
              and j["promo_items"][1]["enabled_myket"] is True
              and j["promo_items"][1]["enabled_web"] is False,
              f"got {j['promo_items']}")

        # اعتبارسنجی تنظیمات ادمین
        for key, value in (("retention_paid_days", "-1"),
                           ("retention_free_hours", "abc"),
                           ("welcome_packet_coins", "1.5"),
                           ("welcome_packet_enabled", "maybe")):
            r = client.patch("/api/v1/admin/settings", headers=ADMIN_H,
                             json={"key": key, "value": value})
            check(f"admin settings: invalid {key} rejected",
                  r.status_code == 400, f"got {r.status_code} {r.data!r}")

        # ---------- ۲) eligible فقط کاربر جدید نسخه۲۴/وب و فعال ----------
        set_setting("welcome_packet_enabled", "1")
        set_setting("welcome_packet_coins", "25")
        set_setting("welcome_packet_text", "خوش آمدی")

        old = bazaar_login("acc-v23", app_version_code=23)
        check("eligible: new v23 user not eligible",
              old["is_new"] is True
              and old["welcome_packet"]["eligible"] is False, f"got {old}")
        old_again = bazaar_login("acc-v23", app_version_code=24)
        check("eligible: old user on v24 still not eligible",
              old_again["is_new"] is False
              and old_again["welcome_packet"]["eligible"] is False,
              f"got {old_again}")

        new24 = bazaar_login("acc-v24", app_version_code=24)
        check("eligible: new v24 user eligible with state",
              new24["is_new"] is True
              and new24["welcome_packet"] == {
                  "eligible": True, "claimed": False, "enabled": True,
                  "coins": 25, "text": "خوش آمدی"},
              f"got {new24}")
        check("login: refresh_token + entry_gift_enabled present",
              bool(new24.get("refresh_token"))
              and new24.get("entry_gift_enabled") is True, f"got {new24}")

        web = otp_login("09000000001", platform="web")
        check("eligible: new web user eligible",
              web["welcome_packet"]["eligible"] is True, f"got {web}")
        plain = otp_login("09000000002")
        check("eligible: new user without version not eligible",
              plain["welcome_packet"]["eligible"] is False, f"got {plain}")

        set_setting("welcome_packet_enabled", "0")
        disabled_signup = bazaar_login("acc-disabled", app_version_code=24)
        check("eligible: signup while disabled not eligible",
              disabled_signup["welcome_packet"]["eligible"] is False
              and disabled_signup["welcome_packet"]["enabled"] is False,
              f"got {disabled_signup}")
        set_setting("welcome_packet_enabled", "1")
        disabled_again = bazaar_login("acc-disabled", app_version_code=24)
        check("eligible: enabling later does not make old user eligible",
              disabled_again["welcome_packet"]["eligible"] is False,
              f"got {disabled_again}")

        set_setting("welcome_packet_coins", "0")
        zero_signup = bazaar_login("acc-zero", app_version_code=24)
        check("eligible: enabled with zero coins not eligible",
              zero_signup["welcome_packet"]["eligible"] is False
              and zero_signup["welcome_packet"]["enabled"] is False,
              f"got {zero_signup}")
        set_setting("welcome_packet_coins", "25")

        # ---------- ۳) claim یک‌بار / غیرفعال / فعال دوباره ----------
        u24 = user_by_bazaar("acc-v24")
        r = client.post("/api/v1/me/welcome-packet/claim",
                        headers=auth_h(new24["token"]))
        j = r.get_json() or {}
        check("claim: eligible user gets coins + balance",
              r.status_code == 200 and j.get("coins") == 25
              and j.get("balance") == 25, f"got {r.status_code} {j}")
        ledger = AppCoinLedger.query.filter_by(
            user_id=u24.id, reason="gift", ref_type="welcome_gift").all()
        check("claim: ledger gift/welcome_gift row",
              len(ledger) == 1 and ledger[0].delta == 25, f"got {ledger}")
        r = client.post("/api/v1/me/welcome-packet/claim",
                        headers=auth_h(new24["token"]))
        check("claim: second claim rejected, balance unchanged",
              r.status_code == 409 and balance_of(u24.id) == 25,
              f"got {r.status_code} {r.data!r}")

        r = client.post("/api/v1/me/welcome-packet/claim",
                        headers=auth_h(old_again["token"]))
        check("claim: not eligible rejected without coins",
              r.status_code == 403
              and balance_of(user_by_bazaar("acc-v23").id) == 0,
              f"got {r.status_code} {r.data!r}")

        second = bazaar_login("acc-v24-b", app_version_code=24)
        u_second = user_by_bazaar("acc-v24-b")
        set_setting("welcome_packet_enabled", "0")
        r = client.post("/api/v1/me/welcome-packet/claim",
                        headers=auth_h(second["token"]))
        db.session.expire_all()
        check("claim: disabled rejected, not claimed, no coins",
              r.status_code == 403 and balance_of(u_second.id) == 0
              and AppUser.query.get(u_second.id).welcome_packet_claimed_at
              is None, f"got {r.status_code} {r.data!r}")
        set_setting("welcome_packet_enabled", "1")
        set_setting("welcome_packet_coins", "0")
        r = client.post("/api/v1/me/welcome-packet/claim",
                        headers=auth_h(second["token"]))
        check("claim: zero coins rejected without coins",
              r.status_code == 403 and balance_of(u_second.id) == 0,
              f"got {r.status_code} {r.data!r}")
        set_setting("welcome_packet_coins", "25")
        r = client.post("/api/v1/me/welcome-packet/claim",
                        headers=auth_h(second["token"]))
        check("claim: re-enabled unclaimed user can claim",
              r.status_code == 200 and balance_of(u_second.id) == 25,
              f"got {r.status_code} {r.data!r}")

        # ---------- ۴) refresh و توکن قدیمی ----------
        payload = pyjwt.decode(new24["token"], SECRET, algorithms=["HS256"],
                               options={"verify_signature": False})
        now_ts = datetime.datetime.now(datetime.timezone.utc).timestamp()
        check("token v24: ver=24 and ~30d exp",
              payload.get("ver") == 24
              and 29 * 86400 < payload["exp"] - now_ts < 31 * 86400,
              f"got {payload}")
        db.session.expire_all()
        u24 = AppUser.query.get(u24.id)
        check("refresh: only sha256 hash + ~180d expiry stored",
              u24.refresh_token_hash
              == hashlib.sha256(
                  new24["refresh_token"].encode()).hexdigest()
              and u24.refresh_token_hash != new24["refresh_token"]
              and 178 < (u24.refresh_token_expires_at
                         - datetime.datetime.utcnow()).days <= 180,
              f"got {u24.refresh_token_hash} {u24.refresh_token_expires_at}")

        r = client.get("/api/v1/auth/me", headers=auth_h(new24["token"]))
        j = r.get_json() or {}
        check("me: masked mobile + welcome + balance + free credits",
              r.status_code == 200 and "mobile_masked" in j
              and j["welcome_packet"]["claimed"] is True
              and j["balance"] == 25
              and isinstance(j["free_image_credits"], int),
              f"got {j}")

        r = client.post("/api/v1/auth/refresh",
                        json={"refresh_token": new24["refresh_token"]})
        refreshed = r.get_json() or {}
        check("refresh: new access + rotating refresh",
              r.status_code == 200 and refreshed.get("token")
              and refreshed.get("refresh_token")
              and refreshed["refresh_token"] != new24["refresh_token"],
              f"got {r.status_code} {refreshed}")
        r = client.post("/api/v1/auth/refresh",
                        json={"refresh_token": new24["refresh_token"]})
        check("refresh: old refresh token rejected after rotation",
              r.status_code == 401, f"got {r.status_code}")
        r = client.post("/api/v1/auth/refresh",
                        json={"refresh_token": refreshed["refresh_token"]})
        check("refresh: rotated token works",
              r.status_code == 200, f"got {r.status_code} {r.data!r}")
        rotated2 = (r.get_json() or {}).get("refresh_token")
        db.session.expire_all()
        u24 = AppUser.query.get(u24.id)
        u24.refresh_token_expires_at = (
            datetime.datetime.utcnow() - datetime.timedelta(days=1))
        db.session.commit()
        r = client.post("/api/v1/auth/refresh",
                        json={"refresh_token": rotated2})
        check("refresh: expired refresh rejected",
              r.status_code == 401, f"got {r.status_code}")
        r = client.post("/api/v1/auth/refresh",
                        json={"refresh_token": "nope"})
        check("refresh: invalid refresh rejected",
              r.status_code == 401, f"got {r.status_code}")

        legacy_login = bazaar_login("acc-legacy")
        legacy_payload = pyjwt.decode(
            legacy_login["token"], SECRET, algorithms=["HS256"],
            options={"verify_signature": False})
        check("token legacy: no exp, no ver",
              "exp" not in legacy_payload and "ver" not in legacy_payload,
              f"got {legacy_payload}")
        legacy_user = user_by_bazaar("acc-legacy")
        expired_old = pyjwt.encode(
            {"sub": str(legacy_user.id),
             "exp": datetime.datetime.utcnow()
             - datetime.timedelta(days=10)},
            SECRET, algorithm="HS256")
        r = client.get("/api/v1/auth/me", headers=auth_h(expired_old))
        check("token legacy: expired old token still accepted",
              r.status_code == 200, f"got {r.status_code}")
        expired_v24 = pyjwt.encode(
            {"sub": str(legacy_user.id), "ver": 24,
             "exp": datetime.datetime.utcnow()
             - datetime.timedelta(days=1)},
            SECRET, algorithm="HS256")
        r = client.get("/api/v1/auth/me", headers=auth_h(expired_v24))
        check("token v24: expired ver=24 token rejected",
              r.status_code == 401, f"got {r.status_code}")
        admin_tok = pyjwt.encode(
            {"admin": True, "admin_user": "x",
             "exp": datetime.datetime.utcnow()
             + datetime.timedelta(days=1)},
            SECRET, algorithm="HS256")
        r = client.get("/api/v1/auth/me", headers=auth_h(admin_tok))
        check("token: admin token rejected on user auth",
              r.status_code == 401, f"got {r.status_code}")

        # ---------- ۵) promo legacy با ۲ و ۱ و ۰ باکس و بنر ----------
        def box(id_, order, title, bazaar=True, myket=False, web=False):
            return {"id": id_, "type": "box", "sort_order": order,
                    "enabled_bazaar": bazaar, "enabled_myket": myket,
                    "enabled_web": web, "title": title,
                    "body": "متن " + title, "icon_url": "",
                    "image_url": "", "bazaar_url": "bazaar://x",
                    "site_url": "https://example.ir",
                    "custom_button_title": "", "custom_button_url": "",
                    "button_title": "", "link_url": ""}

        banner = {"id": "b1", "type": "banner", "sort_order": 1,
                  "enabled_bazaar": True, "enabled_myket": True,
                  "enabled_web": True, "title": "بنر", "body": "",
                  "icon_url": "", "image_url": "https://example.ir/b.png",
                  "bazaar_url": "", "site_url": "",
                  "custom_button_title": "", "custom_button_url": "",
                  "button_title": "ببین", "link_url": "https://example.ir"}
        long_items = [banner, box("a", 2, "باکس الف"),
                      box("b", 3, "باکس ب", bazaar=False, myket=True),
                      box("c", 4, "باکس ج")]
        # متن بلند تا JSON از سقف VARCHAR(500) رد شود و تکه‌ای ذخیره شود.
        long_items[1]["body"] = "متن بلند " * 80
        r = client.patch(
            "/api/v1/admin/settings", headers=ADMIN_H,
            json={"key": "promo_items_json",
                  "value": json.dumps(long_items, ensure_ascii=False)})
        check("promo: admin saves long promo_items_json",
              r.status_code == 200, f"got {r.status_code} {r.data!r}")
        j = public_settings()
        check("promo: public promo_items sorted with banner first",
              [i["type"] for i in j["promo_items"]]
              == ["banner", "box", "box", "box"]
              and j["promo_items"][0]["button_title"] == "ببین",
              f"got {j['promo_items']}")
        check("promo legacy 2 boxes: banner excluded, third box excluded",
              j["slot1_ad1_title"] == "باکس الف"
              and j["slot1_ad1_enabled"] == "1"
              and j["slot1_ad1_enabled_myket"] == "0"
              and j["slot1_ad2_title"] == "باکس ب"
              and j["slot1_ad2_enabled"] == "0"
              and j["slot1_ad2_enabled_myket"] == "1",
              f"got {j}")
        r = client.get("/api/v1/admin/settings", headers=ADMIN_H)
        rows = {row["key"]: row["value"] for row in r.get_json()}
        check("promo: admin settings reassembles chunks, hides chunk keys",
              json.loads(rows["promo_items_json"])[1]["body"]
              == long_items[1]["body"]
              and not any(k.startswith("promo_items_json__")
                          for k in rows),
              f"got {sorted(rows)}")

        r = client.patch(
            "/api/v1/admin/settings", headers=ADMIN_H,
            json={"key": "promo_items_json",
                  "value": json.dumps([banner, box("only", 2, "تنها باکس")],
                                      ensure_ascii=False)})
        j = public_settings()
        check("promo legacy 1 box: second slot empty/off",
              r.status_code == 200
              and j["slot1_ad1_title"] == "تنها باکس"
              and j["slot1_ad2_title"] == ""
              and j["slot1_ad2_enabled"] == "0"
              and j["slot1_ad2_enabled_myket"] == "0", f"got {j}")

        r = client.patch(
            "/api/v1/admin/settings", headers=ADMIN_H,
            json={"key": "promo_items_json",
                  "value": json.dumps([banner], ensure_ascii=False)})
        j = public_settings()
        check("promo legacy 0 boxes: both slots empty/off, banner stays",
              r.status_code == 200 and len(j["promo_items"]) == 1
              and j["slot1_ad1_enabled"] == "0"
              and j["slot1_ad1_title"] == ""
              and j["slot1_ad2_enabled"] == "0"
              and j["slot1_ad2_title"] == "", f"got {j}")

        r = client.patch(
            "/api/v1/admin/settings", headers=ADMIN_H,
            json={"key": "promo_items_json", "value": "[]"})
        j = public_settings()
        check("promo: empty list stays empty (legacy not resurrected)",
              r.status_code == 200 and j["promo_items"] == []
              and j["slot1_ad1_enabled"] == "0", f"got {j}")
        del_setting("promo_items_json")

        # آپلود promo-image در static موقت
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
        r = client.post(
            "/api/v1/admin/promo-image", headers=ADMIN_H,
            data={"file": (io.BytesIO(png), "banner.png")},
            content_type="multipart/form-data")
        j = r.get_json() or {}
        uploaded = os.path.join(
            static_folder, "ad-icons",
            os.path.basename(j.get("url", "")))
        check("promo-image: unique file in ad-icons + url returned",
              r.status_code == 200
              and j.get("url", "").startswith(
                  "https://chehre.inourai.ir/static/ad-icons/promo-")
              and os.path.isfile(uploaded),
              f"got {r.status_code} {j}")
        r = client.post(
            "/api/v1/admin/promo-image",
            data={"file": (io.BytesIO(png), "banner.png")},
            content_type="multipart/form-data")
        check("promo-image: admin auth required",
              r.status_code in (401, 403), f"got {r.status_code}")

        # ---------- ۶) پوش عکس ----------
        payload = fcm_svc._message_payload(
            "tok", "T", "B", "https://example.ir/p.png")
        check("fcm: image in data.image_url and notification.image",
              payload["message"]["data"]["image_url"]
              == "https://example.ir/p.png"
              and payload["message"]["notification"]["image"]
              == "https://example.ir/p.png", f"got {payload}")
        payload = fcm_svc._message_payload("tok", "T", "B")
        check("fcm: without image data-only as before",
              "notification" not in payload["message"]
              and "image_url" not in payload["message"]["data"],
              f"got {payload}")

        captured = []

        class FakeResp:
            status_code = 200

            def json(self):
                return {}

        class FakeSession:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def post(self, url, headers=None, json=None, timeout=None):
                captured.append(json)
                return FakeResp()

        with mock.patch.object(
                fcm_svc, "_load_service_account",
                return_value=("proj", "a@b", "key")), \
                mock.patch.object(
                    fcm_svc, "_get_access_token", return_value="at"), \
                mock.patch.object(
                    fcm_svc.requests, "Session", FakeSession):
            fcm_svc.send_push_multicast(
                ["tok1"], "T", "B", image_url="https://example.ir/x.png")
        check("fcm multicast: explicit image_url passed to payload",
              captured and captured[0]["message"]["notification"]["image"]
              == "https://example.ir/x.png", f"got {captured}")

        # روت اعلان: image_url در رکورد ذخیره و FCM از رکورد می‌خواند
        # (تسک Celery موجود فقط job_id/title/body می‌گیرد).
        from app import worker as worker_mod

        sent_tasks = []
        with mock.patch.object(fcm_svc, "ensure_configured",
                               return_value=None), \
                mock.patch.object(
                    worker_mod.celery_app, "send_task",
                    side_effect=lambda *a, **k: sent_tasks.append((a, k))):
            r = client.post(
                "/api/v1/admin/notifications/send", headers=ADMIN_H,
                json={"title": "عنوان عکس‌دار", "body": "متن",
                      "image_url": "https://example.ir/push.png"})
        j = r.get_json() or {}
        db.session.expire_all()
        row = AppNotificationSend.query.filter_by(
            job_id=j.get("job_id")).first()
        check("push route: image_url stored on send record + queued",
              r.status_code == 202 and row is not None
              and row.image_url == "https://example.ir/push.png"
              and len(sent_tasks) == 1,
              f"got {r.status_code} {j} {sent_tasks}")
        captured.clear()
        with mock.patch.object(
                fcm_svc, "_load_service_account",
                return_value=("proj", "a@b", "key")), \
                mock.patch.object(
                    fcm_svc, "_get_access_token", return_value="at"), \
                mock.patch.object(
                    fcm_svc.requests, "Session", FakeSession):
            fcm_svc.send_push_multicast(["tok2"], "عنوان عکس‌دار", "متن")
        check("fcm multicast: image resolved from send record",
              captured and captured[0]["message"]["data"]["image_url"]
              == "https://example.ir/push.png", f"got {captured}")
        r = client.get("/api/v1/admin/notifications/" + j["job_id"],
                       headers=ADMIN_H)
        check("push status: image_url in admin record",
              (r.get_json() or {}).get("image_url")
              == "https://example.ir/push.png", f"got {r.data!r}")

        # ---------- ۷) cleanup پولی/رایگان در پوشه‌ی موقت ----------
        model = AppModel(kind="image", name="m", provider="p",
                         capability="edit_image")
        db.session.add(model)
        db.session.commit()
        owner = user_by_bazaar("acc-v24")
        seq = [0]

        def make_gen(age, paid=False, gallery=None):
            seq[0] += 1
            name = f"gen{seq[0]}.jpg"
            path = os.path.join(static_folder, "uploads", name)
            with open(path, "wb") as fh:
                fh.write(b"x")
            gen = AppGeneration(
                user_id=owner.id, kind="image", model_id=model.id,
                output_url="https://chehre.inourai.ir/static/uploads/"
                + name,
                status="done",
                completed_at=datetime.datetime.utcnow() - age,
            )
            db.session.add(gen)
            db.session.commit()
            if paid:
                db.session.add(AppCoinLedger(
                    user_id=owner.id, delta=-10, reason="spend",
                    ref_type="generation", ref_id=gen.id))
                db.session.commit()
            if gallery:
                db.session.add(AppGallery(
                    user_id=owner.id, generation_id=gen.id,
                    image_url=gen.output_url, status=gallery,
                    created_at=datetime.datetime.utcnow() - age))
                db.session.commit()
            return gen.id, path

        def gen_state(gen_id, path):
            db.session.expire_all()
            gen = AppGeneration.query.get(gen_id)
            return gen.output_url, os.path.exists(path)

        set_setting("cleanup_free_images_cutoff",
                    (datetime.datetime.utcnow()
                     - datetime.timedelta(days=365)).isoformat())
        for key in ("retention_paid_enabled", "retention_paid_days",
                    "retention_free_enabled", "retention_free_hours"):
            del_setting(key)

        free_old = make_gen(datetime.timedelta(hours=7))
        paid_old = make_gen(datetime.timedelta(days=100), paid=True)
        result = cleanup_svc.cleanup_expired_free_images()
        check("cleanup defaults: free 7h deleted, paid kept, paid_* keys",
              result["deleted"] == 1 and result["paid_deleted"] == 0
              and "paid_examined" in result and "paid_skipped" in result
              and gen_state(*free_old) == (None, False)
              and gen_state(*paid_old)[1] is True,
              f"got {result}")

        # چهار حالت صفر/خاموش: هیچ حذفی در آن بخش
        free_old2 = make_gen(datetime.timedelta(hours=7))
        set_setting("retention_free_enabled", "1")
        set_setting("retention_free_hours", "0")
        set_setting("retention_paid_enabled", "1")
        set_setting("retention_paid_days", "0")
        result = cleanup_svc.cleanup_expired_free_images()
        check("cleanup zero: free hours 0 + paid days 0 delete nothing",
              result["deleted"] == 0 and result["paid_deleted"] == 0
              and gen_state(*free_old2)[1] is True
              and gen_state(*paid_old)[1] is True, f"got {result}")
        set_setting("retention_free_enabled", "0")
        set_setting("retention_free_hours", "6")
        set_setting("retention_paid_enabled", "0")
        set_setting("retention_paid_days", "45")
        result = cleanup_svc.cleanup_expired_free_images()
        check("cleanup off: free off + paid off delete nothing",
              result["deleted"] == 0 and result["paid_deleted"] == 0
              and gen_state(*free_old2)[1] is True
              and gen_state(*paid_old)[1] is True, f"got {result}")

        set_setting("retention_free_enabled", "1")
        result = cleanup_svc.cleanup_expired_free_images()
        check("cleanup: free re-enabled deletes free only",
              result["deleted"] == 1 and result["paid_deleted"] == 0
              and gen_state(*free_old2) == (None, False)
              and gen_state(*paid_old)[1] is True, f"got {result}")

        paid_gallery = make_gen(datetime.timedelta(days=100), paid=True,
                                gallery="approved")
        paid_young = make_gen(datetime.timedelta(days=10), paid=True)
        free_gallery = make_gen(datetime.timedelta(hours=7),
                                gallery="pending")
        set_setting("retention_paid_enabled", "1")
        result = cleanup_svc.cleanup_expired_free_images()
        check("cleanup paid: old paid deleted, gallery/young kept",
              result["paid_deleted"] == 1
              and gen_state(*paid_old) == (None, False)
              and gen_state(*paid_gallery)[1] is True
              and gen_state(*paid_young)[1] is True,
              f"got {result}")
        check("cleanup gallery: old free pending gallery deleted",
              result["gallery_deleted"] >= 1
              and gen_state(*free_gallery) == (None, False),
              f"got {result}")

        # cutoff fail-safe فقط برای رایگان؛ پولی مستقل کار می‌کند
        del_setting("cleanup_free_images_cutoff")
        free_old3 = make_gen(datetime.timedelta(hours=7))
        paid_old2 = make_gen(datetime.timedelta(days=100), paid=True)
        result = cleanup_svc.cleanup_expired_free_images()
        check("cleanup cutoff missing: free kept, paid still deleted",
              result["cutoff"] is None and result["deleted"] == 0
              and result["paid_deleted"] == 1
              and gen_state(*free_old3)[1] is True
              and gen_state(*paid_old2) == (None, False),
              f"got {result}")

        # ---------- ۸) ادمین + migration ----------
        admin_html = open(
            os.path.join(os.path.dirname(__file__), "..", "app",
                         "static", "admin.html"),
            encoding="utf-8").read()
        for fid in ("s-retention-paid-enabled", "s-retention-paid-days",
                    "s-retention-free-enabled", "s-retention-free-hours",
                    "s-welcome-packet-enabled", "s-welcome-packet-coins",
                    "s-welcome-packet-text", "promo-items-list", "promo-after-trend",
                    "s2-after-trend",
                    "n-image", "n-image-file"):
            check(f"admin html: has #{fid}", f'id="{fid}"' in admin_html)
        for fn in ("saveRetentionSettings", "saveWelcomePacketSettings",
                   "savePromoItems", "addPromoItem", "uploadPromoImage",
                   "uploadPushImage", "promo_items_json",
                   "/admin/promo-image"):
            check(f"admin html: has {fn}", fn in admin_html)

        migration = open(
            os.path.join(os.path.dirname(__file__), "..",
                         "migration-v24.sql"), encoding="utf-8").read()
        alters = [line for line in migration.splitlines()
                  if line.strip().upper().startswith("ALTER TABLE")]
        check("migration: only ADD COLUMN alters",
              len(alters) == 5
              and all("ADD COLUMN" in line.upper() for line in alters),
              f"got {alters}")

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())

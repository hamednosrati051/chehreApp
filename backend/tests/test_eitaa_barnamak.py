"""ChehreSaz: برنامک ایتا — ورود با Init Data + زیبال جدا‌ی برنامک.

اجرا (از ریشه‌ی ریپو):
    /tmp/chehre-test-venv/bin/python backend/tests/test_eitaa_barnamak.py

سبک مثل tests/test_gift_timeout.py: اسکریپت مستقل، بدون pytest،
با SQLite در حافظه (TestConfig) و assertهای شمارش‌شده. هیچ سرویس
خارجی صدا زده نمی‌شود: zibal_svc.create_payment mock است و توکن
برنامه فقط یک مقدار تستی ساختگی است — هرگز به پوشه‌ی
static/uploads واقعی دست نمی‌زنیم.

توجه: امضای Init Data طبق مستندات رسمی ایتا ساخته می‌شود
(developer.eitaa.com/docs/Develop/AuthorizationViaHash) و مثال
رسمی همان صفحه هم به‌عنوان بردار تست بررسی می‌شود.

پوشش:
- validator: معتبر / hash خراب / auth_date کهنه / آینده‌ی دور /
  بدون user / بدون hash / توکن خالی (fail-closed).
- ورود: بدون توکن برنامه ۵۰۳ و بدون ساخت کاربر؛ نامعتبر ۴۰۱؛
  معتبر کاربر + هدیه‌ی ورود می‌سازد؛ ورود دوم همان کاربر است
  (is_new=False) و هدیه دوباره داده نمی‌شود؛ هدیه‌ی خاموش یعنی
  کاربر جدید بدون هدیه؛ کاربر مسدود توکن می‌گیرد ولی require_auth
  ردش می‌کند (مثل مسیر بازار).
- زیبال برنامک: فلگ جدا خاموش یعنی ۴۰۳ (با zibal_enabled خاموش
  پک)؛ فلگ روشن + کاربر ایتایی خرید source='eitaa' می‌سازد؛
  کاربر غیرایتایی با store=eitaa رد می‌شود؛ مسیر بازار دست‌نخورده
  (پک خاموش ۴۰۳، پک روشن خرید source=NULL)؛ ردیف pending اپ و
  برنامک جای هم استفاده نمی‌شوند؛ فلگ جدا مقدارهای پک در
  /coins/packs را عوض نمی‌کند.
- کالبک: پانویس موفقیت خرید برنامک «به ایتا برگردید» است و خرید
  اپ همان متن قبلی را می‌بیند.
"""

import hashlib
import hmac
import json
import os
import sys
import time
from urllib.parse import urlencode

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AppCoinPack, AppPurchase, AppSetting, AppUser  # noqa: E402
from app.routes import _token_for  # noqa: E402
from app.services import eitaa as eitaa_svc  # noqa: E402
from app.services import zibal as zibal_svc  # noqa: E402

PASSED = 0
FAILED = 0

# فقط مقدار ساختگی تست؛ توکن واقعی برنامه هرگز در کد/تست نمی‌آید.
TEST_TOKEN = "test-eitaa-program-token"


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
    ZIBAL_MERCHANT = "test-merchant"
    # اول خالی است تا fail-closed (۵۰۳) تست شود؛ بعد در تست ست می‌شود.
    EITAA_PROGRAM_TOKEN = ""
    EITAA_INITDATA_MAX_AGE_SECONDS = 3600


def _sign(fields, token=TEST_TOKEN):
    """Init Data را طبق مستندات رسمی ایتا امضا می‌کند."""
    data_check_string = "\n".join(
        "{}={}".format(key, fields[key]) for key in sorted(fields)
    )
    secret_key = hmac.new(
        b"WebAppData", token.encode("utf-8"), hashlib.sha256
    ).digest()
    fields = dict(fields)
    fields["hash"] = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return urlencode(fields)


def _init_data(user_id=12345, auth_date=None, first_name="حامد",
               last_name="تست"):
    if auth_date is None:
        auth_date = int(time.time())
    return _sign({
        "auth_date": str(auth_date),
        "query_id": "test-query",
        "user": json.dumps(
            {"id": user_id, "first_name": first_name,
             "last_name": last_name, "username": "testuser"},
            ensure_ascii=False,
        ),
    })


def _set_setting(key, value):
    row = AppSetting.query.get(key)
    if row:
        row.value = value
    else:
        db.session.add(AppSetting(key=key, value=value))
    db.session.commit()


def _validator_checks():
    now = int(time.time())
    parsed = eitaa_svc.validate_init_data(_init_data(), TEST_TOKEN, 3600)
    check("validator: valid init_data accepted", parsed is not None)
    check("validator: user dict parsed with id",
          parsed is not None and parsed["user"]["id"] == 12345,
          f"got {parsed}")
    check("validator: auth_date returned as int",
          parsed is not None and isinstance(parsed["auth_date"], int))

    # مثال رسمی مستندات ایتا (AuthorizationViaHash): همان ورودی و
    # توکن نمونه‌ی صفحه باید دقیقاً پذیرفته شود؛ auth_date مثال
    # قدیمی است، پس سقف تازگی در این چک بزرگ گرفته می‌شود.
    official = (
        "auth_date=1709144340"
        "&device_id=5d41402abc4b2a76b9719d911017c592"
        "&chat_instance=-3788475317572404878"
        "&chat_type=private"
        "&user=%7B%22id%22%3A279058397%2C%22first_name%22%3A%22"
        "%D9%85%D9%87%D8%AF%DB%8C%22%2C%22last_name%22%3A%22"
        "%D9%87%D8%A7%D8%B4%D9%85%DB%8C%22%2C%22language_code%22"
        "%3A%22fa%22%2C%22allows_write_to_pm%22%3Atrue%7D"
        "&hash=c3bb1efcada7b75eec382110554ab07e57622e982a72cac38ba3e64f51d40bb9"
    )
    official_parsed = eitaa_svc.validate_init_data(
        official,
        "5768337691:AAGDAe6rjxu1cUgxK4BizYi--Utc3J9v5AU",
        10 ** 10,
    )
    check("validator: official Eitaa docs example accepted",
          official_parsed is not None
          and official_parsed["user"]["id"] == 279058397,
          f"got {official_parsed}")

    tampered = _init_data().replace("12345", "99999")
    check("validator: tampered user (bad hash) rejected",
          eitaa_svc.validate_init_data(tampered, TEST_TOKEN, 3600) is None)
    check("validator: wrong token rejected",
          eitaa_svc.validate_init_data(
              _init_data(), "other-token", 3600) is None)
    check("validator: stale auth_date rejected",
          eitaa_svc.validate_init_data(
              _init_data(auth_date=now - 7200), TEST_TOKEN, 3600) is None)
    check("validator: far-future auth_date rejected",
          eitaa_svc.validate_init_data(
              _init_data(auth_date=now + 1000), TEST_TOKEN, 3600) is None)
    no_user = _sign({"auth_date": str(now), "query_id": "x"})
    check("validator: missing user rejected",
          eitaa_svc.validate_init_data(no_user, TEST_TOKEN, 3600) is None)
    no_id = _sign({
        "auth_date": str(now),
        "user": json.dumps({"first_name": "x"}),
    })
    check("validator: user without id rejected",
          eitaa_svc.validate_init_data(no_id, TEST_TOKEN, 3600) is None)
    check("validator: missing hash rejected",
          eitaa_svc.validate_init_data(
              urlencode({"auth_date": str(now),
                         "user": json.dumps({"id": 1})}),
              TEST_TOKEN, 3600) is None)
    check("validator: empty token fail-closed",
          eitaa_svc.validate_init_data(_init_data(), "", 3600) is None)
    check("validator: empty init_data rejected",
          eitaa_svc.validate_init_data("", TEST_TOKEN, 3600) is None)


def main():
    _validator_checks()

    app = create_app(TestConfig)
    with app.app_context():
        from sqlalchemy import BigInteger, Integer

        for _table in db.metadata.tables.values():
            for _col in _table.columns:
                if _col.primary_key and isinstance(_col.type, BigInteger):
                    _col.type = Integer()
        db.create_all()
        client = app.test_client()

        # --- ورود: بدون توکن برنامه، fail-closed ---
        resp = client.post("/api/v1/auth/eitaa",
                           json={"init_data": _init_data()})
        check("auth: no program token -> 503", resp.status_code == 503,
              f"got {resp.status_code}")
        check("auth: 503 error body",
              resp.get_json() == {"error": "eitaa not configured"},
              f"got {resp.get_json()}")
        check("auth: no user created while unconfigured",
              AppUser.query.count() == 0)

        app.config["EITAA_PROGRAM_TOKEN"] = TEST_TOKEN

        resp = client.post("/api/v1/auth/eitaa",
                           json={"init_data": _init_data().replace(
                               "12345", "99999")})
        check("auth: invalid init_data -> 401", resp.status_code == 401,
              f"got {resp.status_code}")
        check("auth: invalid init_data creates no user",
              AppUser.query.count() == 0)
        resp = client.post("/api/v1/auth/eitaa", json={})
        check("auth: missing init_data -> 401", resp.status_code == 401,
              f"got {resp.status_code}")

        # --- ورود معتبر: ساخت کاربر + هدیه‌ی ورود ---
        resp = client.post("/api/v1/auth/eitaa",
                           json={"init_data": _init_data()})
        body = resp.get_json() or {}
        check("auth: valid -> 200", resp.status_code == 200,
              f"got {resp.status_code} {body}")
        check("auth: valid is_new True", body.get("is_new") is True)
        check("auth: valid returns token", bool(body.get("token")))
        user = AppUser.query.filter_by(eitaa_user_id="12345").first()
        check("auth: user stored by eitaa_user_id", user is not None)
        check("auth: mobile is None", user is not None and user.mobile is None)
        check("auth: store is eitaa",
              user is not None and user.store == "eitaa")
        check("auth: name from first+last",
              user is not None and user.name == "حامد تست",
              f"got {user.name if user else None}")
        check("auth: entry gift granted once (1 free image)",
              user is not None and user.free_image_credits == 1)
        check("auth: free voice credits 0",
              user is not None and user.free_voice_credits == 0)
        eitaa_token = body.get("token")
        resp = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {eitaa_token}"})
        check("auth: issued token passes require_auth",
              resp.status_code == 200, f"got {resp.status_code}")

        # --- ورود دوم: همان کاربر، هدیه دوباره داده نمی‌شود ---
        user.free_image_credits = 0  # هدیه مصرف شده
        db.session.commit()
        resp = client.post(
            "/api/v1/auth/eitaa",
            json={"init_data": _init_data(first_name="نام",
                                          last_name="دیگر")})
        body = resp.get_json() or {}
        db.session.expire_all()
        user = AppUser.query.filter_by(eitaa_user_id="12345").first()
        check("auth: second login 200 is_new False",
              resp.status_code == 200 and body.get("is_new") is False,
              f"got {resp.status_code} {body}")
        check("auth: second login same single user",
              AppUser.query.filter_by(eitaa_user_id="12345").count() == 1)
        check("auth: gift not re-granted",
              user.free_image_credits == 0,
              f"got {user.free_image_credits}")
        check("auth: name not overwritten", user.name == "حامد تست")
        check("auth: store not overwritten", user.store == "eitaa")
        check("auth: last_login_at set", user.last_login_at is not None)

        # --- هدیه‌ی ورود خاموش: کاربر جدید بدون هدیه ---
        _set_setting("entry_gift_enabled", "0")
        resp = client.post("/api/v1/auth/eitaa",
                           json={"init_data": _init_data(user_id=777)})
        no_gift = AppUser.query.filter_by(eitaa_user_id="777").first()
        check("auth: gift disabled -> new user free_image_credits 0",
              resp.status_code == 200 and no_gift is not None
              and no_gift.free_image_credits == 0,
              f"got {resp.status_code}")
        _set_setting("entry_gift_enabled", "1")

        # --- کاربر مسدود: توکن می‌گیرد، require_auth رد می‌کند ---
        user.status = "blocked"
        db.session.commit()
        resp = client.post("/api/v1/auth/eitaa",
                           json={"init_data": _init_data()})
        blocked_token = (resp.get_json() or {}).get("token")
        check("auth: blocked user still issued token (like bazaar)",
              resp.status_code == 200 and bool(blocked_token),
              f"got {resp.status_code}")
        resp = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {blocked_token}"})
        check("auth: blocked user rejected by require_auth",
              resp.status_code == 401, f"got {resp.status_code}")
        user.status = "active"
        db.session.commit()
        eitaa_headers = {"Authorization": f"Bearer {_token_for(user)}"}

        # --- آماده‌سازی پک‌ها و کاربر غیرایتایی ---
        pack_off = AppCoinPack(
            id=9101, name="pack-off", coins=10, price_toman=50000,
            bazaar_sku="sku-off", is_active=True,
            zibal_enabled=False, myket_zibal_enabled=False)
        pack_on = AppCoinPack(
            id=9102, name="pack-on", coins=20, price_toman=90000,
            bazaar_sku="sku-on", is_active=True,
            zibal_enabled=True, myket_zibal_enabled=False)
        app_user = AppUser(
            id=9001, mobile="09120000009", free_image_credits=0,
            free_voice_credits=0, store="bazaar")
        db.session.add_all([pack_off, pack_on, app_user])
        db.session.commit()
        app_headers = {"Authorization": f"Bearer {_token_for(app_user)}"}

        create_calls = []

        def _fake_create_payment(amount_irr, callback_url, metadata):
            create_calls.append((amount_irr, metadata.get("purchase_id")))
            return (f"track-{len(create_calls)}",
                    f"https://fake.local/pay/{len(create_calls)}")

        orig_create = zibal_svc.create_payment
        zibal_svc.create_payment = _fake_create_payment
        try:
            # --- فلگ جدا خاموش (کلید نیست): ۴۰۳ ---
            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_off.id, "store": "eitaa"},
                headers=eitaa_headers)
            check("zibal eitaa: flag absent -> 403",
                  resp.status_code == 403, f"got {resp.status_code}")
            check("zibal eitaa: flag off creates no purchase",
                  AppPurchase.query.count() == 0)

            packs = client.get("/api/v1/coins/packs").get_json()
            by_id = {p["id"]: p for p in packs}
            check("packs: zibal_enabled False before flag",
                  by_id[pack_off.id]["zibal_enabled"] is False)

            _set_setting("zibal_enabled_eitaa", "1")

            packs = client.get("/api/v1/coins/packs").get_json()
            by_id = {p["id"]: p for p in packs}
            check("packs: eitaa flag does not change pack zibal_enabled",
                  by_id[pack_off.id]["zibal_enabled"] is False
                  and by_id[pack_on.id]["zibal_enabled"] is True)
            check("packs: eitaa flag does not change myket_zibal_enabled",
                  by_id[pack_off.id]["myket_zibal_enabled"] is False
                  and by_id[pack_on.id]["myket_zibal_enabled"] is False)

            # --- کاربر غیرایتایی با store=eitaa: ۴۰۳ ---
            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_off.id, "store": "eitaa"},
                headers=app_headers)
            check("zibal eitaa: non-eitaa user -> 403",
                  resp.status_code == 403, f"got {resp.status_code}")
            check("zibal eitaa: non-eitaa user creates no purchase",
                  AppPurchase.query.count() == 0)

            # --- فلگ روشن + کاربر ایتایی: خرید برنامک، پک خاموش هم ---
            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_off.id, "store": "eitaa"},
                headers=eitaa_headers)
            body = resp.get_json() or {}
            check("zibal eitaa: flag on + eitaa user -> 201",
                  resp.status_code == 201,
                  f"got {resp.status_code} {body}")
            purchase = AppPurchase.query.get(body.get("purchase_id"))
            check("zibal eitaa: purchase source='eitaa'",
                  purchase is not None and purchase.source == "eitaa")
            check("zibal eitaa: purchase gateway='zibal'",
                  purchase is not None and purchase.gateway == "zibal")
            check("zibal eitaa: track id stored",
                  purchase is not None and bool(purchase.zibal_track_id))
            eitaa_purchase_id = purchase.id
            eitaa_track = purchase.zibal_track_id

            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_off.id, "store": "eitaa"},
                headers=eitaa_headers)
            check("zibal eitaa: repeat reuses pending (200, same id)",
                  resp.status_code == 200
                  and (resp.get_json() or {}).get("purchase_id")
                  == eitaa_purchase_id,
                  f"got {resp.status_code} {resp.get_json()}")
            check("zibal eitaa: repeat makes no new gateway call",
                  len(create_calls) == 1, f"got {create_calls}")

            # --- مسیر بازار دست‌نخورده: پک خاموش بدون store یعنی ۴۰۳ ---
            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_off.id},
                headers=app_headers)
            check("zibal bazaar: pack zibal_enabled False -> 403",
                  resp.status_code == 403, f"got {resp.status_code}")

            # --- جدایی ردیف pending اپ و برنامک (هر دو جهت) ---
            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_on.id, "store": "eitaa"},
                headers=eitaa_headers)
            eitaa_on_id = (resp.get_json() or {}).get("purchase_id")
            check("zibal eitaa: pack_on eitaa purchase 201",
                  resp.status_code == 201, f"got {resp.status_code}")

            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_on.id},
                headers=eitaa_headers)
            app_path_id = (resp.get_json() or {}).get("purchase_id")
            app_path = AppPurchase.query.get(app_path_id)
            check("zibal bazaar: pack zibal_enabled True -> 201 new row",
                  resp.status_code == 201 and app_path_id != eitaa_on_id,
                  f"got {resp.status_code} {resp.get_json()}")
            check("zibal bazaar: purchase source is NULL",
                  app_path is not None and app_path.source is None)
            check("zibal bazaar: purchase gateway='zibal'",
                  app_path is not None and app_path.gateway == "zibal")

            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_on.id, "store": "eitaa"},
                headers=eitaa_headers)
            check("zibal eitaa: reuses eitaa pending, not app pending",
                  resp.status_code == 200
                  and (resp.get_json() or {}).get("purchase_id")
                  == eitaa_on_id,
                  f"got {resp.status_code} {resp.get_json()}")

            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_on.id},
                headers=app_headers)
            bazaar_purchase = AppPurchase.query.get(
                (resp.get_json() or {}).get("purchase_id"))
            check("zibal bazaar: app user pack_on -> 201 source NULL",
                  resp.status_code == 201 and bazaar_purchase is not None
                  and bazaar_purchase.source is None,
                  f"got {resp.status_code} {resp.get_json()}")

            # --- فلگ دوباره خاموش: حتی با pending موجود ۴۰۳ ---
            _set_setting("zibal_enabled_eitaa", "0")
            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_off.id, "store": "eitaa"},
                headers=eitaa_headers)
            check("zibal eitaa: flag set 0 -> 403",
                  resp.status_code == 403, f"got {resp.status_code}")
            _set_setting("zibal_enabled_eitaa", "true")
            resp = client.post(
                "/api/v1/coins/purchases/zibal",
                json={"pack_id": pack_off.id, "store": "eitaa"},
                headers=eitaa_headers)
            check("zibal eitaa: flag 'true' also enables (reuses pending)",
                  resp.status_code == 200, f"got {resp.status_code}")
        finally:
            zibal_svc.create_payment = orig_create

        # --- کالبک: پانویس موفقیت برنامک در برابر اپ ---
        purchase = AppPurchase.query.get(eitaa_purchase_id)
        purchase.status = "verified"
        bazaar_purchase.status = "verified"
        db.session.commit()

        resp = client.get(
            f"/api/v1/coins/purchases/zibal/callback?trackId={eitaa_track}")
        html = resp.get_data(as_text=True)
        check("callback: eitaa success footer returns to Eitaa",
              resp.status_code == 200 and "به ایتا برگردید" in html,
              f"got {resp.status_code}")
        check("callback: eitaa success footer has no app text",
              "به اپ چهره‌ساز برگردید" not in html)

        resp = client.get(
            "/api/v1/coins/purchases/zibal/callback?trackId="
            + bazaar_purchase.zibal_track_id)
        html = resp.get_data(as_text=True)
        check("callback: app success footer unchanged",
              resp.status_code == 200
              and "به اپ چهره‌ساز برگردید" in html,
              f"got {resp.status_code}")
        check("callback: app success footer has no eitaa text",
              "به ایتا برگردید" not in html)

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())

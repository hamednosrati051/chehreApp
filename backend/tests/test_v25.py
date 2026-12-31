"""نسخه‌ی ۲۵ — تازه‌شدن نسخه/منبع + چندعکسی تا ۴ عکس (بک‌اند/وب/ادمین).

- ثبت توکن دستگاه app_version_code و store می‌گیرد؛ هر اجرا ردیف و
  کاربر را تازه می‌کند؛ اپ قدیمی بدون این فیلدها مثل قبل ثبت می‌شود
  و مقدار قبلی پاک نمی‌شود.
- ثبت فعالیت وب (POST /activity) ردیف «وب» با آخرین فعالیت می‌سازد
  و آن ردیف هرگز برای پوش انتخاب نمی‌شود.
- ادمین: نشست‌ها نسخه و استور کنار آخرین فعالیت دارند.
- عکس سفارشی و دنیاها input_urls تا ۴ عکس می‌پذیرند، input_url قدیمی سازگار
  است، بیشتر از ۴ رد می‌شود و سکه کم نمی‌شود؛ ورکر همه‌ی عکس‌ها را
  به مدل می‌دهد، clause حفظ چهره‌ی هر شخص جداست و مهلت مدل اصلی
  چندعکسی از ۱۵۰ بیشتر و زیر سقف سویپر (۲۵۰) است؛ تک‌عکس همان ۱۵۰.
- Banana چندعکس را در image_urls می‌فرستد و اگر رد شد با عکس اول
  دوباره امتحان می‌کند؛ CheapestImagen همه‌ی عکس‌ها را می‌فرستد و
  مهلت ورکر را سقف ۱۵۰ نمی‌کند.

اجرا:
    python tests/test_v25.py

فقط دیتابیس موقت SQLite و فایل‌های موقت؛ هیچ تماس بیرونی/پولی و
هیچ دست‌زدنی به static/uploads واقعی نیست.
"""

import base64
import datetime
import io
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    AppCoinBalance,
    AppDeviceToken,
    AppGeneration,
    AppModel,
    AppOtpCode,
    AppSetting,
    AppUser,
    AppWorld,
)
import app.worker as worker_mod  # noqa: E402
from app.services import image as image_mod  # noqa: E402
from app.services import storage as storage_mod  # noqa: E402

PASSED = 0
FAILED = 0
PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


def check(name, cond, extra=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  ok: {name}")
    else:
        FAILED += 1
        print(f"  FAIL: {name} {extra}")


_NEXT_ID = [5000]


def next_id():
    _NEXT_ID[0] += 1
    return _NEXT_ID[0]


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    TESTING = True
    ADMIN_TOKEN = "test-admin-token"
    SECRET_KEY = "test-secret-for-provider-input"


def _auth(client, token, path, method="GET", body=None):
    return client.open(
        "/api/v1" + path,
        method=method,
        json=body,
        headers={"Authorization": f"Bearer {token}"},
    )


def _otp_login(client, mobile, code="123456"):
    db.session.add(
        AppOtpCode(
            id=next_id(),
            mobile=mobile,
            code_hash=generate_password_hash(code),
            expires_at=datetime.datetime.utcnow()
            + datetime.timedelta(minutes=10),
        )
    )
    db.session.commit()
    r = client.post(
        "/api/v1/auth/otp/verify", json={"mobile": mobile, "code": code}
    )
    assert r.status_code == 200, f"otp verify failed: {r.status_code}"
    return r.get_json()["token"]


def _set_setting(key, value):
    row = AppSetting.query.get(key)
    if row:
        row.value = value
    else:
        db.session.add(AppSetting(key=key, value=value))
    db.session.commit()


def _make_model(name, provider_type="openai_compat"):
    m = AppModel(
        id=next_id(),
        kind="image",
        name=name,
        slug=f"m-{next_id()}",
        provider="test",
        base_url="https://fake.local/v1",
        provider_type=provider_type,
        provider_model_name=name,
        capability="edit_image",
        is_active=True,
        config_json={"__provider__": {"api_key": "fake-key"}},
    )
    db.session.add(m)
    db.session.commit()
    return m


def _run_worker(test_app, gen_id, script):
    """process_image_job با mock؛ برمی‌گرداند (calls, downloads)."""
    import app as app_pkg

    calls = []
    downloads = []
    tmp_files = []

    def _fake_edit(model, path, prompt, timeout=None, free_generation=False):
        calls.append((model.id, path, prompt, timeout))
        action = script.pop(0)
        if isinstance(action, Exception):
            raise action
        return {"b64_json": PNG_B64}

    def _fake_dl(url):
        downloads.append(url)
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
        tmp.write(b"fake-input")
        tmp.close()
        tmp_files.append(tmp.name)
        return tmp.name

    orig = (
        app_pkg.create_app,
        worker_mod._download_to_temp,
        image_mod.edit_image,
        storage_mod.upload_bytes,
    )
    app_pkg.create_app = lambda: test_app
    worker_mod._download_to_temp = _fake_dl
    image_mod.edit_image = _fake_edit
    storage_mod.upload_bytes = lambda data, name: "https://fake.local/r.png"
    try:
        worker_mod.process_image_job(gen_id)
    finally:
        (
            app_pkg.create_app,
            worker_mod._download_to_temp,
            image_mod.edit_image,
            storage_mod.upload_bytes,
        ) = orig
        for path in tmp_files:
            try:
                os.unlink(path)
            except OSError:
                pass
    return calls, downloads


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

        m1 = _make_model("paid-main")
        m2 = _make_model("paid-second")
        _set_setting("main_image_model_id", str(m1.id))
        _set_setting("main_image_model_id_2", str(m2.id))
        sent = []
        orig_send = worker_mod.celery_app.send_task
        worker_mod.celery_app.send_task = (
            lambda task, args=None, queue=None, **kw: sent.append(task)
        )

        user = AppUser(
            id=next_id(), mobile="09120000025", free_image_credits=0
        )
        db.session.add(user)
        db.session.commit()
        db.session.add(AppCoinBalance(user_id=user.id, balance=100))
        db.session.commit()
        token = _otp_login(client, "09120000025")

        # --- ۱) ثبت توکن با نسخه/استور (هر بار باز شدن اپ) ---
        r = _auth(
            client, token, "/device-tokens/register", "POST",
            {"token": "fcm-token-1", "platform": "android",
             "app_version_code": 25, "store": "bazaar"},
        )
        check("register v25 ok", r.status_code == 200, str(r.status_code))
        row = AppDeviceToken.query.filter_by(token="fcm-token-1").first()
        check("device version stored", row.app_version_code == 25)
        check("device store stored", row.store == "bazaar")
        db.session.expire_all()
        u = AppUser.query.get(user.id)
        check("user version refreshed", u.last_app_version_code == 25)
        check("user platform refreshed", u.last_platform == "bazaar")

        # اجرای بعدی با نسخه‌ی تازه‌تر همان ردیف را تازه می‌کند.
        old_updated = row.updated_at
        r = _auth(
            client, token, "/device-tokens/register", "POST",
            {"token": "fcm-token-1", "platform": "android",
             "app_version_code": 26, "store": "myket"},
        )
        check("re-register ok", r.status_code == 200)
        db.session.expire_all()
        row = AppDeviceToken.query.filter_by(token="fcm-token-1").first()
        check("device version updated", row.app_version_code == 26)
        check("device store updated", row.store == "myket")
        check("one device row only",
              AppDeviceToken.query.filter_by(token="fcm-token-1").count() == 1)
        check("updated_at not older", row.updated_at >= old_updated)

        # اپ قدیمی بدون نسخه/استور: ثبت مثل قبل، مقدار قبلی می‌ماند.
        r = _auth(
            client, token, "/device-tokens/register", "POST",
            {"token": "fcm-token-1", "platform": "android"},
        )
        check("old app register ok", r.status_code == 200)
        db.session.expire_all()
        row = AppDeviceToken.query.filter_by(token="fcm-token-1").first()
        check("old app keeps version", row.app_version_code == 26)
        check("old app keeps store", row.store == "myket")
        check("user keeps version",
              AppUser.query.get(user.id).last_app_version_code == 26)

        # مقدار نامعتبر چیزی را خراب نمی‌کند.
        r = _auth(
            client, token, "/device-tokens/register", "POST",
            {"token": "fcm-token-2", "app_version_code": "abc",
             "store": "evil"},
        )
        check("invalid fields register ok", r.status_code == 200)
        row2 = AppDeviceToken.query.filter_by(token="fcm-token-2").first()
        check("invalid version null", row2.app_version_code is None)
        check("invalid store null", row2.store is None)

        # --- ۲) فعالیت وب: ردیف وب + کنار گذاشتن از پوش ---
        r = _auth(
            client, token, "/activity", "POST",
            {"platform": "web", "app_version_code": 25},
        )
        check("web activity ok", r.status_code == 200, str(r.status_code))
        web_row = AppDeviceToken.query.filter_by(
            user_id=user.id, platform="web"
        ).first()
        check("web session row exists", web_row is not None)
        check("web row store", web_row.store == "web")
        check("web row version", web_row.app_version_code == 25)
        check("web row has activity time", web_row.updated_at is not None)
        r = _auth(
            client, token, "/activity", "POST",
            {"platform": "web", "app_version_code": 25},
        )
        check("web activity again ok", r.status_code == 200)
        check("one web row only",
              AppDeviceToken.query.filter_by(
                  user_id=user.id, platform="web").count() == 1)
        # تازه‌ترین ردیف کاربر وب است، ولی پوش باید توکن اپ را بگیرد.
        push_tokens = worker_mod.deduped_push_tokens()
        check("push excludes web row",
              "fcm-token-1" in push_tokens
              and web_row.token not in push_tokens,
              str(push_tokens))
        check("newest push token is app token",
              worker_mod.newest_token_for_user(user.id) == ["fcm-token-2"]
              or worker_mod.newest_token_for_user(user.id) == ["fcm-token-1"])

        # --- ۳) ادمین: نشست‌ها نسخه/استور کنار آخرین فعالیت ---
        r = client.get(f"/api/v1/admin/users/{user.id}", headers=admin_h)
        check("admin detail ok", r.status_code == 200)
        sessions = r.get_json()["sessions"]
        by_store = {s.get("store"): s for s in sessions}
        check("admin session myket version",
              by_store.get("myket", {}).get("app_version_code") == 26)
        check("admin session web row",
              by_store.get("web", {}).get("app_version_code") == 25)
        check("admin session activity present",
              all(s.get("updated_at") for s in sessions))
        html = open(
            os.path.join(
                os.path.dirname(__file__), "..", "app", "static",
                "admin.html",
            ),
            encoding="utf-8",
        ).read()
        check("admin html session version column",
              "s.app_version_code" in html and "آخرین فعالیت" in html)

        # --- ۴) عکس سفارشی چندعکسی ---
        urls = [f"https://fake.local/in{i}.jpg" for i in range(4)]
        r = _auth(
            client, token, "/generations/custom", "POST",
            {"prompt": "all of us together", "input_urls": urls,
             "input_url": urls[0]},
        )
        check("custom 4 photos ok", r.status_code == 201, str(r.status_code))
        gen = AppGeneration.query.get(r.get_json()["id"])
        check("input_url is first", gen.input_url == urls[0])
        check("all inputs stored", gen.input_urls_json == urls)
        db.session.expire_all()
        bal = AppCoinBalance.query.get(user.id).balance
        check("charged once (10)", bal == 90, str(bal))

        r = _auth(client, token, f"/generations/{gen.id}")
        check("generation returns input_urls",
              r.get_json().get("input_urls") == urls)

        # بیشتر از ۴: رد، بدون رزرو.
        r = _auth(
            client, token, "/generations/custom", "POST",
            {"prompt": "too many",
             "input_urls": urls + ["https://fake.local/in5.jpg"]},
        )
        check("5 photos rejected", r.status_code == 400, str(r.status_code))
        db.session.expire_all()
        check("5 photos: balance unchanged",
              AppCoinBalance.query.get(user.id).balance == 90)

        # input_url قدیمی همچنان کار می‌کند و ستون تازه NULL می‌ماند.
        r = _auth(
            client, token, "/generations/custom", "POST",
            {"prompt": "single old style", "input_url": urls[1]},
        )
        check("old input_url ok", r.status_code == 201)
        gen_single = AppGeneration.query.get(r.get_json()["id"])
        check("single: json null", gen_single.input_urls_json is None)
        check("single: input_url kept", gen_single.input_url == urls[1])

        # input_urls خراب رد می‌شود.
        r = _auth(
            client, token, "/generations/custom", "POST",
            {"prompt": "bad", "input_urls": "not-a-list"},
        )
        check("bad input_urls rejected", r.status_code == 400)

        # --- ۴ب) دنیاها هم چندعکسی (بازسازی نسخه‌ی ۲۵) ---
        world = AppWorld(
            id=next_id(), name="دنیای تست", slug=f"world-{next_id()}",
            hidden_prompt="Put the person beside the designed companion.",
            model_id=m1.id, coin_price=10, is_active=True,
        )
        db.session.add(world)
        db.session.commit()
        r = _auth(
            client, token, "/generations", "POST",
            {"kind": "image", "world_id": world.id,
             "input_url": urls[0], "input_urls": urls},
        )
        check("world 4 photos ok", r.status_code == 201, str(r.status_code))
        world_gen = AppGeneration.query.get(r.get_json()["id"])
        check("world input_url is first", world_gen.input_url == urls[0])
        check("world all inputs stored", world_gen.input_urls_json == urls)
        db.session.expire_all()
        check("world charged once (10)",
              AppCoinBalance.query.get(user.id).balance == 70)

        r = _auth(
            client, token, "/generations", "POST",
            {"kind": "image", "world_id": world.id,
             "input_urls": urls + ["https://fake.local/in5.jpg"]},
        )
        check("world 5 photos rejected", r.status_code == 400)
        db.session.expire_all()
        check("world 5 photos: balance unchanged",
              AppCoinBalance.query.get(user.id).balance == 70)

        # آپلود تک‌مرحله‌ای چندفایلی + تک‌فایل قدیمی؛ storage mock است
        # و هیچ فایل واقعی کاربر/آپلود لمس نمی‌شود.
        png = base64.b64decode(PNG_B64)
        stored = []
        deleted = []
        orig_upload = storage_mod.upload_bytes
        orig_delete = storage_mod.delete_url
        storage_mod.upload_bytes = (
            lambda data, name: stored.append(name)
            or f"https://fake.local/up{len(stored)}.png"
        )
        storage_mod.delete_url = lambda url: deleted.append(url)
        try:
            r = client.post(
                "/api/v1/generations/with_image",
                data={
                    "world_id": str(world.id),
                    "file": [
                        (io.BytesIO(png), "a.png"),
                        (io.BytesIO(png), "b.png"),
                    ],
                },
                content_type="multipart/form-data",
                headers={"Authorization": f"Bearer {token}"},
            )
            check("world multipart 2 photos ok",
                  r.status_code == 201, str(r.status_code))
            multi_up = AppGeneration.query.get(r.get_json()["id"])
            check("world multipart inputs stored",
                  multi_up.input_urls_json == [
                      "https://fake.local/up1.png",
                      "https://fake.local/up2.png",
                  ])
            db.session.expire_all()
            check("world multipart charged once",
                  AppCoinBalance.query.get(user.id).balance == 60)

            r = client.post(
                "/api/v1/generations/with_image",
                data={
                    "world_id": str(world.id),
                    "file": (io.BytesIO(png), "single.png"),
                },
                content_type="multipart/form-data",
                headers={"Authorization": f"Bearer {token}"},
            )
            check("world multipart single old style ok",
                  r.status_code == 201, str(r.status_code))
            single_up = AppGeneration.query.get(r.get_json()["id"])
            check("world multipart single json null",
                  single_up.input_urls_json is None)
            db.session.expire_all()
            check("world multipart single charged once",
                  AppCoinBalance.query.get(user.id).balance == 50)

            stored_before = len(stored)
            r = client.post(
                "/api/v1/generations/with_image",
                data={
                    "world_id": str(world.id),
                    "file": [
                        (io.BytesIO(png), f"p{i}.png") for i in range(5)
                    ],
                },
                content_type="multipart/form-data",
                headers={"Authorization": f"Bearer {token}"},
            )
            check("world multipart 5 rejected", r.status_code == 400)
            check("world multipart 5: nothing stored",
                  len(stored) == stored_before)
            db.session.expire_all()
            check("world multipart 5: balance unchanged",
                  AppCoinBalance.query.get(user.id).balance == 50)

            # خطای ذخیره‌ی فایل دوم: فایل اولِ همین درخواست پاک و
            # رزرو برگردانده می‌شود؛ هیچ ردیف/یتیمی نمی‌ماند.
            upload_calls = []

            def failing_upload(data, name):
                upload_calls.append(name)
                if len(upload_calls) == 2:
                    raise RuntimeError("storage down")
                return "https://fake.local/up-fail-first.png"

            storage_mod.upload_bytes = failing_upload
            r = client.post(
                "/api/v1/generations/with_image",
                data={
                    "world_id": str(world.id),
                    "file": [
                        (io.BytesIO(png), "ok.png"),
                        (io.BytesIO(png), "second.png"),
                    ],
                },
                content_type="multipart/form-data",
                headers={"Authorization": f"Bearer {token}"},
            )
            check("world multipart storage failure 500",
                  r.status_code == 500, str(r.status_code))
            check("world multipart storage failure cleans first",
                  deleted == ["https://fake.local/up-fail-first.png"])
            db.session.expire_all()
            check("world multipart storage failure refunds",
                  AppCoinBalance.query.get(user.id).balance == 50)
        finally:
            storage_mod.upload_bytes = orig_upload
            storage_mod.delete_url = orig_delete

        # ورکر دنیای چندعکسی: همه‌ی عکس‌ها + دستور چندنفره‌ی پایانی.
        world_gen.charged = True
        db.session.commit()
        calls, downloads = _run_worker(app, world_gen.id, [True])
        check("world worker downloads all 4", downloads == urls)
        check("world worker passes list of 4 paths",
              isinstance(calls[0][1], list) and len(calls[0][1]) == 4)
        check("world multi-photo prompt clause",
              "IMPORTANT MULTI-PHOTO INPUT" in calls[0][2]
              and "every distinct person" in calls[0][2]
              and "explicitly designed" in calls[0][2]
              and "wider framing" in calls[0][2]
              and "never oversized heads" in calls[0][2])
        check("world multi timeout 195", calls[0][3] == 195)

        # --- ۴ج) دو تنظیم چندعکسی: پیش‌فرض فعال، خاموش یعنی یک عکس ---
        r = client.get("/api/v1/app/settings")
        check("public multi settings default on",
              r.get_json().get("world_multi_photo_enabled") == "1"
              and r.get_json().get("custom_multi_photo_enabled") == "1")
        r = client.get("/api/v1/app-config")
        check("app-config multi settings default on",
              r.get_json().get("world_multi_photo_enabled") is True
              and r.get_json().get("custom_multi_photo_enabled") is True)
        html = open(
            os.path.join(
                os.path.dirname(__file__), "..", "app", "static",
                "admin.html",
            ),
            encoding="utf-8",
        ).read()
        check("admin multi toggles present",
              "s-world-multi-photo" in html
              and "s-custom-multi-photo" in html
              and "world_multi_photo_enabled" in html
              and "custom_multi_photo_enabled" in html)

        _set_setting("world_multi_photo_enabled", "0")
        _set_setting("custom_multi_photo_enabled", "0")
        r = client.get("/api/v1/app/settings")
        check("public multi settings off",
              r.get_json().get("world_multi_photo_enabled") == "0"
              and r.get_json().get("custom_multi_photo_enabled") == "0")
        r = _auth(
            client, token, "/generations", "POST",
            {"kind": "image", "world_id": world.id,
             "input_urls": urls[:2]},
        )
        check("world multi off: 2 rejected", r.status_code == 400)
        r = _auth(
            client, token, "/generations/custom", "POST",
            {"prompt": "two", "input_urls": urls[:2]},
        )
        check("custom multi off: 2 rejected", r.status_code == 400)
        db.session.expire_all()
        check("multi off: balance unchanged",
              AppCoinBalance.query.get(user.id).balance == 50)

        stored = []
        orig_upload = storage_mod.upload_bytes
        storage_mod.upload_bytes = (
            lambda data, name: stored.append(name)
            or "https://fake.local/should-not-store.png"
        )
        try:
            r = client.post(
                "/api/v1/generations/with_image",
                data={
                    "world_id": str(world.id),
                    "file": [
                        (io.BytesIO(png), "a.png"),
                        (io.BytesIO(png), "b.png"),
                    ],
                },
                content_type="multipart/form-data",
                headers={"Authorization": f"Bearer {token}"},
            )
        finally:
            storage_mod.upload_bytes = orig_upload
        check("world multi off multipart: 2 rejected",
              r.status_code == 400, str(r.status_code))
        check("world multi off multipart: nothing stored", stored == [])
        db.session.expire_all()
        check("world multi off multipart: balance unchanged",
              AppCoinBalance.query.get(user.id).balance == 50)

        # برگرداندن هر دو به فعال برای ادامه‌ی تست‌ها.
        _set_setting("world_multi_photo_enabled", "1")
        _set_setting("custom_multi_photo_enabled", "1")

        # --- ۵) ورکر چندعکسی: همه‌ی عکس‌ها، clause جدا، مهلت بیشتر ---
        gen.charged = True
        db.session.commit()
        calls, downloads = _run_worker(app, gen.id, [True])
        check("worker downloads all 4", downloads == urls, str(downloads))
        check("worker passes list of 4 paths",
              isinstance(calls[0][1], list) and len(calls[0][1]) == 4)
        check("per-person face clause",
              "separately from their own input photo" in calls[0][2]
              and "Do not mix" in calls[0][2])
        check("multi timeout 195", calls[0][3] == 195, str(calls[0][3]))
        check("timeout helper",
              worker_mod._paid_first_model_timeout(1) == 150
              and worker_mod._paid_first_model_timeout(2) == 165
              and worker_mod._paid_first_model_timeout(4) == 195)

        # تک‌عکس: مسیر رشته‌ای و مهلت ۱۵۰ مثل قبل.
        gen_single.charged = True
        db.session.commit()
        calls, downloads = _run_worker(app, gen_single.id, [True])
        check("single worker path is str", isinstance(calls[0][1], str))
        check("single timeout 150", calls[0][3] == 150)
        check("single face clause kept",
              "from the input photo" in calls[0][2])

        # فالبک چندعکسی: مدل اصلی خطا، مدل دوم همه‌ی عکس‌ها را می‌گیرد.
        gen2 = AppGeneration(
            id=next_id(), user_id=user.id, kind="image", world_id=None,
            model_id=m1.id, input_url=urls[0], input_urls_json=urls[:2],
            user_prompt="two of us", coin_cost=10, charged=True,
        )
        db.session.add(gen2)
        db.session.commit()
        # رزرو واقعی تا نسل پولی حساب شود و فالبک پولی فعال شود.
        from app.services import coins as coins_svc

        src = coins_svc.reserve_for_generation(
            AppUser.query.get(user.id), "image", 10, gen2.id,
            coins_only=True,
        )
        check("fallback gen reserved", src is not None)
        calls, _ = _run_worker(
            app, gen2.id, [RuntimeError("main down"), True]
        )
        check("fallback got both photos",
              len(calls) == 2 and isinstance(calls[1][1], list)
              and len(calls[1][1]) == 2)
        check("fallback timeout within sweeper",
              calls[1][3] is not None and calls[1][3] <= 120)

        # --- ۶) providerها با mock شبکه (بدون تماس واقعی/پولی) ---
        tmp_paths = []
        for _ in range(3):
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
            tmp.write(b"not-a-real-jpeg")
            tmp.close()
            tmp_paths.append(tmp.name)
        orig_resize = image_mod._resized_jpeg_bytes
        image_mod._resized_jpeg_bytes = lambda path, max_side=1024: b"jpg"
        orig_post = image_mod.requests.post
        orig_get = image_mod.requests.get
        try:
            # Banana: چندعکس در image_urls؛ رد ۴۰۰ → تکرار با عکس اول.
            banana = _make_model("banana-test", provider_type="bananaai")
            posts = []

            class FakeResp:
                def __init__(self, status, payload):
                    self.status_code = status
                    self._payload = payload
                    self.text = "err"

                def json(self):
                    return self._payload

            def fake_banana_post(url, headers=None, json=None, timeout=None):
                posts.append({**json,
                              "image_urls": list(json.get("image_urls") or [])})
                if len(json.get("image_urls") or []) > 1:
                    return FakeResp(400, {})
                return FakeResp(200, {"id": "task-1"})

            image_mod.requests.post = fake_banana_post
            image_mod.requests.get = lambda url, headers=None, timeout=None: (
                FakeResp(200, {"status": "completed",
                               "images": ["https://fake.local/out.jpg"]})
            )
            orig_sleep = image_mod.time.sleep if hasattr(image_mod, "time") else None
            out = image_mod.edit_image(
                banana, tmp_paths, "prompt", timeout=60
            )
            check("banana multi then single retry",
                  len(posts) == 2
                  and len(posts[0]["image_urls"]) == 3
                  and len(posts[1]["image_urls"]) == 1)
            check("banana result url", out.get("url", "").endswith("out.jpg"))

            # CheapestImagen: همه‌ی عکس‌ها + مهلت ورکر سقف ۱۵۰ نمی‌شود.
            cheap = _make_model("cheap-test", provider_type="cheapestimagen")
            cheap.base_url = "https://api.cheapestimagen.com/v1"
            db.session.commit()
            bodies = []

            def fake_cheap_post(url, headers=None, json=None, timeout=None):
                bodies.append(json)
                return FakeResp(200, {"id": "task-2"})

            image_mod.requests.post = fake_cheap_post
            image_mod.requests.get = lambda url, headers=None, timeout=None: (
                FakeResp(200, {"status": "succeeded", "result": {"data": [
                    {"url": "https://fake.local/out.jpg"}]}})
            )
            orig_dl = image_mod._download_provider_output
            image_mod._download_provider_output = (
                lambda url, proxy="": {"b64_json": PNG_B64}
            )
            try:
                with app.app_context():
                    out = image_mod.edit_image(
                        cheap, tmp_paths, "prompt", timeout=195
                    )
            finally:
                image_mod._download_provider_output = orig_dl
            check("cheap sends all images",
                  len(bodies[0].get("images") or []) == 3)
            check("cheap result ok", bool(out.get("b64_json")))
        finally:
            image_mod._resized_jpeg_bytes = orig_resize
            image_mod.requests.post = orig_post
            image_mod.requests.get = orig_get
            for path in tmp_paths:
                try:
                    os.unlink(path)
                except OSError:
                    pass

        worker_mod.celery_app.send_task = orig_send

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

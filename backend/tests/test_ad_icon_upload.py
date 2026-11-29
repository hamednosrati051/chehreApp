"""ChehreSaz v19 item 6 follow-up: آپلود آیکون تبلیغ‌های بنر اول از ادمین.

اجرا (از ریشه‌ی ریپو):
    /tmp/chehre-test-venv/bin/python backend/tests/test_ad_icon_upload.py

سبک مثل tests/test_v19_ad_slots.py: اسکریپت مستقل، بدون pytest،
با SQLite در حافظه (TestConfig) و assertهای شمارش‌شده.
هیچ سرویس خارجی صدا زده نمی‌شود. فایل‌ها فقط در یک پوشه‌ی موقت
نوشته می‌شوند — هرگز در static واقعی.

پوشش:
- (a) آپلود PNG برای تبلیغ ۱: فایل ذخیره، کلید تنظیمات به URL
  عمومی ست، JSON همان URL را برمی‌گرداند، /app/settings همان را
  می‌دهد، و فایل از /static/ad-icons سرو می‌شود.
- (b) آپلود JPEG برای تبلیغ ۲.
- (c) فایل غیرتصویری → 400 (پسوند یا content-type نامعتبر).
- (d) فایل ناقص / تبلیغ نامعتبر / حجم بیش از ۲ مگابایت → 400.
- (e) بدون توکن ادمین → 401.
- (f) آپلود دوباره با پسوند دیگر: فایل قدیمی همان تبلیغ پاک
  می‌شود و URL به‌روز می‌شود.
- (g) حذف آیکون (DELETE): آپلود-بعد-حذف → فایل نیست + تنظیم خالی
  + /app/settings خالی؛ حذف دوباره → 200 با deleted=false؛
  تبلیغ نامعتبر → 400؛ بدون توکن → 401.
"""

import base64
import io
import os
import shutil
import sys
import tempfile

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
    ADMIN_TOKEN = "test-admin-token"


# PNG واقعی ۱×۱ (شفاف).
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
# حداقل دنباله‌ی مارکر JPEG (SOI + APP0 + EOI) — اندپوینت پیکسل را
# دیکد نمی‌کند، فقط پسوند/مایم/حجم را چک می‌کند؛ همین بایت‌ها کافی‌اند.
JPEG_1X1 = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00H\x00H\x00\x00\xff\xd9"

ICON_URL_1_PNG = "https://chehre.inourai.ir/static/ad-icons/slot1-ad1-icon.png"
ICON_URL_1_JPG = "https://chehre.inourai.ir/static/ad-icons/slot1-ad1-icon.jpg"
ICON_URL_2_JPEG = "https://chehre.inourai.ir/static/ad-icons/slot1-ad2-icon.jpeg"

ADMIN_H = {"X-Admin-Token": "test-admin-token"}


def _post(client, ad=None, data=None, content_type=None, headers=ADMIN_H):
    body = dict(data or {})
    if ad is not None:
        body["ad"] = ad
    return client.post(
        "/api/v1/admin/ad-icon",
        data=body,
        content_type=content_type or "multipart/form-data",
        headers=headers,
    )


def _file(data, filename, ctype):
    return (io.BytesIO(data), filename, ctype)


def _delete(client, ad=None, headers=ADMIN_H):
    q = "?ad=" + ad if ad is not None else ""
    return client.delete("/api/v1/admin/ad-icon" + q, headers=headers)


def main():
    tmp_static = tempfile.mkdtemp(prefix="chehre-adicon-")
    try:
        app = create_app(TestConfig)
        # static موقت — فایل‌ها فقط اینجا نوشته می‌شوند.
        app.static_folder = tmp_static
        with app.app_context():
            db.create_all()
            client = app.test_client()

            # --- (a) تبلیغ ۱، PNG ---
            r = _post(client, ad="1",
                      data={"file": _file(PNG_1X1, "icon.png", "image/png")})
            j = r.get_json() or {}
            check("ad1 png: 200 + url returned",
                  r.status_code == 200 and j.get("url") == ICON_URL_1_PNG,
                  f"got {r.status_code} {j}")
            p = os.path.join(tmp_static, "ad-icons", "slot1-ad1-icon.png")
            check("ad1 png: file saved on disk",
                  os.path.isfile(p) and open(p, "rb").read() == PNG_1X1)
            row = AppSetting.query.get("slot1_ad1_icon_url")
            check("ad1 png: setting row updated",
                  row is not None and row.value == ICON_URL_1_PNG,
                  f"got {row.value if row else None}")
            r = client.get("/api/v1/app/settings")
            j = r.get_json() or {}
            check("ad1 png: /app/settings serves the url",
                  j.get("slot1_ad1_icon_url") == ICON_URL_1_PNG,
                  f"got {j.get('slot1_ad1_icon_url')}")
            r = client.get("/static/ad-icons/slot1-ad1-icon.png")
            check("ad1 png: file served from /static/ad-icons",
                  r.status_code == 200 and r.data == PNG_1X1,
                  f"got {r.status_code}")

            # --- (b) تبلیغ ۲، JPEG ---
            r = _post(client, ad="2",
                      data={"file": _file(JPEG_1X1, "icon.jpeg", "image/jpeg")})
            j = r.get_json() or {}
            check("ad2 jpeg: 200 + url returned",
                  r.status_code == 200 and j.get("url") == ICON_URL_2_JPEG,
                  f"got {r.status_code} {j}")
            check("ad2 jpeg: file saved on disk",
                  os.path.isfile(os.path.join(
                      tmp_static, "ad-icons", "slot1-ad2-icon.jpeg")))

            # --- (c) غیرتصویری → 400 ---
            r = _post(client, ad="1",
                      data={"file": _file(b"hello", "note.txt", "text/plain")})
            check("txt file: 400", r.status_code == 400,
                  f"got {r.status_code}")
            r = _post(client, ad="1",
                      data={"file": _file(b"hello", "icon.png", "text/plain")})
            check("png name but text/plain mime: 400",
                  r.status_code == 400, f"got {r.status_code}")
            r = _post(client, ad="1",
                      data={"file": _file(PNG_1X1, "icon.gif", "image/gif")})
            check("gif ext+mime: 400", r.status_code == 400,
                  f"got {r.status_code}")

            # --- (d) ورودی‌های نامعتبر → 400 ---
            r = _post(client, ad="1", data={})
            check("missing file: 400", r.status_code == 400,
                  f"got {r.status_code}")
            r = _post(client, ad="3",
                      data={"file": _file(PNG_1X1, "icon.png", "image/png")})
            check("bad ad=3: 400", r.status_code == 400,
                  f"got {r.status_code}")
            r = _post(client, ad="",
                      data={"file": _file(PNG_1X1, "icon.png", "image/png")})
            check("empty ad: 400", r.status_code == 400,
                  f"got {r.status_code}")
            big = b"\x00" * (2 * 1024 * 1024 + 1)
            r = _post(client, ad="1",
                      data={"file": _file(big, "big.png", "image/png")})
            check("over 2MB: 400", r.status_code == 400,
                  f"got {r.status_code}")

            # --- (e) بدون توکن → 401 ---
            r = _post(client, ad="1",
                      data={"file": _file(PNG_1X1, "icon.png", "image/png")},
                      headers={})
            check("no token: 401", r.status_code == 401,
                  f"got {r.status_code}")
            r = _post(client, ad="1",
                      data={"file": _file(PNG_1X1, "icon.png", "image/png")},
                      headers={"X-Admin-Token": "wrong"})
            check("wrong token: 401", r.status_code == 401,
                  f"got {r.status_code}")

            # --- (f) آپلود دوباره با پسوند دیگر ---
            r = _post(client, ad="1",
                      data={"file": _file(JPEG_1X1, "icon.jpg", "image/jpeg")})
            j = r.get_json() or {}
            check("ad1 re-upload jpg: 200 + new url",
                  r.status_code == 200 and j.get("url") == ICON_URL_1_JPG,
                  f"got {r.status_code} {j}")
            check("ad1 re-upload: old png deleted",
                  not os.path.exists(os.path.join(
                      tmp_static, "ad-icons", "slot1-ad1-icon.png")))
            check("ad1 re-upload: new jpg exists",
                  os.path.isfile(os.path.join(
                      tmp_static, "ad-icons", "slot1-ad1-icon.jpg")))
            row = AppSetting.query.get("slot1_ad1_icon_url")
            check("ad1 re-upload: setting points to jpg",
                  row is not None and row.value == ICON_URL_1_JPG,
                  f"got {row.value if row else None}")
            # فایل تبلیغ ۲ دست‌نخورده مانده است.
            check("ad1 re-upload: ad2 file untouched",
                  os.path.isfile(os.path.join(
                      tmp_static, "ad-icons", "slot1-ad2-icon.jpeg")))

            # --- (g) حذف آیکون ---
            # تبلیغ ۱ الان jpg دارد (از بخش f).
            r = _delete(client, ad="1")
            j = r.get_json() or {}
            check("delete ad1: 200 + deleted true",
                  r.status_code == 200 and j.get("deleted") is True,
                  f"got {r.status_code} {j}")
            check("delete ad1: file gone",
                  not os.path.exists(os.path.join(
                      tmp_static, "ad-icons", "slot1-ad1-icon.jpg")))
            row = AppSetting.query.get("slot1_ad1_icon_url")
            check("delete ad1: setting cleared",
                  row is not None and row.value == "",
                  f"got {row.value if row else None}")
            r = client.get("/api/v1/app/settings")
            j = r.get_json() or {}
            check("delete ad1: /app/settings empty",
                  j.get("slot1_ad1_icon_url") == "",
                  f"got {j.get('slot1_ad1_icon_url')}")
            # حذف دوباره: نبودن آیکون هم ۲۰۰ است.
            r = _delete(client, ad="1")
            j = r.get_json() or {}
            check("delete ad1 again: 200 + deleted false",
                  r.status_code == 200 and j.get("deleted") is False,
                  f"got {r.status_code} {j}")
            # تبلیغ ۲ هم حذف می‌شود.
            r = _delete(client, ad="2")
            j = r.get_json() or {}
            check("delete ad2: 200 + deleted true",
                  r.status_code == 200 and j.get("deleted") is True,
                  f"got {r.status_code} {j}")
            check("delete ad2: file gone",
                  not os.path.exists(os.path.join(
                      tmp_static, "ad-icons", "slot1-ad2-icon.jpeg")))
            row = AppSetting.query.get("slot1_ad2_icon_url")
            check("delete ad2: setting cleared",
                  row is not None and row.value == "",
                  f"got {row.value if row else None}")
            # ورودی‌های نامعتبر / بدون توکن.
            r = _delete(client, ad="3")
            check("delete bad ad=3: 400", r.status_code == 400,
                  f"got {r.status_code}")
            r = _delete(client)
            check("delete missing ad: 400", r.status_code == 400,
                  f"got {r.status_code}")
            r = _delete(client, ad="1", headers={})
            check("delete no token: 401", r.status_code == 401,
                  f"got {r.status_code}")
            r = _delete(client, ad="1",
                        headers={"X-Admin-Token": "wrong"})
            check("delete wrong token: 401", r.status_code == 401,
                  f"got {r.status_code}")

        print(f"\n{PASSED} passed, {FAILED} failed")
        return 1 if FAILED else 0
    finally:
        shutil.rmtree(tmp_static, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())

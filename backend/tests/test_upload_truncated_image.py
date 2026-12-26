"""آپلود عکس ناقص/خراب: تعمیر JPEG ناقص از انتها یا رد پیش از رزرو.

اجرا (از ریشه‌ی ریپو):
    python3 backend/tests/test_upload_truncated_image.py

فقط تابع _validate_or_repair_image تست می‌شود؛ هیچ سرویس خارجی،
دیتابیس یا فایل کاربری در کار نیست. عکس‌ها مصنوعی‌اند.
"""

import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image  # noqa: E402

from app.routes import _validate_or_repair_image  # noqa: E402

passed = 0


def check(name, cond):
    global passed
    assert cond, name
    passed += 1
    print("ok -", name)


def make_jpeg(w=640, h=480):
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = (x % 256, y % 256, (x * 3 + y) % 256)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def strict_ok(raw):
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
        return True
    except Exception:
        return False


raw = make_jpeg()

# ۱. عکس سالم بایت‌به‌بایت دست نمی‌خورد.
out = _validate_or_repair_image(raw, "selfie_1.jpg")
check("valid jpeg untouched", out == (raw, "selfie_1.jpg"))

# ۲. JPEG ناقص از انتها (دم کوچک گمشده) تعمیر و سالم ذخیره می‌شود.
for cut in (1, 50, 500):
    truncated = raw[:-cut]
    assert not strict_ok(truncated)
    out = _validate_or_repair_image(truncated, "selfie_2.jpg")
    check(
        f"truncated jpeg cut={cut} repaired",
        out is not None and strict_ok(out[0]) and out[1] == "selfie_2.jpg",
    )

# ۳. نصف عکس گمشده است: رد می‌شود، تعمیر نمی‌شود.
out = _validate_or_repair_image(raw[: len(raw) // 2], "selfie_3.jpg")
check("half jpeg rejected", out is None)

# ۴. فایل غیرعکس مثل قبل دست‌نخورده عبور می‌کند (محدودیت نوع نداریم).
blob = b"not an image at all" * 10
out = _validate_or_repair_image(blob, "file.bin")
check("non-image untouched", out == (blob, "file.bin"))

# ۵. PNG سالم دست نمی‌خورد.
buf = io.BytesIO()
Image.new("RGB", (64, 64), (10, 20, 30)).save(buf, format="PNG")
png = buf.getvalue()
out = _validate_or_repair_image(png, "a.png")
check("valid png untouched", out == (png, "a.png"))

print(f"ALL {passed} PASSED")

"""اعتبارسنجی Init Data برنامک ایتا (سمت سرور، تابع خالص بدون Flask).

طبق مستندات رسمی ایتا (احراز هویت با hash):
https://developer.eitaa.com/docs/Develop/AuthorizationViaHash
    ۱. hash از جفت‌های «k=v» جدا می‌شود.
    ۲. بقیه‌ی جفت‌ها الفبایی مرتب و با «\\n» چسبانده می‌شوند
       (data_check_string).
    ۳. secret_key = HMAC_SHA256(key="WebAppData", msg=program_token)
    ۴. hash مورد انتظار = HMAC_SHA256(secret_key, data_check_string)
       به‌صورت hex و با hash دریافتی مقایسه می‌شود.
مثال رسمی همان صفحه با این پیاده‌سازی دقیقاً همان hash را می‌دهد
(تست test_eitaa_barnamak.py). تازگی auth_date هم طبق توصیه‌ی
همان صفحه برای جلوگیری از بازپخش بررسی می‌شود.

fail-closed: توکن خالی، ورودی خراب، hash نادرست، auth_date کهنه
یا خیلی جلوتر از ساعت سرور، و نبودن user/id همگی None می‌دهند؛
هیچ مسیر پذیرش بدون امضای درست وجود ندارد.
"""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

# اختلاف ساعت مجاز برای auth_date در آینده (ثانیه).
_MAX_FUTURE_SKEW_SECONDS = 300


def validate_init_data(init_data, token, max_age):
    """Init Data امضاشده را اعتبارسنجی می‌کند.

    ورودی: رشته‌ی query-string خام Init Data، توکن برنامه و سقف
    تازگی auth_date به ثانیه. خروجی: dict فیلدهای پارس‌شده (user
    به‌صورت dict و auth_date به‌صورت int) یا None اگر هر چکی رد
    شود. هرگز exception نمی‌اندازد.
    """
    if not isinstance(init_data, str) or not init_data:
        return None
    if not isinstance(token, str) or not token:
        return None
    try:
        max_age = int(max_age)
    except (TypeError, ValueError):
        return None

    try:
        pairs = parse_qsl(init_data, keep_blank_values=True)
    except ValueError:
        return None
    fields = {}
    for key, value in pairs:
        # کلید تکراری یعنی داده‌ی مبهم؛ رد می‌شود تا رشته‌ی چک
        # دقیقاً همان چیزی باشد که امضا شده است.
        if key in fields:
            return None
        fields[key] = value

    provided_hash = fields.get("hash") or ""
    if not provided_hash:
        return None
    if "auth_date" not in fields or "user" not in fields:
        return None

    # طبق مستندات رسمی ایتا؛ توضیح بالای فایل.
    secret_key = hmac.new(
        b"WebAppData", token.encode("utf-8"), hashlib.sha256
    ).digest()
    # فیلد signature (اگر ایتا بفرستد) در نسل جدید این طرح جزو
    # رشته‌ی چک نیست؛ هر دو حالت امتحان می‌شود و هر دو به دانستن
    # توکن برنامه نیاز دارند.
    matched = False
    for exclude in ({"hash"}, {"hash", "signature"}):
        data_check_string = "\n".join(
            "{}={}".format(key, fields[key])
            for key in sorted(fields)
            if key not in exclude
        )
        expected_hash = hmac.new(
            secret_key, data_check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if hmac.compare_digest(expected_hash, provided_hash.strip().lower()):
            matched = True
            break
    if not matched:
        return None

    try:
        auth_date = int(str(fields["auth_date"]).strip())
    except (TypeError, ValueError):
        return None
    now = int(time.time())
    if auth_date - now > _MAX_FUTURE_SKEW_SECONDS:
        return None
    if now - auth_date > max_age:
        return None

    try:
        user = json.loads(fields["user"])
    except (TypeError, ValueError):
        return None
    if not isinstance(user, dict):
        return None
    user_id = user.get("id")
    if user_id is None or isinstance(user_id, bool):
        return None
    if isinstance(user_id, str) and not user_id.strip():
        return None

    result = dict(fields)
    result["user"] = user
    result["auth_date"] = auth_date
    return result
